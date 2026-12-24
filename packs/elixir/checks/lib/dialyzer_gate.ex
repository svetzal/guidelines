defmodule Adherence.DialyzerGate do
  @moduledoc "Does a gate stop for a finding of Dialyzer?"

  @behaviour Adherence.Runner

  alias Adherence.{Gates, GateVerdict}

  @impl true
  def check(workspace, _config) do
    gates = Gates.read(workspace)
    analyzes? = &(&1.task == "dialyzer" and "--plt" not in &1.arguments)
    stops? = &(analyzes?.(&1) and "--ignore-exit-status" not in &1.arguments)
    {counted, lost} = GateVerdict.runs(gates, stops?)
    {near, _} = GateVerdict.runs(gates, &(analyzes?.(&1) and not stops?.(&1)))

    lacks =
      if counted == [] do
        [GateVerdict.lack("no gate runs `mix dialyzer`", lost)] ++
          for(
            run <- Enum.take(near, 1),
            do: %{
              text: "#{GateVerdict.describe(run)}: `--ignore-exit-status` hides its failure",
              runs: [run]
            }
          )
      else
        []
      end

    GateVerdict.judge(gates, %{
      runs: counted,
      lacks: lacks,
      limit:
        "A check cannot tell whether the last run of the gate passed, or whether each warning that the settings leave out has a reason.",
      questions: [GateVerdict.other_projects(workspace, gates, stops?)]
    })
  end
end
