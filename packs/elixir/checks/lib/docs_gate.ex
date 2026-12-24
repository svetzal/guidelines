defmodule Adherence.DocsGate do
  @moduledoc "Does a gate build the documentation?"

  @behaviour Adherence.Runner

  alias Adherence.{Gates, GateVerdict}

  @impl true
  def check(workspace, _config) do
    gates = Gates.read(workspace)
    {counted, lost} = GateVerdict.runs(gates, &(&1.task == "docs"))

    GateVerdict.judge(gates, %{
      runs: counted,
      lacks: if(counted == [], do: [GateVerdict.lack("no gate runs `mix docs`", lost)], else: []),
      limit:
        "A check cannot tell whether the guides, `@doc` and `@moduledoc` say what the code does now."
    })
  end
end
