defmodule Adherence.Start do
  @moduledoc """
  Starts a validator: every entry point under `checks/elixir/` and `checks/phoenix/`
  loads this file first.

  It asks for an Elixir that can run the rest, and then loads the modules that every
  check needs with the ones that the entry point names. They are compiled in memory,
  and nothing is written to disk. An old Elixir has to be able to compile this file,
  so it uses nothing new.
  """

  @oldest "1.14"

  @shared ~w(json names node place runner source_files source_module syntax verdict workspace)

  def run(intent, check, files) do
    case too_old(System.version()) do
      nil -> load(@shared ++ files)
      sentence -> stop(sentence)
    end

    # The compiler cannot know the module yet: it was loaded a moment ago.
    apply(:"Elixir.Adherence.Runner", :main, [intent, check])
  end

  defp too_old(version) do
    unless Version.match?(version, ">= #{@oldest}.0-dev") do
      "This check needs Elixir #{@oldest} or newer to read the code, and the elixir " <>
        "command on the PATH is #{version}."
    end
  end

  defp load(names) do
    files = Enum.map(names, fn name -> Path.join(__DIR__, name <> ".ex") end)

    case quietly(fn -> Kernel.ParallelCompiler.compile(files, return_diagnostics: true) end) do
      {:ok, _modules, _warnings} ->
        :ok

      {:error, errors, _warnings} ->
        said = Enum.map(errors, fn error -> "\n\n#{error.file}: #{error.message}" end)
        stop("The modules in #{__DIR__} do not compile.#{said}")
    end
  end

  # A later Elixir can warn of something here that is fine now. Its warning must not come
  # before the reason on stderr.
  defp quietly(fun) do
    if function_exported?(Code, :with_diagnostics, 2) do
      {result, _diagnostics} = apply(Code, :with_diagnostics, [[log: false], fun])
      result
    else
      fun.()
    end
  end

  defp stop(sentence) do
    IO.puts(:stderr, sentence)
    exit({:shutdown, 1})
  end
end
