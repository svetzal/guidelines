defmodule Adherence.AtomicWrites do
  @moduledoc """
  Does a failure in a transaction take all of it back, and which writes go together
  without one?

  `Repo.transaction/1` with a function takes the writes back when the function raises or
  calls `Repo.rollback/1`. An `{:error, changeset}` that the function drops or returns is
  committed with the rest. `Repo.transact/1` takes them back for an `{:error, reason}` that
  the function returns.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, Place, Repositories, SourceModule, Verdict, Workspace}

  @takes_back ~w(raise reraise throw exit)
  @choices ~w(case cond if unless receive try)

  @impl true
  def check(workspace, _config) do
    repositories = Repositories.names(workspace)

    looked = %{
      workspace: workspace,
      writes: Repositories.wanted(repositories, Repositories.writes()),
      tagged: Repositories.wanted(repositories, Repositories.tagged_writes()),
      rollback: Repositories.wanted(repositories, ["rollback"])
    }

    calls = Repositories.calls(workspace, Repositories.writes())
    if calls == [], do: without_writes(), else: judge(looked, calls)
  end

  defp without_writes,
    do: Verdict.not_applicable(%{writes: 0}, ["the running system writes nothing with Ecto"])

  defp judge(looked, calls) do
    transactions = Repositories.calls(looked.workspace, ~w(transaction transact))

    works =
      for {module, place, name} <- transactions, work <- works(place), do: {module, work, name}

    dropped = for {module, work, _name} <- works, one <- dropped(module, work, looked), do: one

    returned =
      for {module, work, "transaction"} <- works, one <- returned(module, work, looked), do: one

    signals = %{
      writes: length(calls),
      transactions: length(transactions),
      failures_dropped_in_a_transaction: dropped,
      failures_returned_from_a_transaction: returned,
      writes_together_without_a_transaction: loose(looked, works)
    }

    Judgement.of(
      signals,
      [
        {dropped,
         "write(s) in a transaction drop their answer, so the rest is committed when one fails"},
        {returned,
         "transaction(s) return an error of a later write and never roll back, so the writes before it are committed"}
      ],
      "no transaction of the #{length(transactions)} here visibly commits after a write in it failed",
      "A check cannot tell which writes belong together.",
      [
        {signals.writes_together_without_a_transaction,
         "function(s) make more than one write, one after the other, and no transaction is visible",
         "Decide whether the first may stay when a later one fails."}
      ]
    )
  end

  # The code of the function that a transaction is given.
  defp works({node, around}) do
    for %Node{kind: :fn} = work <- node.children, do: {work, [node | around]}
  end

  # ---- A failure that nobody sees ------------------------------------------

  defp dropped(module, work, looked) do
    for {node, _around} = place <- Place.walk(work),
        Repositories.asked(module, node, looked.tagged) != nil,
        # With `on_conflict: :nothing` and the like, a failure can still be an error.
        dropped?(place, elem(work, 0)),
        do: %{where: SourceModule.where(module, node), call: node.value}
  end

  # Does nothing take the value? What a body ends with is the value of what holds it.
  defp dropped?({%Node{id: id}, _around}, %Node{id: id}), do: false

  defp dropped?({node, [parent | _]} = place, work) do
    outer = Place.parent(place)

    case parent do
      %Node{kind: :block, children: statements} ->
        List.last(statements).id != node.id or dropped?(outer, work)

      %Node{kind: :call, value: "=", children: [%Node{kind: :var, value: "_" <> _}, _value]} ->
        dropped?(outer, work)

      # Out of `do: ..` and `pattern -> ..` to the call that has them.
      %Node{kind: kind} when kind in [:tuple, :clause, :list] ->
        node.kind != :atom and in_a_choice?(outer) and dropped?(outer, work)

      %Node{kind: :call, value: name} when name in @choices ->
        List.last(parent.children).id == node.id and dropped?(outer, work)

      %Node{kind: :fn, id: id} when id != work.id ->
        match?({_fn, [%Node{value: "Enum.each"} | _]}, outer)

      _other ->
        false
    end
  end

  defp dropped?(_place, _work), do: false

  defp in_a_choice?({_node, around}) do
    holder = Enum.find(around, &(&1.kind not in [:tuple, :clause, :list]))
    holder != nil and (Node.call?(holder, @choices) or holder.kind == :fn)
  end

  # ---- A failure that comes back as a value --------------------------------

  defp returned(module, {work, _around} = place, looked) do
    for {%Node{kind: :call, value: "with"} = node, _} = inner <- Place.walk(place),
        last?(inner, work),
        steps = Enum.filter(node.children, &Node.call?(&1, ["<-"])),
        writes = Enum.filter(steps, &tagged_step?(module, &1, looked)),
        length(writes) > 1,
        not Enum.any?(Node.walk(work), &takes_back?(module, &1, looked)),
        do: %{where: SourceModule.where(module, node), call: "with"}
  end

  # Is it what the function gives back?
  defp last?({%Node{kind: :call}, [%Node{kind: :fn, id: id} | _]}, %Node{id: id}), do: true

  defp last?({_node, [%Node{kind: :clause} | _]} = place, work),
    do: match?({_, [%Node{id: id} | _]} when id == work.id, Place.parent(place))

  defp last?({node, [%Node{kind: :block, children: statements} | _]} = place, work),
    do: List.last(statements).id == node.id and last?(Place.parent(place), work)

  defp last?(_place, _work), do: false

  defp tagged_step?(module, %Node{children: [pattern, value]}, looked),
    do:
      match?(%Node{kind: :tuple, children: [%Node{kind: :atom, value: "ok"} | _]}, pattern) and
        writes?(module, value, looked)

  # Anything that can end the transaction in another way: also a function of the project,
  # which can do it out of sight, when it is not one of the steps.
  defp takes_back?(module, node, looked) do
    Repositories.asked(module, node, looked.rollback) != nil or
      Node.call?(node, @takes_back) or
      (Node.call?(node, ["with"]) and handled_elsewhere?(module, node, looked))
  end

  defp handled_elsewhere?(module, node, looked) do
    otherwise = Node.option(node, "else")

    otherwise != nil and
      Enum.any?(
        Node.walk(otherwise),
        &(&1.kind == :call and
            Workspace.functions_called(looked.workspace, module, &1.value) != [])
      )
  end

  defp writes?(module, node, looked),
    do: Repositories.reached?(looked.workspace, module, node, looked.writes, 2)

  # ---- Writes without a transaction ----------------------------------------

  defp loose(looked, works) do
    inside = for {_module, {work, _}, _name} <- works, do: work
    within = functions_within(looked, works)

    for module <- Workspace.running_modules(looked.workspace),
        function <- SourceModule.functions_in_order(module),
        function.kind in ["def", "defp"] and function.body != nil and function.id not in within,
        not multi?(function.body),
        longest(module, function.body, looked, inside) > 1,
        do: %{where: SourceModule.where(module, elem(function.place, 0)), function: function.name}
  end

  # The steps of an `Ecto.Multi` are run together by it.
  defp multi?(body), do: Node.any?(body, &String.starts_with?(&1.value || "", "Ecto.Multi."))

  # The functions that a transaction calls, and those that they call.
  defp functions_within(looked, works) do
    starts = for {module, {work, _}, _name} <- works, do: {module, work}
    reach(looked.workspace, starts ++ given_to_wrappers(looked.workspace), MapSet.new())
  end

  # The code that is given to a function of the project which starts a transaction.
  defp given_to_wrappers(workspace) do
    wanted = Repositories.wanted(Repositories.names(workspace), ~w(transaction transact))

    for module <- Workspace.running_modules(workspace),
        {%Node{kind: :call, children: [_ | _]} = node, _around} <- module.code,
        given = Enum.filter(node.children, &(&1.kind in [:fn, :capture])),
        given != [],
        {owner, function} <-
          Workspace.functions_called(workspace, module, SourceModule.full_name(module, node)),
        function.body != nil,
        Node.any?(function.body, &(Repositories.asked(owner, &1, wanted) != nil)),
        code <- given,
        do: {module, code}
  end

  defp reach(_workspace, [], seen), do: seen

  defp reach(workspace, [{module, code} | rest], seen) do
    called =
      for %Node{kind: kind} = node when kind in [:call, :capture] <- Node.walk(code),
          {owner, function} <-
            Workspace.functions_called(workspace, module, SourceModule.full_name(module, node)),
          function.id not in seen and function.body != nil,
          do: {owner, function}

    seen =
      Enum.reduce(called, seen, fn {_owner, function}, seen -> MapSet.put(seen, function.id) end)

    reach(workspace, for({owner, function} <- called, do: {owner, function.body}) ++ rest, seen)
  end

  # How many writes can run one after the other. Of the ways through a `case` only one is
  # taken, and what a transaction holds counts as one write.
  defp longest(module, node, looked, inside) do
    each = fn nodes -> Enum.map(nodes, &longest(module, &1, looked, inside)) end

    cond do
      Enum.any?(inside, &(&1.id == node.id)) ->
        1

      Repositories.asked(module, node, looked.writes) != nil ->
        1

      node.kind == :fn ->
        0

      node.kind == :list and match?([%Node{kind: :clause} | _], node.children) ->
        most(each.(node.children))

      node.kind == :block and match?([%Node{kind: :clause} | _], node.children) ->
        most(each.(node.children))

      node.kind == :list and blocks?(node) ->
        most(each.(node.children))

      true ->
        Enum.sum(each.(node.children))
    end
  end

  # `[do: .., else: ..]`
  defp blocks?(node),
    do: Enum.any?(Node.keywords(node), fn {name, _} -> name in ~w(else rescue catch) end)

  defp most([]), do: 0
  defp most(counts), do: Enum.max(counts)
end
