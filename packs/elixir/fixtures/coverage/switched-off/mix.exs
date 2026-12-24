defmodule Shop.MixProject do
  use Mix.Project

  def project do
    [
      app: :shop,
      version: "0.1.0",
      test_coverage: [summary: false],
      deps: deps()
    ]
  end

  defp deps do
    []
  end
end
