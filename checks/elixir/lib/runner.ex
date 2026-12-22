defmodule Adherence.Runner do
  @moduledoc """
  One run of a validator, as `checks/README.md` specifies it: read the arguments, run
  one check, print one verdict.

  A verdict goes to stdout as one JSON document. When there is none, the reason is the
  first line of stderr, stdout stays empty and the exit status is 1.
  """

  alias Adherence.{Json, Verdict, Workspace}

  @doc """
  Judges a workspace. `config` is the JSON object of the project's settings for the
  intent.
  """
  @callback check(Workspace.t(), config :: map()) :: Verdict.t()

  @doc "Runs `check` with the arguments of the command line, and prints what it says."
  def main(intent, check) do
    # A report of a crash would come before the reason on stderr.
    :logger.set_primary_config(:level, :none)

    case verdict(intent, check, System.argv()) do
      {:ok, verdict} ->
        IO.binwrite([Json.encode(verdict), ?\n])

      {:error, reason} ->
        IO.puts(:stderr, reason)
        exit({:shutdown, 1})
    end
  end

  # The boundary of the process: whatever goes wrong, there is a reason and no verdict.
  defp verdict(intent, check, argv) do
    with {:ok, options} <- options(argv),
         {:ok, root} <- workspace_folder(options),
         {:ok, config} <- config(options[:config]),
         {:ok, workspace} <- Workspace.read(root) do
      verdict = check.check(workspace, config)
      {:ok, Verdict.note_unread_files(verdict, Workspace.parse_errors(workspace))}
    end
  rescue
    error -> {:error, "#{intent}: #{inspect(error.__struct__)}: #{Exception.message(error)}"}
  catch
    kind, reason -> {:error, "#{intent}: #{kind}: #{inspect(reason)}"}
  end

  defp options(argv) do
    case OptionParser.parse(argv, strict: [workspace: :string, config: :string]) do
      {options, [], []} ->
        {:ok, options}

      {_options, [word | _], []} ->
        {:error, "This check does not know what #{word} is. #{usage()}"}

      {_options, _words, [{name, _} | _]} ->
        {:error, "This check cannot use #{name}. #{usage()}"}
    end
  end

  defp usage, do: "Run it with --workspace <project-folder> and --config <json-file>."

  defp workspace_folder(options) do
    case options[:workspace] do
      nil -> {:error, "This check needs a --workspace. #{usage()}"}
      root -> if File.dir?(root), do: {:ok, root}, else: {:error, "There is no folder #{root}."}
    end
  end

  defp config(nil), do: {:ok, %{}}

  defp config(path) do
    with {:ok, text} <- File.read(path),
         {:ok, config} when is_map(config) <- Json.decode(text) do
      {:ok, config}
    else
      {:ok, _other} ->
        {:error, "--config #{path} must hold a JSON object."}

      {:error, reason} when is_binary(reason) ->
        {:error, "--config #{path} is not JSON: #{reason}"}

      {:error, reason} ->
        {:error, "--config #{path} cannot be read: #{:file.format_error(reason)}."}
    end
  end
end
