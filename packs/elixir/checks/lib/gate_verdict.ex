defmodule Adherence.GateVerdict do
  @moduledoc """
  What the checks of gates have in common.

    * A gate that does what is asked gives no fault, because a file does not show that its
      last run passed.
    * When no gate does it and everything could be followed, that is a fault.
    * When no gate does it and something could not be followed, a reader is asked to look
      there.
  """

  alias Adherence.{Effect, MixFile, Repository, Verdict}
  alias Adherence.Gates.Run

  @unread "command(s) or file(s) of the gates cannot be followed"
  @look "Look whether one of them does what is asked."

  @doc """
  The runs of the project that a function picks, as `{counted, lost}`. A gate goes on when
  one that is lost fails.

  With `schedule: true`, a workflow that only the clock starts counts too.
  """
  def runs(gates, wanted?, options \\ []) do
    {lost, counted} =
      gates.runs
      |> Enum.filter(&(of_project?(gates, &1) and wanted?.(&1)))
      |> Enum.map(&%{&1 | effect: Effect.both(started(&1.started, options), &1.effect)})
      |> Enum.split_with(&Effect.ignored?(&1.effect))

    {counted, lost}
  end

  defp started(:schedule, options) do
    if options[:schedule],
      do: :stops,
      else: {:ignored, "its workflow starts only on a schedule or by hand"}
  end

  defp started(started, _options), do: started

  @doc "Is it a run for the project itself, and not for another one in its repository?"
  def of_project?(gates, %Run{folder: folder}), do: folder in [nil, gates.repository.project]

  @doc "What is lacking when no run counts, with those that come near."
  def lack(text, near) do
    shown = near |> Enum.take(3) |> Enum.map(&describe/1)
    %{text: Enum.join([text | shown], "; "), runs: near}
  end

  @doc """
  The verdict on these findings:

    * `runs`: the runs that do what is asked
    * `lacks`: what the gates lack
    * `faults`: what is wrong whatever the gates run, as `{text, findings}`
    * `limit`: what a check cannot tell, for when it finds nothing wrong
    * `notes`, `questions` and `signals`: more to say, as for `Adherence.Verdict`
  """
  def judge(gates, findings) do
    %{runs: runs, lacks: lacks, limit: limit} = findings
    faults = Map.get(findings, :faults, [])
    notes = Map.get(findings, :notes, [])
    questions = Map.get(findings, :questions, [])
    signals = Map.merge(signals(gates, runs), Map.get(findings, :signals, %{}))
    lacking = Enum.map(lacks, & &1.text) ++ if(lacks == [], do: [], else: without_gates(gates))
    unsure? = lacks != [] and gates.obstacles != []

    cond do
      faults != [] or (lacks != [] and not unsure?) ->
        said = Enum.map(faults, &elem(&1, 0)) ++ lacking
        said = if unsure?, do: said ++ [unread(gates)], else: said
        near = if unsure?, do: [], else: Enum.flat_map(lacks, & &1.runs)
        places = Enum.flat_map(faults, &elem(&1, 1)) ++ places(gates, near)
        places = if places == [], do: [%{where: "mix.exs"}], else: places
        Verdict.refuted(signals, said ++ notes, Enum.uniq_by(places, & &1.where))

      unsure? ->
        [first | rest] = lacking
        found = Enum.uniq_by(places(gates, gates.obstacles), & &1.where)

        signals
        |> Verdict.no_fault(first, limit, [{found, @unread, @look} | questions])
        |> say(rest ++ [unread(gates)] ++ notes)

      true ->
        [first | rest] =
          (runs |> Enum.map(&describe/1) |> Enum.uniq() |> shortened()) ++ notes

        signals |> Verdict.no_fault(first, limit, questions) |> say(rest)
    end
  end

  # After the first sentence, and before what a check cannot tell.
  defp say(verdict, sentences) do
    Map.update!(verdict, :evidence, fn [first | rest] -> [first] ++ sentences ++ rest end)
  end

  defp shortened(sentences) do
    {shown, more} = Enum.split(sentences, 4)
    if more == [], do: shown, else: shown ++ ["and #{length(more)} more command(s) do that"]
  end

  defp without_gates(gates) do
    if gates.repository.gate_files == [],
      do: [
        "there is no .hone-gates.json and no workflow of GitHub, here or in the repository around it"
      ],
      else: []
  end

  defp unread(gates) do
    names = gates.obstacles |> Enum.uniq_by(& &1.what) |> Enum.map(&unread_name/1)
    {shown, more} = Enum.split(names, 5)
    shown = Enum.join(shown, ", ")
    shown = if more == [], do: shown, else: "#{shown} and #{length(more)} more"

    "This check cannot follow all that the gates start, so it cannot tell whether that does " <>
      "what is asked: #{shown}"
  end

  defp unread_name(%{source: %{path: path}, what: path}), do: path
  defp unread_name(%{source: source, what: what}), do: "#{what} (#{at(source)})"

  defp signals(gates, runs) do
    %{
      gate_files: gates.repository.gate_files,
      commands_of_gates: length(gates.runs),
      runs: for(run <- runs, do: %{gate: at(run.source), command: command(run)}),
      cannot_be_followed:
        for(one <- gates.obstacles, do: %{gate: at(one.source), command: one.what})
    }
  end

  defp command(%Run{task: nil, arguments: words}), do: Enum.join(words, " ")
  defp command(%Run{task: task, arguments: words}), do: Enum.join(["mix", task | words], " ")

  defp at(%{path: path, line: nil}), do: path
  defp at(%{path: path, line: line}), do: "#{path}:#{line}"

  @doc "`ci.yml:12 runs \"mix test\"`, and what a reader has to know of it."
  def describe(%Run{source: source, shown: shown, effect: effect}) do
    but =
      case effect do
        {_kind, why} -> ", but #{why}"
        :stops -> ""
      end

    "#{at(source)} runs #{shown}#{but}"
  end

  # A gate can be above the folder of the project, and a location cannot.
  @doc "The places of these runs in the project, as findings."
  def places(gates, runs) do
    for %{source: source} <- runs,
        path = Repository.from_project(gates.repository, source.path),
        do: %{where: at(%{source | path: path})}
  end

  @doc "The places of these runs, or that of the `mix.exs` when none is in the project."
  def places_or_file(_gates, []), do: []

  def places_or_file(gates, runs) do
    case places(gates, runs) do
      [] -> [%{where: "mix.exs"}]
      places -> places
    end
  end

  @doc """
  A question about the other Mix projects in the workspace that no gate does this for.
  `runs` are all the runs that do what is asked, in any folder.
  """
  def other_projects(workspace, gates, wanted?) do
    folders = for run <- gates.runs, wanted?.(run), do: run.folder

    {others, _covered} =
      Enum.split_with(own_projects(workspace, gates), &(&1.folder not in folders))

    {Enum.map(others, &Map.take(&1, [:where])),
     "other Mix project(s) here have no gate of their own for this",
     "Decide whether they need one."}
  end

  # An umbrella runs its tasks in each of its apps.
  defp own_projects(workspace, gates) do
    apps =
      case gates.mix_file && MixFile.value(gates.mix_file, "apps_path") do
        %{kind: :string, value: path} -> path <> "/"
        _none -> nil
      end

    for %{file: %{path: path}} <- workspace.modules,
        Path.basename(path) == "mix.exs" and path != "mix.exs",
        apps == nil or not String.starts_with?(path, apps),
        not (path =~ ~r/(?:\A|\/)(?:examples?|test)\//),
        uniq: true,
        do: %{where: path, folder: Repository.in_project(gates.repository, Path.dirname(path))}
  end
end
