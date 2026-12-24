defmodule Adherence.SobelowGate do
  @moduledoc """
  Does a gate stop for what Sobelow finds in a Phoenix project?

  Sobelow passes with findings unless `--exit`, or `exit` in `.sobelow-conf`, says which
  level is a failure.
  """

  @behaviour Adherence.Runner

  alias Adherence.{
    Commands,
    Gates,
    GateVerdict,
    Node,
    Repository,
    SourceModule,
    Syntax,
    Verdict,
    Workspace
  }

  @settings ".sobelow-conf"

  @impl true
  def check(workspace, _config) do
    if Enum.any?(
         Workspace.running_modules(workspace),
         &SourceModule.uses?(&1, ["Phoenix.Router", "Phoenix.Endpoint"])
       ),
       do: workspace |> Gates.read() |> judge(workspace),
       else: Verdict.not_applicable(%{}, ["the project has no router or endpoint of Phoenix"])
  end

  defp judge(gates, workspace) do
    settings = settings(gates)

    scans? =
      &(&1.task == "sobelow" and
          not Enum.any?(&1.arguments, fn a ->
            a =~ ~r/\A--(?:save-config|mark-skip-all|clear-skip|version|details|all-details)/
          end))

    stops? = &(scans?.(&1) and why_not(&1, settings) == nil)
    {counted, lost} = GateVerdict.runs(gates, stops?)
    {near, _} = GateVerdict.runs(gates, &(scans?.(&1) and not stops?.(&1)))

    lacks =
      if counted == [] do
        [GateVerdict.lack("no gate stops for a finding of `mix sobelow --config`", lost)] ++
          for(
            run <- Enum.take(near, 1),
            do: %{text: "#{GateVerdict.describe(run)}: #{why_not(run, settings)}", runs: [run]}
          )
      else
        []
      end

    GateVerdict.judge(gates, %{
      runs: counted,
      lacks: lacks,
      limit:
        "A check cannot tell whether the last run of the gate passed, or whether each finding that is left out was looked at.",
      questions: [
        {left_out(gates, settings), "place(s) leave findings of Sobelow out",
         "Look whether each one has a low severity or a written reason."},
        {Enum.reject([settings["exit"]], &(&1 == nil or level(&1) != :unknown))
         |> Enum.map(&at/1), "setting(s) for `exit` are worked out",
         "Look whether a medium finding is a failure."},
        GateVerdict.other_projects(workspace, gates, stops?)
      ]
    })
  end

  defp why_not(run, settings) do
    conf = if "--no-config" in run.arguments, do: %{}, else: settings
    # `--exit` without a level is one for each finding.
    exit = Commands.value(run.arguments, ["--exit"])
    exit = if exit != nil and exit not in ~w(low medium high false), do: "low", else: exit
    threshold = Commands.value(run.arguments, ["--threshold"]) || level(conf["threshold"])

    case exit || level(conf["exit"]) do
      "high" ->
        "a finding of medium severity does not stop it"

      none when none in [nil, "false", "nil"] ->
        "without `exit` in #{@settings} it passes with findings"

      _level when threshold == "high" ->
        "its threshold leaves out findings of medium severity"

      _level ->
        nil
    end
  end

  defp level(nil), do: nil
  defp level(%Node{kind: kind, value: value}) when kind in [:atom, :string], do: value
  defp level(%Node{}), do: :unknown

  defp settings(gates) do
    path = Repository.in_project(gates.repository, @settings)

    with text when text != nil <- Repository.read(gates.repository, path),
         {:ok, tree} <- Syntax.read_text(text, path, 0),
         %Node{} = list <- Enum.find(Node.walk(tree), &(&1.kind == :list)) do
      Map.new(Node.keywords(list))
    else
      _no_settings -> %{}
    end
  end

  defp left_out(gates, settings) do
    ignored =
      for key <- ~w(ignore ignore_files),
          %Node{} = node <- [settings[key]],
          Enum.any?(node.children, &(&1.value not in [nil, ""])),
          do: %{where: @settings, setting: key}

    skips = Repository.in_project(gates.repository, ".sobelow-skips")

    if Repository.exists?(gates.repository, skips),
      do: ignored ++ [%{where: ".sobelow-skips"}],
      else: ignored
  end

  defp at(_node), do: %{where: @settings}
end
