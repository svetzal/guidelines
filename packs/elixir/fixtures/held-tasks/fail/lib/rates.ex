defmodule Shop.Rates do
  @moduledoc false

  @no_limit :infinity

  def refresh(source) do
    Task.start(fn -> source.() end)
    :ok
  end

  def log(line), do: spawn(fn -> IO.puts(line) end)

  def warm(sources) do
    Enum.each(sources, fn source -> Task.async(source) end)
  end

  def notify(source) do
    task = Task.async(source)
    :ok
  end

  def ask(source), do: source |> Task.async() |> Task.await(:infinity)

  def each(currencies, source) do
    currencies
    |> Task.async_stream(source, timeout: @no_limit)
    |> Enum.to_list()
  end
end
