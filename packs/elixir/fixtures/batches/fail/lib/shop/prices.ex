defmodule Shop.Prices do
  # As many tasks as there are products.
  def refresh do
    Shop.Source.skus()
    |> Enum.map(fn sku -> Task.async(fn -> Shop.Source.price(sku) end) end)
    |> Task.await_many(5_000)
  end

  def wait(skus) do
    skus
    |> Task.async_stream(&Shop.Source.price/1, max_concurrency: 4, timeout: :infinity)
    |> Enum.to_list()
  end

  # The caller ends with the task, before it can read `:exit`.
  def safe(skus) do
    skus
    |> Task.async_stream(&Shop.Source.price/1, max_concurrency: 4)
    |> Enum.map(fn
      {:ok, price} -> price
      {:exit, _reason} -> nil
    end)
  end
end
