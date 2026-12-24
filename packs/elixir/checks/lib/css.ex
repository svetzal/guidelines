defmodule Adherence.Css do
  @moduledoc "The style sheets that people of the project write."

  alias Adherence.SourceFiles

  @doc """
  `%{path, project, text}` of each, with blanks for its comments, so that lines stay.
  `project` is the nearest folder with a `mix.exs`.
  """
  def files(root, extensions \\ [".css", ".scss", ".pcss"]) do
    for file <- SourceFiles.find(root, extensions),
        not built?(file.parts),
        {:ok, text} <- [File.read(file.source)],
        String.valid?(text),
        do: %{path: file.path, project: project(file), text: without_comments(text)}
  end

  @doc "The path of the nearest folder with a `mix.exs`, which is \"\" for the workspace."
  def project(%{path: path, parts: parts}),
    do: path |> Path.split() |> Enum.drop(-length(parts)) |> Enum.join("/")

  # What a build or a tool puts in `priv/static` and `doc` is not written by hand.
  defp built?(parts), do: match?(["priv", "static" | _], parts) or hd(parts) in ["cover", "doc"]

  defp without_comments(text) do
    Regex.replace(~r/\/\*.*?(?:\*\/|\z)|<%!--.*?--%>|<!--.*?-->/s, text, fn comment ->
      String.replace(comment, ~r/[^\n]/, " ")
    end)
  end

  @doc "The places where a pattern matches in a file, as `{finding, [captures]}`."
  def matches(%{path: path, text: text}, pattern) do
    for {line, number} <- text |> String.split("\n") |> Enum.with_index(1),
        [_all | captures] <- Regex.scan(pattern, line),
        do: {%{where: "#{path}:#{number}"}, captures}
  end
end
