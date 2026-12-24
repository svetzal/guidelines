defmodule Shop.MixProject do
  use Mix.Project

  def project do
    [
      app: :shop,
      version: "0.1.0",
      dialyzer: [plt_local_path: System.get_env("PLT_FOLDER")],
      deps: deps()
    ]
  end

  defp deps do
    []
  end
end
