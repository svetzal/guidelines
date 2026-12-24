defmodule Adherence.OldestElixir do
  @moduledoc "Does CI build and test with the oldest Elixir that `mix.exs` accepts?"

  @behaviour Adherence.Runner

  alias Adherence.{Effect, Gates, GateVerdict, MixFile, Node, Toolchains}

  @impl true
  def check(workspace, _config) do
    gates = Gates.read(workspace)
    declared = gates.mix_file && MixFile.value(gates.mix_file, "elixir")
    oldest = oldest(declared)
    obstacles = Enum.filter(gates.obstacles, &can_have?(&1, oldest, gates))
    judge(%{gates | obstacles: obstacles}, declared, oldest)
  end

  # Can what a check cannot follow run with the oldest Elixir? Not in a job that has only
  # others, or on the computer of a person.
  defp can_have?(%{job: nil, source: %{path: path}}, _oldest, _gates),
    do: path =~ ~r/\.ya?ml\z|Jenkinsfile/ and not (path =~ ~r/lefthook|pre-commit/)

  defp can_have?(%{job: id}, oldest, gates) do
    job = Enum.find(gates.jobs, &(&1.id == id))

    case job && Toolchains.of_job(job, gates) do
      %{elixir: [_ | _] = versions} -> oldest != nil and Enum.any?(versions, &same?(&1, oldest))
      _not_known -> true
    end
  end

  defp judge(gates, declared, nil) do
    if declared == nil,
      do:
        verdict(gates, [], [%{text: "mix.exs declares no version of Elixir", runs: []}], [], []),
      else:
        verdict(gates, [], [], ["mix.exs works out the versions of Elixir that it accepts"], [])
  end

  defp judge(gates, declared, oldest) do
    {runs, _lost} = GateVerdict.runs(gates, &(&1.task in ["compile", "test", "coveralls"]))
    versions = for run <- runs, run.job != nil, do: {run, versions(run, gates)}

    fits =
      for {run, versions} <- versions,
          is_list(versions),
          Enum.any?(versions, &same?(&1, oldest)),
          do: run

    unknown = for {run, versions} <- versions, not is_list(versions), do: run

    used =
      for {_run, versions} <- versions,
          is_list(versions),
          version <- versions,
          uniq: true,
          do: Toolchains.bare(version)

    declares = "#{MixFile.where(gates.mix_file, "elixir")} accepts Elixir #{declared.value}"

    cond do
      fits != [] ->
        verdict(gates, fits, [], ["#{declares}, and that job has Elixir #{oldest}"], [])

      unknown != [] ->
        verdict(
          gates,
          unknown,
          [],
          ["#{declares}, and a check cannot tell which Elixir that job has"],
          unknown
        )

      used == [] ->
        lack =
          "#{declares}, and no workflow runs `mix compile` or `mix test` with Elixir #{oldest}"

        verdict(gates, [], [%{text: lack, runs: []}], [], [])

      true ->
        lack = "#{declares}, and the workflows run only #{Enum.join(used, ", ")}"
        verdict(gates, [], [%{text: lack, runs: []}], [], [])
    end
  end

  defp verdict(gates, runs, lacks, notes, unknown) do
    GateVerdict.judge(gates, %{
      runs: runs,
      lacks: lacks,
      notes: notes,
      limit:
        "A check cannot tell whether that run passes, or whether somebody approved the oldest version.",
      questions: [
        {GateVerdict.places_or_file(gates, unknown),
         "command(s) run with an Elixir that the files do not name",
         "Look whether it is the oldest one that mix.exs accepts."}
      ]
    })
  end

  defp versions(run, gates) do
    job = Enum.find(gates.jobs, &(&1.id == run.job))

    case not Effect.ignored?(job.effect) && Toolchains.of_job(job, gates) do
      %{elixir: versions} when is_list(versions) -> versions
      _not_known -> :unknown
    end
  end

  # `1.15` for `~> 1.15` and for `>= 1.15.0 and < 2.0.0`, or nil when it is worked out.
  defp oldest(%Node{kind: :string, value: text}) do
    Regex.scan(~r/(?:~>|>=|==)?\s*(\d+)\.(\d+)/, text, capture: :all_but_first)
    |> Enum.reject(&(&1 == []))
    |> Enum.map(fn [major, minor] -> {String.to_integer(major), String.to_integer(minor)} end)
    |> Enum.min(fn -> nil end)
    |> case do
      nil -> nil
      {major, minor} -> "#{major}.#{minor}"
    end
  end

  defp oldest(_worked_out), do: nil

  defp same?(version, oldest) do
    bare = Toolchains.bare(version)
    bare == oldest or String.starts_with?(bare, oldest <> ".")
  end
end
