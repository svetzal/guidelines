defmodule Adherence.Origins do
  @moduledoc """
  The `Adherence.Origin` of each argument of each call in the running system.

  A value goes through assignments, patterns, `case`, `with`, `for`, the functions of the
  standard library, and the arguments of the project's own functions. What one of those
  returns is `:unknown`, because it may well be where a value is checked. So a value is
  from outside only where a reader can follow it from its source.

  Every function is read once with what a framework gives it, and again each time a
  caller turns out to give it something from outside.
  """

  alias __MODULE__
  alias Adherence.{FieldList, Names, Node, Origin, Sources, SourceModule, Workspace}
  alias Adherence.Origin.Outside

  # `arguments` and `params` have the origins found so far, by the id of a call and of a
  # function. `waiting` are the functions to read, and `queued` their ids.
  #
  # The rest is about the function that is read now: its module, the origins of its
  # variables, and the questions it asks about them.
  @enforce_keys [:workspace, :params, :waiting, :queued]
  defstruct @enforce_keys ++ [arguments: %{}, module: nil, scope: %{}, questions: %{}]

  @yes_or_no ~w(! != !== < <= == === =~ > >= and in not or)

  # Paths of the application itself.
  @own_paths ~w(:code.priv_dir Application.app_dir Application.get_application)

  # They give a value made of what they are given.
  @passes_on_modules ~w(
    Access Base Enum Integer Keyword Kernel List Map MapSet Path Regex Stream String Tuple URI
  )
  @passes_on ~w(&& ++ -- <> elem get_in hd put_in tl to_string || then)

  @lookups ~w(
    Access.fetch Access.get Keyword.fetch! Keyword.get Map.fetch Map.fetch! Map.get Map.pop
    get_in
  )

  # What the function they are given returns is what they return.
  @builds_with_function ~w(flat_map into map map_join new reduce then update)

  @doc "`%{id of a call or capture => [origin of each argument]}`"
  def arguments(workspace) do
    functions =
      for module <- Workspace.running_modules(workspace),
          function <- SourceModule.functions_in_order(module),
          function.kind in ["def", "defp"],
          do: {module, function}

    read_waiting(%Origins{
      workspace: workspace,
      params: Map.new(functions, fn {module, f} -> {f.id, Sources.parameters(module, f)} end),
      waiting: :queue.from_list(functions),
      queued: MapSet.new(functions, fn {_module, function} -> function.id end)
    }).arguments
  end

  defp read_waiting(state) do
    case :queue.out(state.waiting) do
      {:empty, _waiting} ->
        state

      {{:value, {module, function}}, waiting} ->
        queued = MapSet.delete(state.queued, function.id)
        read_waiting(read(%{state | waiting: waiting, queued: queued}, module, function))
    end
  end

  defp read(state, module, function) do
    state = %{state | module: module, scope: %{}}
    state = %{state | questions: questions(function, state)}
    state = bind_all(state, function.params, state.params[function.id])

    function.body
    |> Node.keywords()
    |> Enum.reduce(state, fn {_name, body}, state -> elem(body(body, state), 1) end)
  end

  # ---- Questions about a value ---------------------------------------------

  # `%{variable => the calls that look it up in what is allowed}`
  #
  # `when column in @columns`, `Map.has_key?(allowed, column)`, or a question that the
  # project has a function for: `sortable?(column)`.
  defp questions(%{place: {node, _around}}, state) do
    [head | _] = node.children
    # `def sortable?(column)` is no question, and neither is the `when` around it.
    heading = [head.id | head.children |> Enum.take(1) |> Enum.map(& &1.id)]

    for %Node{kind: :call} = call <- Node.walk(node),
        call.id not in heading,
        %Node{kind: :var, value: name} <- asked_about(call, state),
        reduce: %{},
        do: (questions -> Map.update(questions, name, [call], &[call | &1]))
  end

  defp asked_about(%Node{value: "in"} = call, _state), do: Node.walk(call)

  defp asked_about(%Node{children: arguments} = call, state) do
    name = Node.base_name(call)

    cond do
      name in ["has_key?", "member?"] -> Node.walk(call)
      not String.ends_with?(name, "?") -> []
      functions_called(call, length(arguments), state) == [] -> []
      # `parsed?(Code.string_to_quoted(text))` asks nothing about the text itself.
      true -> arguments
    end
  end

  # Is there a question about it, other than one that this is a part of?
  defp checked?(%Node{value: name} = variable, state) do
    state.questions |> Map.get(name, []) |> Enum.any?(&(not Node.inside?(variable, &1)))
  end

  # ---- Expressions ---------------------------------------------------------
  #
  # Each of these gives `{origin, state}`: where the expression comes from, and the state
  # after it, with what its calls are given and the variables that it sets.

  # A `do` block, or the clauses of a `rescue` or an `else`.
  defp body(%Node{kind: kind, children: [%Node{kind: :clause} | _]} = node, state)
       when kind in [:block, :list],
       do: clauses(node, [], state)

  defp body(node, state), do: value(node, state)

  defp value(%Node{kind: :var} = node, state) do
    case Map.get(state.scope, node.value, :unknown) do
      %Outside{} = origin ->
        {%{origin | checked?: origin.checked? or checked?(node, state)}, state}

      origin ->
        {origin, state}
    end
  end

  defp value(%Node{kind: :block, children: statements}, state) do
    Enum.reduce(statements, {:fixed, state}, fn statement, {_origin, state} ->
      value(statement, state)
    end)
  end

  defp value(%Node{kind: :call} = node, state),
    do: call(SourceModule.full_name(state.module, node), node, state)

  defp value(%Node{kind: :fn} = node, state), do: function(node, [], state)

  # `%{base | key: value}`
  defp value(%Node{kind: kind, children: [%Node{kind: :call, value: "|"} = update | _]}, state)
       when kind in [:map, :struct] do
    [base, changes] = update.children
    {base, state} = value(base, state)
    overwritten(base, changes, state)
  end

  defp value(%Node{kind: kind, children: items}, state) when kind in [:map, :struct],
    do: pairs(items, state)

  # `[name: name, note: note]`
  defp value(%Node{kind: :list, children: [_ | _] = items} = node, state) do
    if length(Node.keywords(node)) == length(items) do
      pairs(items, state)
    else
      {origins, state} = values(items, state)
      {Origin.join(origins), state}
    end
  end

  # Attributes, captures and literals, which have nothing in them to follow.
  defp value(%Node{kind: kind}, state)
       when kind in [:atom, :string, :number, :attribute, :module, :capture, :other],
       do: {:fixed, state}

  defp value(%Node{children: parts}, state) do
    {origins, state} = values(parts, state)
    {Origin.join(origins), state}
  end

  defp values(nodes, state), do: Enum.map_reduce(nodes, state, &value/2)

  # What `fun` gives, without the variables that it sets.
  defp scoped(state, fun) do
    {result, inner} = fun.(state)
    {result, %{inner | scope: state.scope}}
  end

  # A map written out: only the keys with such a value can hold one.
  defp pairs(items, state) do
    {found, state} = Enum.map_reduce(items, state, &pair/2)
    origin = found |> Enum.flat_map(&elem(&1, 1)) |> Origin.join()
    keys = for {key, [%Outside{} | _]} <- found, key != :no_pair, do: key

    if is_struct(origin, Outside) and :unread not in keys,
      do: {Outside.restrict(origin, MapSet.new(keys)), state},
      else: {origin, state}
  end

  # `{key, origins}`, with the origin of the value first.
  defp pair(%Node{kind: :tuple, children: [key, value]}, state) do
    {origin, state} = value(value, state)
    {key_origin, state} = value(key, state)
    {{written_key(key) || :unread, [origin, key_origin]}, state}
  end

  defp pair(item, state) do
    {origin, state} = value(item, state)
    {{:no_pair, [origin]}, state}
  end

  defp written_key(%Node{kind: kind, value: name}) when kind in [:atom, :string], do: name
  defp written_key(%Node{}), do: nil

  # A map after `Map.merge(base, changes)` with changes that are written out.
  defp overwritten(base, changes, state) do
    {added, state} = pairs(changes.children, state)

    case base do
      %Outside{} -> {Outside.drop(base, own_keys(changes, added)), state}
      _origin -> {Origin.join([base, added]), state}
    end
  end

  # The keys that get a value which does not come from outside.
  defp own_keys(changes, added) do
    keys =
      for %Node{kind: :tuple, children: [key | _]} <- changes.children,
          name = written_key(key),
          into: MapSet.new(),
          do: name

    case added do
      %Outside{only: nil} ->
        MapSet.new()

      %Outside{only: only} ->
        if Enum.empty?(only), do: MapSet.new(), else: MapSet.difference(keys, only)

      _origin ->
        keys
    end
  end

  # What an `fn` returns when it gets these.
  defp function(%Node{value: "&", children: [body]}, given, state) do
    scoped(state, fn state ->
      numbered = given |> Enum.with_index(1) |> Map.new(fn {origin, n} -> {"&#{n}", origin} end)
      value(body, %{state | scope: Map.merge(state.scope, numbered)})
    end)
  end

  defp function(node, given, state), do: clauses(node, given, state)

  defp clauses(node, given, state) do
    {origins, state} =
      Enum.map_reduce(Node.clauses(node), state, fn {patterns, guard, body}, state ->
        scoped(state, fn state ->
          state = bind_all(state, patterns, given)
          {_answer, state} = if guard, do: value(guard, state), else: {nil, state}
          value(body, state)
        end)
      end)

    {Origin.join(origins), state}
  end

  # ---- Special forms -------------------------------------------------------

  defp call("quote", _node, state), do: {:unknown, state}

  defp call("=", %Node{children: [pattern, value]}, state) do
    {origin, state} = value(value, state)
    {origin, bind(state, pattern, origin)}
  end

  defp call("case", %Node{children: [subject | _]} = node, state) do
    {origin, state} = value(subject, state)
    clauses(Node.option(node, "do") || node, [origin], state)
  end

  defp call("cond", node, state) do
    {origins, state} =
      Enum.map_reduce(Node.clauses(Node.option(node, "do") || node), state, fn clause, state ->
        {conditions, _guard, body} = clause

        scoped(state, fn state ->
          {_answers, state} = values(conditions, state)
          value(body, state)
        end)
      end)

    {Origin.join(origins), state}
  end

  defp call(name, %Node{children: [condition | _]} = node, state) when name in ["if", "unless"] do
    scoped(state, fn state ->
      {_answer, state} = value(condition, state)
      blocks(node, state, &value/2)
    end)
  end

  defp call("with", node, state) do
    {done, state} =
      scoped(state, fn state ->
        state = node |> Node.arguments() |> Enum.reduce(state, &step/2)
        optional(Node.option(node, "do"), state, &value/2)
      end)

    {refused, state} = optional(Node.option(node, "else"), state, &clauses(&1, [], &2))
    {Origin.join(done ++ refused), state}
  end

  defp call("for", node, state) do
    scoped(state, fn state ->
      state =
        node
        |> Node.arguments()
        |> Enum.filter(&(Node.keywords(&1) == []))
        |> Enum.reduce(state, &step/2)

      case Node.option(node, "do") do
        nil -> {:unknown, state}
        body -> body(body, state)
      end
    end)
  end

  defp call("try", node, state), do: blocks(node, state, &body/2)

  defp call("receive", node, state) do
    {_origin, state} = blocks(node, state, &body/2)
    {:unknown, state}
  end

  # ---- Calls ---------------------------------------------------------------

  defp call(name, node, state) do
    {given, state} =
      Enum.map_reduce(node.children, state, fn
        %Node{kind: :fn}, state -> {:unknown, state}
        argument, state -> value(argument, state)
      end)

    {returned, state} = functions_given(name, node, given, state)
    state = state |> record(node, given) |> hand_over(node, given)
    result(name, node, given, returned, state)
  end

  # `[origin]` of a block that can be left out.
  defp optional(nil, state, _read), do: {[], state}

  defp optional(block, state, read) do
    {origin, state} = read.(block, state)
    {[origin], state}
  end

  # The blocks of a call, each with variables of its own.
  defp blocks(node, state, read) do
    {origins, state} =
      Enum.map_reduce(Node.options(node), state, fn {_name, block}, state ->
        scoped(state, &read.(block, &1))
      end)

    {Origin.join(origins), state}
  end

  # `pattern <- value` in a `with` or a `for`.
  defp step(%Node{kind: :call, value: "<-", children: [pattern, value]}, state) do
    {origin, state} = value(value, state)
    bind(state, pattern, origin)
  end

  defp step(node, state), do: node |> value(state) |> elem(1)

  # Runs the functions among the arguments with what the call hands them, and gives the
  # origins of what they return.
  defp functions_given(name, node, given, state) do
    # `Enum.reduce(items, start, fn item, so_far -> .. end)`
    handed = Enum.take(given, if(String.ends_with?(name, "reduce"), do: 2, else: 1))
    passes_on? = Names.root(name) in @passes_on_modules or name in ["then", "tap"]

    {returned, state} =
      Enum.flat_map_reduce(node.children, state, fn
        %Node{kind: :fn} = function, state ->
          {origin, state} = function(function, if(passes_on?, do: handed, else: []), state)
          {[origin], state}

        %Node{kind: :capture} = capture, state when passes_on? ->
          state = state |> record(capture, handed) |> hand_over(capture, handed)
          {[Origin.join(handed)], state}

        _argument, state ->
          {[], state}
      end)

    {returned, state}
  end

  defp record(state, node, given) do
    arguments =
      Map.update(state.arguments, node.id, given, fn before ->
        if length(before) == length(given), do: join_each(before, given), else: given
      end)

    %{state | arguments: arguments}
  end

  defp join_each(before, given),
    do: Enum.zip_with(before, given, fn one, other -> Origin.join([one, other]) end)

  # Gives the project's functions that this can call what it is called with.
  defp hand_over(state, node, given) do
    if Enum.any?(given, &match?(%Outside{}, &1)) do
      node
      |> functions_called(length(given), state)
      |> Enum.reduce(state, &receive_from(&1, given, &2))
    else
      state
    end
  end

  defp receive_from({_module, %{id: id}} = called, given, state) do
    before = state.params[id]

    now =
      before
      |> Enum.zip(Stream.concat(given, Stream.cycle([:unknown])))
      |> Enum.map(fn
        {known, %Outside{} = origin} -> Origin.join([known, origin])
        {known, _origin} -> known
      end)

    cond do
      now == before -> state
      id in state.queued -> %{state | params: %{state.params | id => now}}
      true -> wait(%{state | params: %{state.params | id => now}}, called)
    end
  end

  defp wait(state, {_module, function} = called) do
    waiting = :queue.in(called, state.waiting)
    %{state | waiting: waiting, queued: MapSet.put(state.queued, function.id)}
  end

  # The project's functions that a call in this module can mean, with so many arguments.
  # `value.run` can mean none that this can name: it is a field, or a function of a module
  # that only the running system knows.
  defp functions_called(%Node{value: "." <> _}, _count, _state), do: []

  defp functions_called(node, count, %{module: module} = state) do
    name = SourceModule.full_name(module, node)

    for {_module, function} = called <-
          Workspace.functions_called(state.workspace, module, name),
        is_map_key(state.params, function.id),
        takes?(function, count),
        do: called
  end

  # Can this clause be called with so many arguments?
  defp takes?(%{params: params}, count) do
    optional = Enum.count(params, &Node.call?(&1, ["\\\\"]))
    count in (length(params) - optional)..length(params)//1
  end

  # ---- What a call gives ---------------------------------------------------

  defp result("." <> _ = name, node, given, _returned, state) do
    if String.ends_with?(name, "?"), do: {:fixed, state}, else: {field(node, given, state), state}
  end

  defp result(name, node, given, returned, state) do
    if name in @yes_or_no or name in @own_paths or String.ends_with?(Node.base_name(node), "?") do
      {:fixed, state}
    else
      case Sources.read_by(state.module, node, name, given) do
        nil -> made_of(name, node, given, returned, state)
        outside -> {outside, state}
      end
    end
  end

  # A bare `..` or `...`, as in `Enum.slice(list, ..)` and the Ecto binding `[p, ..., c]`,
  # looks like a call on a value and is a literal.
  defp field(%Node{children: []}, _given, _state), do: :fixed

  # What a value has in a field, or what a function that is a value returns.
  defp field(%Node{children: [_receiver | more]} = node, given, state) do
    name = Node.base_name(node)

    cond do
      origin = Sources.request_field(state.module, node, name) -> origin
      more == [] -> given |> hd() |> Origin.at(name)
      true -> :unknown
    end
  end

  # The functions of the standard library that give something of what they are given.
  defp made_of(name, %Node{children: [_map, key | _]}, [map | given], _returned, state)
       when name in @lookups,
       do: {Origin.join([at_key(map, key) | Enum.drop(given, 1)]), state}

  defp made_of("Map.merge", node, [%Outside{} = map, added | _] = given, _returned, state) do
    case {Enum.at(node.children, 1), added} do
      {%Node{kind: :map} = changes, own} when not is_struct(own) ->
        overwritten(map, changes, state)

      _not_written_out ->
        {Origin.join(given), state}
    end
  end

  defp made_of("Map.put", node, [%Outside{} = map, _key, value], _returned, state) do
    key = node.children |> Enum.at(1) |> written_key()

    case {key, value} do
      {nil, value} -> {Origin.join([map, value]), state}
      {key, %Outside{}} -> {Outside.put(map, key), state}
      {key, _own} -> {Outside.drop(map, MapSet.new([key])), state}
    end
  end

  defp made_of("Map.put_new", _node, [%Outside{} = map, _key, value], _returned, state),
    do: {Origin.join([map, value]), state}

  # `Map.take(map, ~w(name email))`
  defp made_of(name, node, [%Outside{} = map, _keys], _returned, state)
       when name in ["Map.drop", "Map.take"] do
    keys = FieldList.names(state.module, Enum.at(node.children, 1))

    case {name, keys} do
      {"Map.drop", nil} -> {map, state}
      {"Map.drop", keys} -> {Outside.drop(map, keys), state}
      {"Map.take", nil} -> {:unknown, state}
      {"Map.take", keys} -> {Outside.restrict(map, reachable(map, keys)), state}
    end
  end

  defp made_of(name, node, given, returned, state) do
    cond do
      Names.root(name) not in @passes_on_modules and name not in @passes_on ->
        {:unknown, state}

      returned == [] ->
        {Origin.join(given), state}

      Node.base_name(node) in @builds_with_function ->
        between = given |> Enum.drop(1) |> Enum.drop(-1)
        {Origin.join(returned ++ between), state}

      true ->
        {given |> Enum.take(1) |> Origin.join(), state}
    end
  end

  defp reachable(map, keys),
    do: for(key <- keys, Outside.can_set?(map, key), into: MapSet.new(), do: key)

  # What a map of this origin holds at a key.
  defp at_key(origin, key) do
    case written_key(key) do
      nil -> Origin.any_value(origin)
      name -> Origin.at(origin, name)
    end
  end

  # ---- Patterns ------------------------------------------------------------

  # Gives the variables of a pattern what the value they match is.
  defp bind(%Origins{scope: scope} = state, pattern, origin),
    do: %{state | scope: scope |> bindings(pattern, origin, false)}

  defp bind_all(state, [], _given), do: state

  defp bind_all(state, [pattern | patterns], []),
    do: state |> bind(pattern, :unknown) |> bind_all(patterns, [])

  defp bind_all(state, [pattern | patterns], [origin | given]),
    do: state |> bind(pattern, origin) |> bind_all(patterns, given)

  # `request?` says that the value is a `conn`.
  defp bindings(scope, %Node{kind: :var, value: name}, origin, _request?),
    do: Map.put(scope, name, origin)

  defp bindings(scope, %Node{kind: :call, value: "=", children: sides}, origin, _request?) do
    # `"name" = field` leaves one value for the variable.
    exact? = Enum.any?(sides, &(&1.kind in [:atom, :number, :string]))
    origin = if exact?, do: :fixed, else: origin
    # `%{params: params} = conn`
    request? = Enum.any?(sides, &Sources.conn?/1)
    Enum.reduce(sides, scope, &bindings(&2, &1, origin, request?))
  end

  defp bindings(scope, %Node{kind: :call, value: "^"}, _origin, _request?), do: scope

  defp bindings(
         scope,
         %Node{kind: :call, value: call, children: [pattern | _]},
         origin,
         _request?
       )
       when call in ["when", "\\\\", "::"],
       do: bindings(scope, pattern, origin, false)

  defp bindings(scope, %Node{kind: kind, children: items} = pattern, origin, request?)
       when kind in [:map, :struct] do
    request? = request? or pattern.value == "Plug.Conn"

    for %Node{kind: :tuple, children: [key, value]} <- items, reduce: scope do
      scope ->
        matched = if request?, do: Sources.matched_field(key)
        bindings(scope, value, matched || at_key(origin, key), false)
    end
  end

  defp bindings(scope, %Node{children: parts}, origin, _request?),
    do: Enum.reduce(parts, scope, &bindings(&2, &1, origin, false))
end
