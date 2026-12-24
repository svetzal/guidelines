defmodule Adherence.Upserts do
  @moduledoc """
  Does the code look for a record first and make one when there is none?

  Two writes at the same time both find nothing. With a unique index one of them fails, and
  without one there are two records.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Migrations, Node, Repositories, Schemas, SourceModule, Verdict}
  alias Adherence.{Workspace}

  @finds ~w(get_by get_by! one)
  @makes ~w(insert insert! insert_or_update insert_or_update!)

  @impl true
  def check(workspace, _config) do
    repositories = Repositories.names(workspace)
    makes = Repositories.calls(workspace, @makes)

    looked = %{
      workspace: workspace,
      finds: Repositories.wanted(repositories, @finds),
      makes: Repositories.wanted(repositories, @makes),
      schemas: Schemas.all(workspace),
      steps: Migrations.steps(workspace)
    }

    if makes == [],
      do: Verdict.not_applicable(%{inserts: 0}, ["the running system inserts nothing with Ecto"]),
      else: judge(looked, makes)
  end

  defp judge(looked, makes) do
    upserts =
      for {_module, {node, _around}, _name} <- makes, Node.option?(node, "on_conflict"), do: node

    found =
      for module <- Workspace.running_modules(looked.workspace),
          function <- SourceModule.functions_in_order(module),
          function.body != nil,
          {node, key} <- looks_first(module, function, looked) do
        finding = %{where: SourceModule.where(module, node), looks_for: key.columns}
        {if(locked?(function), do: :held, else: indexed(key, looked)), finding}
      end

    [bare, held] = for kind <- [:bare, :held], do: for({^kind, one} <- found, do: one)

    aimless =
      for {module, {node, _around}, _name} <- makes,
          conflict = Node.option(node, "on_conflict"),
          not Node.atom?(conflict, ["raise"]) and not Node.option?(node, "conflict_target"),
          do: %{where: SourceModule.where(module, node)}

    mysql? = Repositories.adapter?(looked.workspace, "Ecto.Adapters.MyXQL")

    signals = %{
      inserts: length(makes),
      inserts_with_on_conflict: length(upserts),
      looked_for_first_without_a_unique_index: bare,
      looked_for_first: held,
      on_conflict_without_a_target: if(mysql?, do: [], else: aimless)
    }

    Judgement.of(
      signals,
      [
        {bare,
         "place(s) look for a record and insert one when there is none, and no unique index stops a second one"}
      ],
      "no code here visibly looks for a record and inserts it without a unique index that stops a second one",
      "A check cannot tell which inserts can come twice.",
      [
        {held, "place(s) look for a record and insert one when there is none",
         "Two at the same time can both find nothing. Decide whether the insert should have `on_conflict` and `conflict_target`."},
        {signals.on_conflict_without_a_target,
         "insert(s) have `on_conflict` without a `conflict_target`, so a conflict with any index counts",
         "Look whether one of them would hide a mistake."}
      ]
    )
  end

  # ---- Look first, then insert ---------------------------------------------

  # `{node, key}` for each lookup by columns, with the insert of a record of that schema
  # where it finds nothing.
  defp looks_first(module, function, looked) do
    body = Node.walk(function.body)

    for %Node{kind: :call} = node <- body,
        absent <- absent(node),
        lookup = lookup(module, subject(node, body), looked),
        makes?(module, absent, node, looked),
        do: {node, lookup}
  end

  # What a `case` or an `||` does when there is nothing.
  defp absent(%Node{value: "case", children: [_subject | _]} = node) do
    for {[%Node{kind: :atom, value: "nil"}], _guard, body} <-
          node |> Node.option("do") |> clauses(),
        do: body
  end

  defp absent(%Node{value: "||", children: [_found, other]}), do: [other]
  defp absent(%Node{}), do: []

  defp clauses(nil), do: []
  defp clauses(block), do: Node.clauses(block)

  # The value of a variable that is set once.
  defp subject(%Node{children: [%Node{kind: :var, value: name} | _]}, body) do
    case for %Node{kind: :call, value: "=", children: [%Node{kind: :var, value: ^name}, value]} <-
               body,
             do: value do
      [value] -> value
      _none_or_more -> nil
    end
  end

  defp subject(%Node{children: [subject | _]}, _body), do: subject

  defp lookup(_module, nil, _looked), do: nil

  defp lookup(
         module,
         %Node{kind: :call, children: [%Node{kind: :module, value: schema}, by | _]} = node,
         looked
       ) do
    columns = for {name, _value} <- Node.keywords(by), do: name

    if Repositories.asked(module, node, looked.finds) in ["get_by", "get_by!"] and columns != [],
      do: %{schema: looked.schemas[schema], columns: Enum.sort(columns)}
  end

  defp lookup(_module, %Node{}, _looked), do: nil

  # An insert there, or an empty record that a later `insert_or_update` writes. An insert
  # with `on_conflict` is ready for a second one.
  defp makes?(module, absent, node, looked) do
    Enum.any?(Node.walk(absent), fn inner ->
      Repositories.asked(module, inner, looked.makes) != nil and
        not Node.option?(inner, "on_conflict")
    end) or (absent.kind == :struct and written_later?(module, node, looked))
  end

  # `Repo.get_by(..) || %Setting{}`, as an argument of the insert, or before it.
  defp written_later?(module, node, looked) do
    Enum.any?(module.code, fn {inner, _around} ->
      Repositories.asked(module, inner, looked.makes) in ~w(insert_or_update insert_or_update!) and
        Node.inside?(node, inner) and not Node.option?(inner, "on_conflict")
    end)
  end

  # A lock can make one wait for the other.
  defp locked?(function) do
    Node.any?(function.body, fn node ->
      node.value == "lock" or (is_binary(node.value) and node.value =~ ~r/advisory|FOR UPDATE/i) or
        (node.kind == :call and Node.base_name(node) =~ ~r/lock/)
    end)
  end

  # ---- The index -----------------------------------------------------------

  defp indexed(%{schema: nil}, _looked), do: :held

  defp indexed(%{schema: schema, columns: columns}, looked) do
    made? =
      Enum.any?(
        looked.steps,
        &match?({_module, {:table, table, true, _}} when table == schema.table, &1)
      )

    keys =
      for {_module, step} <- looked.steps, of?(step, schema.table), do: key(step)

    # Fields of an association are asked for by its key.
    cond do
      not made? or schema.renamed? -> :held
      Enum.any?(keys, &(&1 -- columns == [])) -> :held
      Enum.any?(Migrations.texts(looked.steps), &String.contains?(&1, schema.table)) -> :held
      true -> :bare
    end
  end

  defp of?({:unique, table, _columns, _name, _node}, wanted), do: table == wanted

  defp of?({:column, table, _column, node}, wanted),
    do: table == wanted and match?(%Node{value: "true"}, Node.option(node, "primary_key"))

  defp of?(_step, _wanted), do: false

  defp key({:unique, _table, columns, _name, _node}), do: columns
  defp key({:column, _table, column, _node}), do: [column]
end
