defmodule Adherence.ListAppends do
  @moduledoc """
  Does a loop build its list by adding at the end?

  `list ++ [item]` copies all of `list`, so a loop that does it for each item takes a time
  that grows with the square of the length. `list ++ more` copies as much.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, SourceModule, Verdict, Workspace}

  @reduces ~w(Enum.reduce Enum.reduce_while Stream.transform Enum.flat_map_reduce Enum.map_reduce)
  @updates ~w(Keyword.update Map.update Map.update! update_in)

  @impl true
  def check(workspace, _config) do
    modules = Workspace.running_modules(workspace)

    loops =
      for module <- modules, {node, _around} <- module.code, loop = loop(node), do: {module, loop}

    recursive =
      for module <- modules,
          function <- SourceModule.functions_in_order(module),
          function.body != nil,
          do: {module, function}

    appends =
      for(
        {module, {accumulator, body}} <- loops,
        at <- appends(body, accumulator),
        do: {module, at}
      ) ++
        for {module, function} <- recursive, at <- carried(function), do: {module, at}

    found =
      appends
      |> Enum.uniq_by(fn {_module, node} -> node.id end)
      |> Enum.sort_by(fn {_module, node} -> node.id end)
      |> Enum.map(fn {module, node} -> %{where: SourceModule.where(module, node)} end)

    if modules == [],
      do: Verdict.not_applicable(%{loops: 0}, ["the project has no running system"]),
      else: judge(length(loops), found)
  end

  defp judge(loops, found) do
    Judgement.of(
      %{loops_with_an_accumulator: loops, lists_built_at_the_end: found},
      [{found, "place(s) in a loop add to the end of the list that the loop builds"}],
      "none of the #{loops} loop(s) with an accumulator visibly adds to the end of a list",
      "A check cannot see a list that another function adds to."
    )
  end

  # `{names of the accumulator, body}` for each clause of a loop, as one pair.
  defp loop(%Node{kind: :call, value: name, children: [collection | _] = arguments})
       when name in @reduces do
    fun = Enum.find(Enum.reverse(arguments), &(&1.kind == :fn))
    names = if fun, do: accumulators(fun), else: MapSet.new()
    if fun != nil and grows?(collection) and not counted?(fun, names), do: {names, fun}
  end

  # `for item <- items, reduce: [] do list -> .. end`
  defp loop(%Node{kind: :call, value: "for"} = node) do
    body = Node.option?(node, "reduce") && Node.option(node, "do")
    sources = for %Node{value: "<-", children: [_, source]} <- node.children, do: source

    if body && Enum.any?(sources, &grows?/1) do
      names =
        for {[pattern | _], _guard, _body} <- Node.clauses(body), do: variables(pattern)

      {MapSet.new(Enum.concat(names)), body}
    end
  end

  defp loop(_node), do: nil

  # `if length(batch) >= 32, do: {:halt, batch}`: the loop itself ends it at a length.
  defp counted?(fun, names) do
    Node.any?(fun, fn node ->
      Node.call?(node, ~w(< <= == > >=)) and
        Enum.any?(node.children, fn side ->
          Node.call?(side, ["length"]) and of?(hd(side.children), names)
        end)
    end)
  end

  # What the code itself lists cannot grow.
  defp grows?(%Node{kind: :list}), do: false

  defp grows?(%Node{kind: :call, value: "..", children: ends}),
    do: not Enum.all?(ends, &(&1.kind == :number))

  defp grows?(%Node{}), do: true

  defp accumulators(fun) do
    names =
      for {[_, _ | _] = patterns, _guard, _body} <- Node.clauses(fun),
          do: variables(List.last(patterns))

    MapSet.new(Enum.concat(names))
  end

  defp variables(pattern), do: for(%Node{kind: :var, value: name} <- Node.walk(pattern), do: name)

  # The last one, in what `{:halt, result}` ends the loop with, runs once.
  defp appends(%Node{kind: :tuple, children: [%Node{kind: :atom, value: "halt"} | _]}, _names),
    do: []

  defp appends(%Node{children: children} = node, names) do
    own = if of?(appended(node), names), do: [node], else: []
    own ++ Enum.flat_map(children, &appends(&1, names))
  end

  # The list in `list ++ [item]` or `list ++ more`, or in
  # `Map.update(map, key, [item], &(&1 ++ [item]))`.
  defp appended(%Node{kind: :call, value: "++", children: [list, added]}),
    do: if(adds?(added), do: list)

  defp appended(%Node{kind: :call, value: name, children: [map | _]} = node)
       when name in @updates do
    if Enum.any?(node.children, &adds_to_its_argument?/1), do: map
  end

  defp appended(_node), do: nil

  # `before ++ [item | rest]` puts an item back in its place, and adds none at the end.
  defp adds?(%Node{kind: :list, children: items}),
    do: items != [] and not Enum.any?(items, &Node.call?(&1, ["|"]))

  defp adds?(%Node{}), do: true

  defp adds_to_its_argument?(%Node{kind: :fn, value: "&", children: [body]}),
    do: appended_name(body) == "&1"

  defp adds_to_its_argument?(%Node{kind: :fn} = fun) do
    Enum.any?(Node.clauses(fun), fn {patterns, _guard, body} ->
      match?([%Node{kind: :var}], patterns) and appended_name(body) == hd(patterns).value
    end)
  end

  defp adds_to_its_argument?(%Node{}), do: false

  defp appended_name(%Node{kind: :call, value: "++"} = node) do
    case appended(node) do
      %Node{kind: :var, value: name} -> name
      _other -> nil
    end
  end

  defp appended_name(%Node{}), do: nil

  # The accumulator, or something in it: `list`, `state.items`, `state.a.b`.
  defp of?(%Node{kind: :var, value: name}, names), do: name in names
  defp of?(%Node{kind: :call, value: "." <> _, children: [from]}, names), do: of?(from, names)
  defp of?(_other, _names), do: false

  # ---- Functions that call themselves --------------------------------------

  # `defp collect([item | rest], list), do: collect(rest, list ++ [item])`: it goes on with
  # the rest of a list, and gives itself the longer list.
  defp carried(function) do
    rests =
      for param <- function.params,
          %Node{kind: :call, value: "|", children: [_, %Node{kind: :var} = rest]} <-
            Node.walk(param),
          do: rest.value

    given = for %Node{kind: :var, value: name} <- function.params, do: name

    for %Node{kind: :call, children: arguments} = call <- Node.walk(function.body),
        call.value == function.name,
        length(arguments) == length(function.params),
        Enum.any?(arguments, &(&1.kind == :var and &1.value in rests)),
        argument <- arguments,
        list = appended(argument),
        of?(list, given),
        do: argument
  end
end
