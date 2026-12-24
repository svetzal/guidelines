defmodule Shop.MixProject do
  use Mix.Project

  def project do
    [
      app: :shop,
      version: "0.1.0",
      elixir: "~> 1.18",
      aliases: aliases(),
      dialyzer: [plt_local_path: "priv/plts", plt_core_path: "priv/plts"],
      test_coverage: [summary: [threshold: 85]],
      deps: deps()
    ]
  end

  def cli, do: [preferred_envs: [ci: :test, "check.style": :test]]

  defp aliases do
    [
      ci: ["compile --warnings-as-errors", "check.style", "test --cover"],
      "check.style": ["format --check-formatted", "credo --strict"]
    ]
  end

  defp deps do
    [
      {:phoenix, "~> 1.8"},
      {:sobelow, "~> 0.14", only: [:dev, :test], runtime: false}
    ]
  end
end
