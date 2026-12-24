defmodule Adherence.CredoGate do
  @moduledoc """
  Does a gate stop for every finding of Credo in its strict mode, and does every comment
  that switches a rule off say why?
  """

  @behaviour Adherence.Runner

  alias Adherence.{Commands, Comments, Gates, GateVerdict, Node, Repository, SourceFiles, Syntax}

  @narrows ~w(--only --checks -c --ignore --ignore-checks -i --min-priority --files-included)
  @with_value @narrows ++
                ~w(--format --config-file --config-name -C --working-dir --enable-disabled-checks)

  @impl true
  def check(workspace, _config) do
    gates = Gates.read(workspace)
    strict_settings? = strict_settings?(gates)
    credo? = &(&1.task == "credo" and lists_findings?(&1))
    clean? = &(credo?.(&1) and why_not(&1, strict_settings?) == nil)
    {counted, lost} = GateVerdict.runs(gates, clean?)
    {near, _} = GateVerdict.runs(gates, &(credo?.(&1) and not clean?.(&1)))
    {silent, explained} = workspace.root |> directives() |> Enum.split_with(&(not &1.reason?))

    lacks =
      if counted == [] do
        [GateVerdict.lack("no gate stops for every finding of `mix credo --strict`", lost)] ++
          for(
            run <- Enum.take(near, 2),
            do: %{
              text: "#{GateVerdict.describe(run)}: #{why_not(run, strict_settings?)}",
              runs: [run]
            }
          )
      else
        []
      end

    faults =
      if silent == [],
        do: [],
        else: [{"#{length(silent)} comment(s) switch Credo off and give no reason", silent}]

    GateVerdict.judge(gates, %{
      runs: counted,
      lacks: lacks,
      faults: faults,
      signals: %{
        comments_that_switch_credo_off: length(silent) + length(explained),
        without_a_reason: Enum.map(silent, & &1.where)
      },
      limit:
        "A check cannot tell whether the last run of the gate passed, which rules and files `.credo.exs` leaves out, or whether a reason is a good one.",
      questions: [GateVerdict.other_projects(workspace, gates, clean?)]
    })
  end

  # `mix credo`, `mix credo suggest` and `mix credo lib`, and not `mix credo gen.config`.
  defp lists_findings?(run) do
    case Gates.without_options(run.arguments, @with_value) do
      [command | _] ->
        command not in ~w(categories diff explain gen.check gen.config info list version)

      [] ->
        not Enum.any?(run.arguments, &(&1 in ["--version", "-v", "--help", "-h"]))
    end
  end

  defp why_not(run, strict_settings?) do
    strict? = Enum.any?(run.arguments, &(&1 in ["--strict", "--all-priorities", "-A"]))

    cond do
      "--mute-exit-status" in run.arguments -> "`--mute-exit-status` hides its failure"
      Commands.value(run.arguments, @narrows) -> "it leaves rules out"
      strict? or strict_settings? -> nil
      true -> "without `--strict` it passes over findings of low priority"
    end
  end

  defp strict_settings?(gates) do
    Enum.any?([".credo.exs", "config/.credo.exs"], fn name ->
      path = Repository.in_project(gates.repository, name)

      with text when text != nil <- Repository.read(gates.repository, path),
           {:ok, tree} <- Syntax.read_text(text, path, 0) do
        Enum.any?(Node.walk(tree), fn node ->
          match?(%Node{kind: :tuple, children: [_, %Node{kind: :atom, value: "true"}]}, node) and
            Node.atom?(hd(node.children), ["strict"])
        end)
      else
        _no_settings -> false
      end
    end)
  end

  defp directives(root) do
    for file <- SourceFiles.find(root),
        comments = Comments.read(file.source),
        {line, text} <- Enum.sort(comments),
        directive?(text),
        do: %{where: "#{file.path}:#{line}", reason?: reason?(Comments.near(comments, line))}
  end

  defp directive?(text), do: text =~ ~r/\Acredo:disable-for-/

  # At least two words that are no part of the directive.
  defp reason?(texts) do
    words =
      for text <- texts,
          text = String.replace(text, ~r/\Acredo:[\w:-]+/, ""),
          word <-
            String.split(
              String.replace(text, ~r/~r\/.*?\/[a-z]*|\bCredo(?:\.\w+)+/, ""),
              ~r/[\s,]+/
            ),
          word =~ ~r/[[:alpha:]]{2}/u,
          do: word

    length(words) >= 2
  end
end
