defmodule Adherence.Judgement do
  @moduledoc """
  The verdict of a check that looks for faults in single places, and never shows that an
  intent is held.
  """

  alias Adherence.Verdict

  @doc """
  Refuted when one of the `faults` has places, and `null` with the `questions` otherwise.

  Each fault is `{findings, what}`. `clean` says what was looked at when there is none, and
  `limit` what the check cannot judge. The questions are those of `Adherence.Verdict`.
  """
  def of(signals, faults, clean, limit, questions \\ []) do
    case Enum.reject(faults, &match?({[], _what}, &1)) do
      [] ->
        Verdict.no_fault(signals, clean, limit, questions)

      found ->
        evidence =
          for {places, what} <- found,
              do: "#{length(places)} #{what}, at #{Verdict.places(places)}"

        places = Enum.flat_map(found, &elem(&1, 0))
        Verdict.refuted(signals, evidence, Enum.uniq_by(places, & &1.where))
    end
  end
end
