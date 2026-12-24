defmodule Adherence.Layers do
  @moduledoc "Which modules of a Phoenix project belong to its web layer."

  alias Adherence.{Names, Node, SourceModule}

  @web_parts ~w(
    Phoenix.Channel Phoenix.Component Phoenix.Controller Phoenix.Endpoint
    Phoenix.LiveComponent Phoenix.LiveView Phoenix.Router Phoenix.Socket Phoenix.View
    Plug.Builder Plug.Router
  )

  @doc """
  Does it answer requests or draw pages?

  One of these says so: what the module uses, itself or through the project's own
  `use ShopWeb, :live_view`, that it is a plug, or that it lives under `ShopWeb`.
  """
  def web?(module) do
    SourceModule.uses?(module, @web_parts) or plug?(module) or in_web_namespace?(module.name)
  end

  defp plug?(module) do
    Enum.any?(module.code, fn {node, _around} ->
      match?(%Node{kind: :define, value: "behaviour", children: [%Node{value: "Plug"}]}, node)
    end)
  end

  defp in_web_namespace?(name) do
    namespace = Names.root(name) || name
    namespace != "Web" and String.ends_with?(namespace, "Web")
  end

  @doc "Is it a name under `ShopWeb`?"
  def web_name?(name), do: in_web_namespace?(name)
end
