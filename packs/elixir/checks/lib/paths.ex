defmodule Adherence.Paths do
  @moduledoc "Paths in a repository. They are relative to its folder, which is `\"\"`."

  @doc """
  A path from a folder. `..` and `.` are worked out. Nil when it is absolute, leaves the
  repository, or has a part that a shell or a workflow works out.
  """
  def join(nil, _path), do: nil
  def join(_folder, nil), do: nil

  def join(folder, path) do
    if path =~ ~r/\A[\/~]|[$`*]/, do: nil, else: parts(Path.split(folder) ++ Path.split(path), [])
  end

  defp parts([], done), do: done |> Enum.reverse() |> Enum.join("/")
  defp parts(["." | rest], done), do: parts(rest, done)
  defp parts([".." | _rest], []), do: nil
  defp parts([".." | rest], [_last | done]), do: parts(rest, done)
  defp parts([part | rest], done), do: parts(rest, [part | done])

  @doc "Is the path this folder, or in it?"
  def inside?(_path, ""), do: true
  def inside?(path, folder), do: path == folder or String.starts_with?(path, folder <> "/")

  @doc "The folder that a path is in."
  def folder(path) do
    case Path.dirname(path) do
      "." -> ""
      folder -> folder
    end
  end
end
