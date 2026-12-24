defmodule Shop.Prices do
  # A task that raises takes this process with it: a question.
  def fetch(skus) do
    skus
    |> Task.async_stream(&Shop.Source.price/1, max_concurrency: 8, timeout: 5_000)
    |> Enum.map(fn {:ok, price} -> price end)
  end

  # A failure comes back as a value, and the caller goes on.
  def try_each(skus) do
    Shop.Tasks
    |> Task.Supervisor.async_stream_nolink(skus, &Shop.Source.price/1, max_concurrency: 8)
    |> Enum.map(fn
      {:ok, price} -> price
      {:exit, _reason} -> nil
    end)
  end

  # Two tasks, whatever the shop sells.
  def both(sku) do
    [:shop, :market]
    |> Enum.map(&Task.async(fn -> Shop.Source.price({&1, sku}) end))
    |> Task.await_many(5_000)
  end

  # The caller decides how many: a question.
  def together(funs) do
    funs |> Enum.map(&Task.async/1) |> Task.await_many(5_000)
  end

  # The number of cores decides how many run at once: a question.
  def warm(skus), do: skus |> Task.async_stream(&Shop.Source.price/1) |> Stream.run()
end
