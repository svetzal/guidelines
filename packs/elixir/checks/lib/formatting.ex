defmodule Adherence.Formatting do
  @moduledoc "Does a gate stop for code that the formatter would write in another way?"

  @behaviour Adherence.Runner

  alias Adherence.{Gates, GateVerdict}

  @impl true
  def check(workspace, _config) do
    gates = Gates.read(workspace)
    # `mix format` that changes a file, and then a look at what changed, is a check too.
    looks_for_changes? =
      Enum.any?(gates.runs, fn run ->
        run.task == nil and match?(["git", "diff" | _], run.arguments) and
          Enum.any?(["--exit-code", "--quiet"], &(&1 in run.arguments))
      end)

    checks? =
      &(&1.task == "format" and ("--check-formatted" in &1.arguments or looks_for_changes?))

    {counted, lost} = GateVerdict.runs(gates, checks?)
    {writing, _} = GateVerdict.runs(gates, &(&1.task == "format" and not checks?.(&1)))

    partial =
      Enum.filter(counted, &(Gates.without_options(&1.arguments, ["--dot-formatter"]) != []))

    lacks =
      if counted == [] do
        [GateVerdict.lack("no gate runs `mix format --check-formatted`", lost)] ++
          for run <- Enum.take(writing, 1) do
            text = "#{GateVerdict.describe(run)}: that rewrites the files and passes"
            %{text: text, runs: [run]}
          end
      else
        []
      end

    GateVerdict.judge(gates, %{
      runs: counted,
      lacks: lacks,
      limit:
        "A check cannot tell whether the last run of the gate passed, or which files `.formatter.exs` leaves out.",
      questions: [
        {GateVerdict.places(gates, partial), "command(s) format only the paths that they name",
         "Decide whether that is all the code."},
        GateVerdict.other_projects(workspace, gates, checks?)
      ]
    })
  end
end
