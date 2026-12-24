defmodule Adherence.Documents do
  @moduledoc "What the documents of a project write about."

  alias Adherence.SourceFiles

  @doc """
  The places in the Markdown files of a workspace where a line matches a pattern, as
  findings.
  """
  def naming(root, pattern) do
    for file <- SourceFiles.find(root, [".md", ".livemd"]),
        {:ok, text} <- [File.read(file.source)],
        String.valid?(text),
        {line, number} <- text |> String.split("\n") |> Enum.with_index(1),
        line =~ pattern,
        do: %{where: "#{file.path}:#{number}"}
  end
end
