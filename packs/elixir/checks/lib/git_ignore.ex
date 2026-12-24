defmodule Adherence.GitIgnore do
  @moduledoc "Does git leave a file alone, by the `.gitignore` files of a repository?"

  alias Adherence.{Paths, Repository}

  @doc "Do the `.gitignore` files leave out this path from the root of the repository?"
  def ignored?(repository, path) do
    folders = path |> Paths.folder() |> Path.split() |> Enum.scan(&Path.join(&2, &1))

    ["" | folders]
    |> Enum.uniq()
    |> Enum.flat_map(&rules(repository, &1))
    |> Enum.reduce(false, fn {folder, pattern, ignores?}, before ->
      inside = if folder == "", do: path, else: Path.relative_to(path, folder)
      if inside =~ pattern, do: ignores?, else: before
    end)
  end

  defp rules(repository, folder) do
    text = Repository.read(repository, Path.join(folder, ".gitignore")) || ""

    for line <- String.split(text, ~r/\r?\n/),
        rule = String.trim_trailing(line),
        rule != "" and not String.starts_with?(rule, "#") do
      ignores? = not String.starts_with?(rule, "!")
      {folder, pattern(String.trim_leading(rule, "!")), ignores?}
    end
  end

  # What matches a folder matches all that is in it.
  defp pattern(rule) do
    bare = String.trim_trailing(rule, "/")
    start = if String.contains?(bare, "/"), do: "\\A", else: "(?:\\A|/)"
    # A rule for a folder does not match a file with that name.
    ending = if String.ends_with?(rule, "/"), do: "/", else: "(?:/|\\z)"
    Regex.compile!(start <> glob(String.trim_leading(bare, "/")) <> ending)
  end

  defp glob(text) do
    ~r/\*\*\/|\*\*|\*|\?|\[[^\]]*\]|[^*?\[]+|\[/
    |> Regex.scan(text)
    |> Enum.map_join(fn
      ["**/"] -> "(?:.*/)?"
      ["**"] -> ".*"
      ["*"] -> "[^/]*"
      ["?"] -> "[^/]"
      ["[" <> _ = set] when set != "[" -> set
      [plain] -> Regex.escape(plain)
    end)
  end
end
