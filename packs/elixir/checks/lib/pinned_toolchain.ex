defmodule Adherence.PinnedToolchain do
  @moduledoc "Does each job of a workflow that runs Mix name one release of Elixir and of OTP?"

  @behaviour Adherence.Runner

  alias Adherence.{Effect, Gates, GateVerdict, Toolchains, Verdict}

  @impl true
  def check(workspace, _config) do
    gates = Gates.read(workspace)

    in_jobs =
      for run <- gates.runs, run.task != nil, GateVerdict.of_project?(gates, run), do: run.job

    # A workflow that only a person starts is no part of the CI.
    jobs = Enum.filter(gates.jobs, &(&1.id in in_jobs and not Effect.ignored?(&1.started)))

    if jobs == [],
      do: without_jobs(gates),
      else: judge(gates, Enum.map(jobs, &{&1, Toolchains.of_job(&1, gates)}))
  end

  defp without_jobs(gates) do
    signals = %{jobs_that_run_mix: []}

    case Enum.filter(gates.obstacles, &(&1.source.path =~ ~r/\.ya?ml\z|Jenkinsfile/)) do
      [] ->
        Verdict.not_applicable(signals, ["no workflow of GitHub runs Mix for this project"])

      unread ->
        Verdict.no_fault(
          signals,
          "no job that this check can follow runs Mix",
          "A check cannot tell which Elixir and OTP the rest of the CI has.",
          [
            {unread |> places(gates) |> Enum.uniq(), "part(s) of the CI cannot be followed",
             "Look which versions they name."}
          ]
        )
    end
  end

  defp places(found, gates), do: GateVerdict.places(gates, found)

  defp judge(gates, jobs) do
    project = Toolchains.of_project(gates)
    found = Enum.flat_map(jobs, fn {job, toolchain} -> look(job, toolchain, project) end)
    faults = for {:fault, job, line, text} <- found, do: {job, line, text}
    doubts = for {:doubt, job, line, text} <- found, do: {job, line, text}

    signals = %{
      jobs_that_run_mix:
        for {job, toolchain} <- jobs do
          %{
            job: "#{job.path}:#{job.line}",
            elixir: said(toolchain && toolchain.elixir),
            otp: said(toolchain && toolchain.otp)
          }
        end
    }

    cond do
      faults != [] ->
        Verdict.refuted(signals, texts(faults), where(faults, gates))

      doubts != [] ->
        Verdict.no_fault(
          signals,
          "no job names a version that can change by itself",
          "A check cannot tell what the image of a runner holds.",
          [
            {where(doubts, gates),
             "job(s) leave a doubt: #{doubts |> texts() |> Enum.join("; ")}",
             "Look which release each one gets."}
          ]
        )

      project.file == nil ->
        Verdict.no_fault(
          signals,
          "each of the #{length(jobs)} job(s) that run Mix names one release of Elixir and of OTP",
          "No file such as .tool-versions says what the project itself uses, so a check cannot tell whether they agree."
        )

      true ->
        Verdict.held(signals, [
          "each of the #{length(jobs)} job(s) that run Mix names one release of Elixir and of OTP, and #{project.file} names the same"
        ])
    end
  end

  defp said(nil), do: "not named"
  defp said(:none), do: "not named"
  defp said(:unknown), do: "worked out"
  defp said(versions), do: Enum.join(versions, ", ")

  defp texts(found),
    do:
      found |> Enum.map(fn {job, line, text} -> "#{job.path}:#{line}: #{text}" end) |> Enum.uniq()

  defp where(found, gates) do
    found
    |> Enum.map(fn {job, line, _text} -> %{source: %{path: job.path, line: line}} end)
    |> places(gates)
    |> Enum.uniq()
    |> case do
      [] -> [%{where: "mix.exs"}]
      places -> places
    end
  end

  defp look(job, nil, _project),
    do: [{:doubt, job, job.line, "the job #{job.name} uses the Elixir that its runner has"}]

  defp look(job, toolchain, project) do
    elixir? = &Toolchains.exact_elixir?/1
    otp? = &Toolchains.exact_otp?(&1, toolchain.strict?)

    pins =
      pin(job, toolchain, "Elixir", toolchain.elixir, elixir?) ++
        pin(job, toolchain, "OTP", toolchain.otp, otp?)

    if pins == [],
      do:
        differs(job, toolchain, "Elixir", toolchain.elixir, project.elixir, elixir?) ++
          differs(
            job,
            toolchain,
            "OTP",
            toolchain.otp,
            project.otp,
            &Toolchains.exact_otp?(&1, true)
          ) ++
          patch(job, toolchain),
      else: pins
  end

  defp pin(job, toolchain, name, versions, exact?) do
    case versions do
      :none ->
        [{:fault, job, toolchain.line, "it names no version of #{name}"}]

      :unknown ->
        [{:doubt, job, toolchain.line, "it works out the version of #{name}"}]

      _texts ->
        for version <- versions,
            not exact?.(version),
            do: {:fault, job, toolchain.line, "#{name} #{version} is not one release"}
    end
  end

  # With a matrix, the version of the project has to be one of them.
  defp differs(job, toolchain, name, versions, [own], exact?) do
    if exact?.(own) and Toolchains.bare(own) not in Enum.map(versions, &Toolchains.bare/1),
      do: [
        {:fault, job, toolchain.line,
         "it has #{name} #{Enum.join(versions, ", ")}, and the project names #{own}"}
      ],
      else: []
  end

  defp differs(_job, _toolchain, _name, _versions, _unknown, _exact?), do: []

  # `erlef/setup-beam` can take 27.3.4.2 for 27.3.4.
  defp patch(job, toolchain) do
    for version <- toolchain.otp,
        not toolchain.strict? and length(String.split(version, ".")) == 3,
        do:
          {:doubt, job, toolchain.line,
           "without `version-type: strict`, OTP #{version} can become a later #{version}.x"}
  end
end
