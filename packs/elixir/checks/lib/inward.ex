defmodule Adherence.Inward do
  @moduledoc "Does the core of a Phoenix project do without its web layer?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Layers, Names, Node, SourceModule, Verdict, Workspace}

  @impl true
  def check(workspace, _config) do
    {web, core} = workspace |> Workspace.running_modules() |> Enum.split_with(&web?/1)
    roots = for module <- web, Layers.web_name?(module.name), uniq: true, do: root(module.name)

    if roots == [] or core == [],
      do:
        Verdict.not_applicable(%{web_layers: roots, core_modules: length(core)}, [
          "the project has no `..Web` namespace next to a core"
        ]),
      else: judge(core, roots)
  end

  defp web?(module),
    do: Layers.web?(module) or Enum.any?(module.file.parts, &String.ends_with?(&1, "_web"))

  defp judge(core, roots) do
    found =
      for module <- core,
          not SourceModule.uses?(module, ["Application"]),
          {node, _around} <- module.code,
          name = web_name(node, roots),
          do: {starts?(module), %{where: SourceModule.where(module, node), names: name}}

    found = Enum.uniq_by(found, fn {_starts?, one} -> one.where end)
    faults = for {false, one} <- found, do: one
    starts = for {true, one} <- found, do: one

    Judgement.of(
      %{
        web_layers: roots,
        core_modules: length(core),
        names_of_the_web_layer_in_the_core: faults,
        names_of_the_web_layer_in_supervisors: starts
      },
      [{faults, "line(s) of the core name a module of the web layer"}],
      "none of the #{length(core)} module(s) of the core names a module of the web layer",
      "A check cannot tell whether the web layer holds rules that belong in the core.",
      [
        {starts, "line(s) of a supervisor name a module of the web layer",
         "Look whether it does more than start it."}
      ]
    )
  end

  # The application, and a supervisor of a part of it, put the two layers together.
  defp starts?(module), do: SourceModule.uses?(module, ["Supervisor"])

  # Also `ShopWeb.Endpoint.broadcast(..)`, `&ShopWeb.Url.home/0` and `%ShopWeb.Page{}`.
  defp web_name(%Node{kind: kind, value: name}, roots)
       when kind in [:alias, :call, :capture, :module, :struct] and is_binary(name),
       do: if(root(name) in roots, do: name)

  defp web_name(%Node{}, _roots), do: nil

  defp root(name), do: Names.root(name) || name
end
