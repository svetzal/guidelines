defmodule Adherence.DependencyLifecycle do
  @moduledoc """
  Does anything here look for retired packages?

  No gate has to stop for one, and a person can look. So a run whose failure stops nothing
  counts, and so does a document that says to do it. A report of outdated packages is not
  asked for, because a service outside the repository can give it.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Documents, Gates, GateVerdict, MixFile, Repository, Verdict}

  @update_services ~w(.github/dependabot.yml .github/dependabot.yaml .github/renovate.json renovate.json renovate.json5 .renovaterc .renovaterc.json)

  @impl true
  def check(workspace, _config) do
    gates = Gates.read(workspace)

    if gates.mix_file != nil and MixFile.deps(gates.mix_file) == [],
      do: Verdict.not_applicable(%{dependencies: 0}, ["mix.exs names no dependency"]),
      else: judge(workspace, gates)
  end

  defp judge(workspace, gates) do
    audits =
      Enum.filter(gates.runs, &(&1.task == "hex.audit" and GateVerdict.of_project?(gates, &1)))

    outdated = Enum.filter(gates.runs, &(&1.task == "hex.outdated"))
    written = written(workspace, gates)
    lacks? = audits == [] and written == []

    GateVerdict.judge(gates, %{
      runs: audits ++ outdated,
      lacks:
        if(lacks?,
          do: [
            GateVerdict.lack(
              "no gate or workflow runs `mix hex.audit`, and no alias or document names it",
              []
            )
          ],
          else: []
        ),
      notes:
        if(audits == [] and not lacks?,
          do: ["no gate or workflow runs `mix hex.audit`"],
          else: []
        ),
      limit:
        "A check cannot tell whether anybody looks at the retired and outdated packages, and decides about each.",
      questions: [
        {if(audits == [], do: written, else: []),
         "place(s) name `mix hex.audit` or set up a service for updates",
         "Look whether somebody does this as a routine."}
      ]
    })
  end

  defp written(workspace, gates) do
    alias_line =
      with file when file != nil <- gates.mix_file,
           aliases when aliases != nil <- MixFile.value(file, "aliases"),
           true <- Adherence.Node.any?(aliases, &names_it?/1) do
        [%{where: MixFile.where_matches(%{gates.mix_file | path: "mix.exs"}, ~r/\bhex\.audit\b/)}]
      else
        _no_alias -> []
      end

    services =
      for path <- @update_services,
          Repository.exists?(gates.repository, path),
          inside = Repository.from_project(gates.repository, path),
          do: %{where: inside}

    alias_line ++ Documents.naming(workspace.root, ~r/\bhex\.audit\b/) ++ services
  end

  defp names_it?(node), do: node.kind == :string and node.value =~ ~r/\bhex\.audit\b/
end
