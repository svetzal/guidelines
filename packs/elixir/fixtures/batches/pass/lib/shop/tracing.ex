defmodule Shop.Tracing do
  # Shop.Telemetry reads the span from here, and has no other way to get it.
  def start(span), do: Process.put(:telemetry_span, span)

  def as(callers, fun) do
    Process.put(:"$callers", callers)
    fun.()
  end
end
