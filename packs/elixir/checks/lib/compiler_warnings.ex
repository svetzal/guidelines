defmodule Adherence.CompilerWarnings do
  @moduledoc "Does a gate stop for a warning of the compiler in the test environment?"

  @behaviour Adherence.Runner

  alias Adherence.{Gates, GateVerdict, MixFile, Node}

  @impl true
  def check(workspace, _config) do
    gates = Gates.read(workspace)
    always = in_settings(gates.mix_file)
    strict? = &strict?(&1, always)
    {all, lost} = GateVerdict.runs(gates, strict?)
    {in_test, elsewhere} = Enum.split_with(all, &(env(&1) == :unknown or env(&1) == "test"))
    counted = if in_test == [], do: elsewhere, else: in_test
    {near, _} = GateVerdict.runs(gates, &(near(&1) != nil))

    lacks =
      if counted == [] do
        text = "no gate runs `mix compile --warnings-as-errors`"

        [GateVerdict.lack(text, lost)] ++
          for(
            run <- Enum.take(near, 2),
            do: %{text: "#{GateVerdict.describe(run)}: #{near(run)}", runs: [run]}
          )
      else
        []
      end

    other_env = if in_test == [], do: counted, else: []

    in_words =
      for run <- Enum.take(other_env, 1), do: "it compiles for #{env(run)}, and not for test"

    GateVerdict.judge(gates, %{
      runs: counted,
      lacks: lacks,
      notes: in_words,
      limit: "A check cannot tell whether the last run of the gate passed.",
      questions: [
        {GateVerdict.places_or_file(gates, other_env),
         "command(s) refuse warnings, and none compiles for the test environment",
         "Code that only the tests have, such as `test/support`, is not compiled then."},
        {always_unknown(gates.mix_file),
         "setting(s) for warnings in `elixirc_options` are worked out",
         "Look whether the test environment refuses them."},
        GateVerdict.other_projects(workspace, gates, strict?)
      ]
    })
  end

  defp strict?(%{task: task, arguments: arguments}, always) do
    compiles? = task in ["compile", "compile.elixir"]

    (compiles? and "--warnings-as-errors" in arguments) or
      (always == true and (compiles? or task == "test") and
         "--no-warnings-as-errors" not in arguments)
  end

  defp near(%{task: "compile", arguments: arguments}) do
    if "--warning-as-errors" in arguments,
      do:
        "Mix passes over an option that it does not know, and the right one is `--warnings-as-errors`"
  end

  defp near(%{task: "test", arguments: arguments}) do
    if "--warnings-as-errors" in arguments,
      do: "for `mix test` that option is only about the test files"
  end

  defp near(_run), do: nil

  defp env(run) do
    env = run.env["MIX_ENV"] || Gates.own_env(run.task)
    if env =~ "$", do: :unknown, else: env
  end

  # What `elixirc_options: [warnings_as_errors: ..]` says: true, false or `:unknown`.
  defp in_settings(nil), do: false

  defp in_settings(file) do
    case setting(file) do
      nil -> false
      %Node{kind: :atom, value: value} -> value == "true"
      %Node{} -> :unknown
    end
  end

  defp setting(file) do
    options = MixFile.value(file, "elixirc_options")
    options && MixFile.value(file, MixFile.entries(file, options), "warnings_as_errors")
  end

  defp always_unknown(file) do
    if in_settings(file) == :unknown,
      do: [%{where: MixFile.where(%{file | path: "mix.exs"}, "warnings_as_errors")}],
      else: []
  end
end
