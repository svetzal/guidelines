defmodule ShopWeb.OrderLive do
  use ShopWeb, :live_view

  def mount(%{"tab" => tab}, _session, socket) do
    {:ok, assign(socket, :tab, :"tab_#{tab}")}
  end

  def handle_event("sort", %{"by" => column}, socket) do
    {:noreply, assign(socket, :sort, String.to_atom(column))}
  end

  def handle_event("filter", params, socket) do
    filters = Map.new(params, fn {name, value} -> {String.to_atom(name), value} end)
    {:noreply, assign(socket, :filters, filters)}
  end

  def handle_event("discount", %{"formula" => formula}, socket) do
    {:noreply, assign(socket, :total, Orders.total(formula))}
  end
end
