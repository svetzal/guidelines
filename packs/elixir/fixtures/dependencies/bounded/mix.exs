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
      {:phoenix, "~> 1.8"},
      {:postgrex, ">= 0.19.0 and < 1.0.0"},
      {:jason, "1.4.4"},
      {:heroicons,
       github: "tailwindlabs/heroicons", tag: "v2.2.0", sparse: "optimized", app: false},
      {:shop_money, path: "../money"},
      {:tzdata, "~> 1.1"},
      {:lazy_html, ">= 0.1.0", only: :test},
      # Suppliers send dates such as "3rd of May", which `Date` cannot parse.
      {:timex, "~> 3.7"}
    ]
  end
end
