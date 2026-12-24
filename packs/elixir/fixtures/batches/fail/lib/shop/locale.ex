defmodule Shop.Locale do
  def put(locale), do: Process.put(:locale, locale)

  def get, do: Process.get(:locale, "en")
end
