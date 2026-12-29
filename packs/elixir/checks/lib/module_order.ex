defmodule Adherence.ModuleOrder do
  @moduledoc """
  Do the private functions of a module stand beside the code that uses them?

  Public functions in a row, with the private ones after them, are a group. A helper in the
  last group can serve all of the module. Another belongs to its own group.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, SourceModule, Templates, Workspace}

  @impl true
  def check(workspace, _config) do
    {templates, unread} = Templates.sorted(workspace)
    templates = Enum.group_by(templates, &{&1.path, &1.module && &1.module.name})

    modules =
      for module <- Workspace.running_modules(workspace),
          runs = runs(module, Map.get(templates, {module.file.path, module.name}, [])),
          Enum.any?(runs, & &1.private?) and not Enum.all?(runs, & &1.private?),
          do: {module, runs}

    # A helper can have its user in a template that nothing here can read.
    unread_paths = MapSet.new(unread, &(&1.where |> String.split(":") |> hd()))
    sure = Enum.reject(modules, fn {module, _runs} -> module.file.path in unread_paths end)

    if modules == [],
      do:
        Templates.nothing_in(%{modules: 0}, "no module has public and private functions", unread),
      else: judge(sure, unread)
  end

  defp judge(modules, unread) do
    stranded =
      for {module, runs} <- modules, helper <- stranded(runs) do
        %{where: SourceModule.where(module, helper.node), function: helper.name}
      end

    Judgement.of(
      %{
        modules: length(modules),
        helpers_away_from_their_users: stranded,
        templates_that_cannot_be_read: unread
      },
      [{stranded, "private function(s) stand among public ones that do not use them"}],
      "in each of the #{length(modules)} module(s) with both, a private function stands " <>
        "beside code that uses it, or after the public ones",
      "A check cannot tell whether public functions that belong together are beside each other.",
      [Templates.unread_question(unread)]
    )
  end

  defp stranded(runs) do
    groups = groups(runs)
    private = for run <- runs, run.private?, do: {run.name, run.uses}
    calls = Enum.group_by(private, &elem(&1, 0), &elem(&1, 1))
    used = for run <- runs, name <- run.uses, name != run.name, into: MapSet.new(), do: name

    # The private functions at the end can serve every group.
    for {group, [next | _]} <- Enum.zip(groups, Enum.drop(groups, 1)),
        served = served(group, calls),
        {helper, index} <- Enum.with_index(group),
        helper.kind == "defp" and helper.name in used and helper.name not in served,
        # One that serves a helper beside it moves with that one.
        not Enum.any?(group, &(&1.name != helper.name and helper.name in &1.uses)),
        not leads_to_user?(helper, Enum.drop(group, index + 1), next),
        do: helper
  end

  # What the public functions of a group use, also through other private functions.
  defp served(group, calls) do
    group |> Enum.reject(& &1.private?) |> Enum.flat_map(& &1.uses) |> reach(calls, MapSet.new())
  end

  defp reach([], _calls, seen), do: seen

  defp reach([name | rest], calls, seen) do
    if name in seen do
      reach(rest, calls, seen)
    else
      more = calls |> Map.get(name, []) |> Enum.flat_map(&MapSet.to_list/1)
      reach(more ++ rest, calls, MapSet.put(seen, name))
    end
  end

  # A helper right above its user is beside it too.
  defp leads_to_user?(helper, below, next) do
    Enum.all?(below, & &1.private?) and helper.name in next.uses
  end

  # Private functions before the first public one are a group of their own.
  defp groups(runs) do
    Enum.chunk_while(
      runs,
      [],
      fn
        %{private?: false} = run, [%{private?: true} | _] = group ->
          {:cont, Enum.reverse(group), [run]}

        run, group ->
          {:cont, [run | group]}
      end,
      &{:cont, Enum.reverse(&1), []}
    )
  end

  # Clauses with one name that follow each other are one run, whatever their arity.
  defp runs(module, templates) do
    functions = SourceModule.functions_in_order(module)
    in_templates = in_templates(functions, templates)

    functions
    |> Enum.reject(&(&1.name == ""))
    |> Enum.chunk_by(&{&1.name, private?(&1)})
    |> Enum.map(fn [first | _] = clauses ->
      %{
        node: elem(first.place, 0),
        name: first.name,
        kind: first.kind,
        private?: private?(first),
        uses:
          for(
            clause <- clauses,
            name <- names_in(clause) ++ Map.get(in_templates, clause.id, []),
            into: MapSet.new(),
            do: name
          )
      }
    end)
  end

  defp private?(function), do: function.kind in ["defp", "defmacrop"]

  defp names_in(function) do
    for part <- [function.body | function.params], part != nil, name <- called(part), do: name
  end

  # What each function uses in its templates: a component is called by its tag.
  defp in_templates(functions, templates) do
    uses =
      for template <- templates,
          {node, _around} <- Templates.walk(template),
          function = holder(functions, node.line),
          do: {function.id, tag(node)}

    codes =
      for template <- templates,
          {code, line} <- Templates.code(template),
          function = holder(functions, line),
          name <- called(code),
          do: {function.id, name}

    Enum.group_by(uses ++ codes, &elem(&1, 0), &elem(&1, 1))
  end

  defp tag(%{kind: :tag, name: "." <> component}), do: component
  defp tag(_node), do: nil

  defp called(code),
    do: for(%Node{kind: k, value: v} <- Node.walk(code), k in [:call, :capture], do: v)

  # The last function that starts before the line.
  defp holder(functions, line) do
    functions
    |> Enum.take_while(fn %{place: {node, _around}} -> node.line <= line end)
    |> List.last()
  end
end
