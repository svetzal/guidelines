defmodule Mix.Tasks.Shop.Seed do
  @moduledoc "A person runs this, on a file of their own."

  use Mix.Task

  def run([path]), do: path |> File.read!() |> Code.eval_string()
end
