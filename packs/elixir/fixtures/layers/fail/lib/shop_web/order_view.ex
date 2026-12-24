defmodule ShopWeb.OrderView do
  use Phoenix.View, root: "lib/shop_web/templates", namespace: ShopWeb
  import Phoenix.HTML.Form

  def field(order), do: form_for(order, "/orders", fn f -> text_input(f, :note) end)
end
