defmodule Shop.Fields do
  @moduledoc "Runs when the project is built, on names that the project writes."

  defmacro reader(name) do
    function = String.to_atom("read_" <> name)

    quote do
      def unquote(function)(order), do: Map.get(order, unquote(name))
    end
  end
end
