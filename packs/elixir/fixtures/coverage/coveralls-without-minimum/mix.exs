defmodule Shop.MixProject do
  use Mix.Project

  def project do
    [
      app: :shop,
      version: "0.1.0",
      test_coverage: [tool: ExCoveralls],
      deps: deps()
    ]
  end

  defp deps do
    []
  end
end
