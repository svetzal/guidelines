defmodule ShopWeb.CoreComponents do
  use Phoenix.Component

  # The one who uses it gives the id and the events.
  attr :rest, :global
  slot :inner_block

  def simple_form(assigns) do
    ~H"""
    <form phx-submit="save" {@rest}>{render_slot(@inner_block)}</form>
    """
  end

  # The element around the items is in another template: a question.
  def rows(assigns) do
    ~H"""
    <tr :for={{id, row} <- @streams.rows} id={id}><td>{row.name}</td></tr>
    """
  end
end
