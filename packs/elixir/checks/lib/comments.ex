defmodule Adherence.Comments do
  @moduledoc "The comments in Elixir code, which the syntax tree does not have."

  @doc "`%{line => text}` for the comments of a file, or none when it cannot be parsed."
  def read(path) do
    # The syntax tree is not used, so every name in it can be the same one.
    options = [emit_warnings: false, static_atoms_encoder: fn _name, _meta -> {:ok, :name} end]

    with {:ok, source} <- File.read(path),
         {:ok, _tree, comments} <- Code.string_to_quoted_with_comments(source, options) do
      Map.new(comments, &{&1.line, String.trim(String.trim_leading(&1.text, "#"))})
    else
      _unreadable -> %{}
    end
  rescue
    _error -> %{}
  end

  @doc """
  The words that say why, for the code or the directive at a line: in a comment on it, and
  in the lines of comments that touch it.
  """
  def around(comments, line) do
    own = Map.get(comments, line)
    above = touching(comments, line, -1)
    below = if own, do: touching(comments, line, 1), else: []
    Enum.reject(above ++ [own] ++ below, &(&1 == nil))
  end

  @doc "The comments around a line, and those in the ten lines above it."
  def near(comments, line) do
    above = for at <- (line - 10)..(line - 1)//1, text = comments[at], do: text
    Enum.uniq(above ++ around(comments, line))
  end

  defp touching(comments, line, step) do
    case Map.get(comments, line + step) do
      nil -> []
      text -> [text | touching(comments, line + step, step)]
    end
  end
end
