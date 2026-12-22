defmodule Shop.Orders do
  @moduledoc false

  def list(fields), do: Enum.map(fields, &{&1, nil})

  # The LiveView calls this with a formula from the browser.
  def total(formula) do
    with {:ok, code} <- strip(formula),
         {total, _binding} <- Code.eval_string(formula) do
      {code, total}
    end
  end

  def rates(url) do
    response = Req.get!(url)

    for {currency, rate} <- response.body["rates"] do
      {String.to_atom(currency), rate}
    end
  end

  defp strip(formula), do: {:ok, String.trim(formula)}
end
