defmodule Shop.Rates do
  # No behaviour, so a test cannot put something else here: a question.
  def today, do: Req.get("https://rates.example/today")
end
