defmodule Adherence.Releases do
  @moduledoc "Has an application left Distillery for the releases of Mix?"

  @behaviour Adherence.Runner

  alias Adherence.{Comments, MixFile, SourceModule, Verdict}

  @impl true
  def check(workspace, _config) do
    if Enum.any?(workspace.modules, &SourceModule.uses?(&1, ["Application"])),
      do: judge(workspace.root),
      else:
        Verdict.not_applicable(%{}, ["no module uses Application, so nothing here is deployed"])
  end

  defp judge(root) do
    found =
      for {path, file} <- MixFile.all(root),
          dep <- MixFile.deps(file),
          dep.name == "distillery" do
        comments = root |> Path.join(path) |> Comments.read() |> Comments.around(dep.line)
        {comments != [], %{where: "#{path}:#{dep.line}"}}
      end

    bare = for {false, place} <- found, do: place
    explained = for {true, place} <- found, do: place
    signals = %{distillery: bare, distillery_with_a_comment: explained}

    if bare == [],
      do:
        Verdict.no_fault(
          signals,
          "no dependency on Distillery is left without a word on why",
          "A check cannot tell how the application is deployed, or whether a clean build of the release boots.",
          [
            {explained, "dependency(s) on Distillery have a comment",
             "Look whether it says that the application is a legacy one."}
          ]
        ),
      else:
        Verdict.refuted(
          signals,
          ["mix.exs depends on Distillery, and `mix release` of Mix itself does that work"],
          bare
        )
  end
end
