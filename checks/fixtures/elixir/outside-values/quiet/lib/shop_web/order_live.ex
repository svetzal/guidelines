defmodule ShopWeb.OrderLive do
  @moduledoc "Every value from the browser stays text, or is held against a list first."

  use ShopWeb, :live_view

  @columns ~w(name price)
  @directions %{"up" => :asc, "down" => :desc}

  def mount(_params, _session, socket), do: {:ok, socket}

  def handle_event("sort", %{"by" => column}, socket) when column in @columns do
    {:noreply, assign(socket, :sort, String.to_atom(column))}
  end

  def handle_event("group", %{"by" => column}, socket) do
    if column in @columns, do: {:noreply, group(socket, column)}, else: {:noreply, socket}
  end

  def handle_event("turn", %{"to" => direction}, socket) do
    {:noreply, assign(socket, :direction, Map.fetch!(@directions, direction))}
  end

  def handle_event("show", %{"tab" => tab}, socket) do
    {:noreply, assign(socket, :tab, String.to_existing_atom(tab))}
  end

  def handle_event("pick", params, socket) do
    slot = if params["slot"] == "first", do: "one", else: "two"
    {:noreply, assign(socket, :slot, :"slot_#{slot}")}
  end

  defp group(socket, column), do: assign(socket, :group, String.to_atom(column))
end
