defmodule Adherence.Effect do
  @moduledoc """
  What becomes of the failure of a command: `:stops` when the gate fails too,
  `{:maybe, why}` when a check cannot tell, and `{:ignored, why}` when the gate goes on.
  """

  @doc "What becomes of a failure that has to pass both."
  def both({:ignored, _why} = outer, _inner), do: outer
  def both(outer, :stops), do: outer
  def both(_outer, {:ignored, _why} = inner), do: inner
  def both(:stops, inner), do: inner
  def both(outer, _inner), do: outer

  @doc "Does the gate go on?"
  def ignored?(effect), do: match?({:ignored, _why}, effect)
end
