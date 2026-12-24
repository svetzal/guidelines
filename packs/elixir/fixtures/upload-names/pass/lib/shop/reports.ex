defmodule Shop.Reports do
  # The client is somebody who buys here, and not a browser.
  def write(order, text), do: File.write!(Path.join("reports", order.client_name), text)
end
