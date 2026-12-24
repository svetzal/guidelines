defmodule Adherence.Coverage do
  @moduledoc """
  Does a gate run the whole suite with coverage, and fail below a threshold?

  Mix has a threshold of 90 when the project sets none. ExCoveralls has none until
  `coveralls.json` sets one.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Commands, Gates, GateVerdict, Json, MixFile, Node, Repository, Verdict}

  @partial ~w(--failed --only --stale)
  @with_value ~w(
    --exclude --exit-status --export-coverage --formatter --include --max-cases --max-failures
    --max-requires --only --partitions --repeat-until-failure --seed --slowest --slowest-modules
    --timeout
  )

  @impl true
  def check(workspace, _config) do
    if Enum.any?(workspace.modules, & &1.file.holds_tests?),
      do: workspace |> Gates.read() |> judge(workspace),
      else: Verdict.not_applicable(%{test_files: 0}, ["the project has no tests"])
  end

  defp judge(gates, workspace) do
    threshold = threshold(gates)
    measures? = &(measures?(&1) and why_partial(&1) == nil)
    {measured, lost} = GateVerdict.runs(gates, measures?)
    {partial, _} = GateVerdict.runs(gates, &(measures?(&1) and not measures?.(&1)))
    {tests, _} = GateVerdict.runs(gates, &(&1.task == "test" and not measures?(&1)))
    counted = if threshold == :none, do: [], else: measured

    lacks =
      cond do
        counted != [] ->
          []

        measured != [] ->
          run = hd(measured)
          [%{text: "#{GateVerdict.describe(run)}, and #{no_threshold(gates)}", runs: [run]}]

        true ->
          [GateVerdict.lack("no gate measures the coverage of the whole suite", lost)] ++
            for(
              run <- Enum.take(partial, 2),
              do: %{text: "#{GateVerdict.describe(run)}: #{why_partial(run)}", runs: [run]}
            ) ++
            for run <- Enum.take(tests, if(partial == [], do: 1, else: 0)),
                do: %{text: "#{GateVerdict.describe(run)}, without `--cover`", runs: [run]}
      end

    GateVerdict.judge(gates, %{
      runs: counted,
      lacks: lacks,
      signals: %{
        threshold: if(is_atom(threshold), do: Atom.to_string(threshold), else: threshold)
      },
      notes: if(is_binary(threshold), do: ["the threshold is #{threshold}"], else: []),
      limit:
        "A check cannot tell whether the last run of the gate passed, whether the threshold and the modules that are left out are sound, or whether the tests assert what matters.",
      questions: [
        {if(threshold == :unknown and counted != [], do: [%{where: "mix.exs"}], else: []),
         "setting(s) for coverage do not show a threshold",
         "Look whether low coverage fails the run."},
        GateVerdict.other_projects(workspace, gates, measures?)
      ]
    })
  end

  defp measures?(%{task: "test", arguments: arguments}), do: "--cover" in arguments
  defp measures?(%{task: "test.coverage"}), do: true
  defp measures?(%{task: "coveralls" <> _}), do: true
  defp measures?(_run), do: false

  defp why_partial(%{task: "test.coverage"}), do: nil

  defp why_partial(%{arguments: arguments}) do
    cond do
      Commands.value(arguments, @partial) ->
        "it runs only a part of the tests"

      Commands.value(arguments, ["--export-coverage", "--partitions"]) ->
        "only `mix test.coverage` compares such a run with the threshold"

      Gates.without_options(arguments, @with_value) != [] ->
        "it runs only the tests that it names"

      true ->
        nil
    end
  end

  # A text, `:none`, or `:unknown` when a check cannot tell.
  defp threshold(%{mix_file: nil}), do: :unknown

  defp threshold(%{mix_file: file} = gates) do
    entries = MixFile.entries(file, MixFile.value(file, "test_coverage"))

    case MixFile.value(file, entries, "tool") do
      nil -> own_threshold(file, MixFile.value(file, entries, "summary"))
      %Node{value: "ExCoveralls"} -> coveralls_threshold(gates)
      _other -> :unknown
    end
  end

  defp own_threshold(_file, nil), do: "90"
  defp own_threshold(_file, %Node{kind: :atom, value: "false"}), do: :none
  defp own_threshold(_file, %Node{kind: :atom, value: "true"}), do: "90"

  defp own_threshold(file, summary) do
    case MixFile.value(file, MixFile.entries(file, summary), "threshold") do
      nil -> "90"
      %Node{kind: :number, value: number} when number in ["0", "0.0"] -> :none
      %Node{kind: :number, value: number} -> number
      %Node{} -> :unknown
    end
  end

  defp coveralls_threshold(gates) do
    text =
      Repository.read(gates.repository, Repository.in_project(gates.repository, "coveralls.json"))

    with true <- text != nil,
         {:ok, settings} <- Json.decode(text),
         %{"coverage_options" => %{"minimum_coverage" => least}}
         when is_number(least) and least > 0 <-
           settings do
      to_string(least)
    else
      _no_threshold -> :none
    end
  end

  defp no_threshold(gates) do
    if coveralls?(gates.mix_file),
      do: "no `minimum_coverage` in `coveralls.json` makes low coverage a failure",
      else: "the settings in mix.exs switch the threshold off"
  end

  defp coveralls?(file) do
    entries = MixFile.entries(file, MixFile.value(file, "test_coverage"))
    match?(%Node{value: "ExCoveralls"}, MixFile.value(file, entries, "tool"))
  end
end
