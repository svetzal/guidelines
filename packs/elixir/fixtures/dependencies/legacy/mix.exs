defmodule Shop.MixProject do
  use Mix.Project

  def project do
    [
      app: :shop,
      version: "0.1.0",
      deps: deps()
    ]
  end

  defp deps do
    [
      # This application is a legacy one, and stays on Distillery until it is replaced.
      {:distillery, "~> 2.1"}
    ]
  end
end
