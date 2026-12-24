defmodule Adherence.ModuleOrder do
  @moduledoc "Do the public functions of a module come before its private ones?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, SourceModule, Verdict, Workspace}

  @impl true
  def check(workspace, _config) do
    modules =
      for module <- Workspace.running_modules(workspace),
          functions = own(module),
          Enum.any?(functions, &private?/1) and not Enum.all?(functions, &private?/1),
          do: {module, functions}

    if modules == [],
      do: Verdict.not_applicable(%{modules: 0}, ["no module has public and private functions"]),
      else: judge(modules)
  end

  defp judge(modules) do
    mixed =
      for {module, functions} <- modules, [first | _] = late <- [late(functions)] do
        names = late |> Enum.map(& &1.name) |> Enum.uniq()
        %{where: SourceModule.where(module, elem(first.place, 0)), functions: names}
      end

    Judgement.of(
      %{modules: length(modules), public_functions_after_a_private_one: mixed},
      [{mixed, "module(s) have a public function after a private one"}],
      "in each of the #{length(modules)} module(s) with both, the public functions come first",
      "A check cannot tell whether functions that belong together are beside each other."
    )
  end

  defp private?(function), do: function.kind in ["defp", "defmacrop"]

  # Those of a behaviour, and those with `@doc false`, are no part of the module's own API.
  defp own(module) do
    functions = SourceModule.functions_in_order(module)

    other =
      for %{place: {node, [%Node{kind: :block} = block | _]}} = function <- functions,
          other?(block, node),
          into: MapSet.new(),
          do: function.name

    Enum.reject(functions, &(&1.name in other))
  end

  # Is there an `@impl` or a `@doc false` on it?
  defp other?(block, node) do
    block.children
    |> Enum.take_while(&(&1.id != node.id))
    |> Enum.reverse()
    |> Enum.take_while(&(&1.kind in [:define, :other]))
    |> Enum.any?(&(&1.value in ["impl", "@doc false"]))
  end

  # A clause of a function that began before the private ones is no new function.
  defp late(functions) do
    {early, rest} = Enum.split_while(functions, &(not private?(&1)))
    known = MapSet.new(early, & &1.name)
    Enum.reject(rest, &(private?(&1) or &1.name in known))
  end
end
