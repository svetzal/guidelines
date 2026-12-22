defmodule Adherence.SourceFiles do
  @moduledoc "Which files of a folder are the project's own Elixir code."

  # Code that is not the project's own, or that a tool wrote.
  @skipped ~w(_build deps fixtures node_modules target testdata third_party vendor)

  @doc """
  Every Elixir file of the project's own, sorted by path.

  Each has its `path` in the workspace, the `source` to read it from, and `parts`: its
  path split up, from the nearest folder with a `mix.exs`.
  """
  def find(root), do: root |> folder(Path.basename(root), [], []) |> Enum.sort_by(& &1.path)

  # `path` and `parts` have the last name first.
  defp folder(folder, name, path, parts) do
    entries = entries(folder, name)
    parts = if {"mix.exs", :file} in entries, do: [], else: parts

    Enum.flat_map(entries, fn
      {name, :folder} ->
        inner = Path.join(folder, name)
        if repository?(inner), do: [], else: folder(inner, name, [name | path], [name | parts])

      {name, :file} ->
        if source?(name), do: [file(folder, name, path, parts)], else: []
    end)
  end

  defp file(folder, name, path, parts) do
    %{
      path: [name | path] |> Enum.reverse() |> Enum.join("/"),
      source: Path.join(folder, name),
      parts: Enum.reverse([name | parts])
    }
  end

  # A folder that cannot be read counts as an empty one.
  defp entries(folder, holder) do
    case File.ls(folder) do
      {:ok, names} ->
        for name <- names,
            not String.starts_with?(name, "."),
            type = type(folder, name),
            type == :file or not skipped?(holder, name),
            do: {name, type}

      {:error, _reason} ->
        []
    end
  end

  # nil for a link to a folder, which is not followed.
  defp type(folder, name) do
    path = Path.join(folder, name)

    case File.lstat(path) do
      {:ok, %File.Stat{type: :directory}} -> :folder
      {:ok, %File.Stat{type: :symlink}} -> if File.dir?(path), do: nil, else: :file
      _other -> :file
    end
  end

  # Phoenix generates the functions that set up test data in `test/support/fixtures`.
  # They are code of the project, not files that a test reads.
  defp skipped?("support", "fixtures"), do: false
  defp skipped?(_holder, name), do: name in @skipped

  defp repository?(folder), do: File.exists?(Path.join(folder, ".git"))

  defp source?(name), do: String.ends_with?(name, [".ex", ".exs"])
end
