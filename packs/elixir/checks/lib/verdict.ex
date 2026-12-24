defmodule Adherence.Verdict do
  @moduledoc """
  The answers that a check can give, as `checks/README.md` describes them.

  A finding is a map with a `where`, such as `lib/shop.ex:12`, and what else the signals
  should say of it.
  """

  @type t :: map()

  @doc "The verdict for faults."
  def refuted(signals, evidence, findings) do
    %{
      applicable: true,
      followed: false,
      signals: signals,
      evidence: evidence,
      locations: Enum.map(findings, &location/1)
    }
  end

  @doc "The verdict when what the check reads is all that the intent asks, and is there."
  def held(signals, evidence),
    do: %{applicable: true, followed: true, signals: signals, evidence: evidence, locations: []}

  @doc "The verdict when nothing in the workspace raises the question of the intent."
  def not_applicable(signals, evidence) do
    %{applicable: false, followed: false, signals: signals, evidence: evidence, locations: []}
  end

  @doc """
  The verdict of a check that found no fault, which does not show that there is none.

  `looked_at` says what was found and `limit` what a check cannot judge. Each question is
  `{findings, what, ask}`: places that are no faults, what they do, and what a reader has
  to decide about them. One without places is left out.
  """
  def no_fault(signals, looked_at, limit, questions \\ []) do
    asked = Enum.reject(questions, &match?({[], _what, _ask}, &1))

    asked_in_words =
      for {found, what, ask} <- asked,
          do: "#{length(found)} #{what}, at #{places(found)}. #{ask}"

    verdict = %{
      applicable: true,
      followed: nil,
      signals: signals,
      evidence: [looked_at] ++ asked_in_words ++ [limit],
      locations: []
    }

    to_judge = for {found, what, ask} <- asked, do: question(found, "#{what}. #{ask}")
    if to_judge == [], do: verdict, else: Map.put(verdict, :to_judge, to_judge)
  end

  @doc "Says in the verdict which files Elixir could not parse."
  def note_unread_files(verdict, []), do: verdict

  def note_unread_files(verdict, unread) do
    what = "file(s) cannot be parsed, and this says nothing about them"
    note = "#{length(unread)} #{what}: #{places(unread)}"

    verdict =
      verdict
      |> put_in([:signals, :files_that_cannot_be_parsed], unread)
      |> Map.update!(:evidence, &(&1 ++ [note]))

    if verdict.applicable and verdict.followed == nil do
      asked = question(unread, what)
      Map.update(verdict, :to_judge, [asked], &(&1 ++ [asked]))
    else
      verdict
    end
  end

  @doc "`lib/a.ex:3, lib/b.ex:9 and 4 more`"
  def places(findings) do
    {shown, more} = Enum.split(findings, 5)
    shown = Enum.map_join(shown, ", ", & &1.where)
    if more == [], do: shown, else: "#{shown} and #{length(more)} more"
  end

  defp question(findings, what) do
    %{text: "#{length(findings)} #{what}", locations: Enum.map(findings, &location/1)}
  end

  # The place behind `path:line`, or behind the path of a file without a line.
  defp location(%{where: where}) do
    case Regex.run(~r/\A(.*):([^:]*)\z/s, where, capture: :all_but_first) do
      [path, line] -> located(path, Integer.parse(line))
      nil -> %{path: where}
    end
  end

  defp located(path, {line, ""}) when line > 0, do: %{path: path, line: line}
  defp located(path, _no_line), do: %{path: path}
end
