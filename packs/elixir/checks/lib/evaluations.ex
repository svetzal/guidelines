defmodule Adherence.Evaluations do
  @moduledoc "Is text from outside the project run as code?"

  @behaviour Adherence.Runner

  alias Adherence.{Names, Sinks, SourceModule}

  # `{call, the argument that holds the code}`
  @evaluations %{
    ":compile.forms" => 0,
    ":erl_eval.expr" => 0,
    ":erl_eval.exprs" => 0,
    "Code.compile_file" => 0,
    "Code.compile_quoted" => 0,
    "Code.compile_string" => 0,
    "Code.eval_file" => 0,
    "Code.eval_quoted" => 0,
    "Code.eval_quoted_with_env" => 0,
    "Code.eval_string" => 0,
    "Code.load_file" => 0,
    "Code.require_file" => 0,
    "EEx.eval_file" => 0,
    "EEx.eval_string" => 0,
    "Module.create" => 1,
    "Module.eval_quoted" => 1
  }

  @names Names.wanted(Map.keys(@evaluations))

  @impl true
  def check(workspace, _config) do
    Sinks.check(workspace, &code_argument/2, %{
      name: "evaluations",
      do: "run text or files as code",
      fault: "run text from outside the project as code",
      doubt: "call(s) run something as code whose origin the code does not show",
      ask: "Whether somebody else can write it is for a reader to judge."
    })
  end

  defp code_argument(module, node), do: @evaluations[SourceModule.find_name(module, node, @names)]
end
