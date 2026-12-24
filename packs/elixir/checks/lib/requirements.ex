defmodule Adherence.Requirements do
  @moduledoc """
  Can a dependency of the running system change without a change in the repository?

  A requirement with an upper end says which releases were meant, and `mix.lock` holds
  the one that is used.
  """

  @behaviour Adherence.Runner

  alias Adherence.{GitIgnore, MixFile, Node, Repository, SourceModule, Verdict}

  @impl true
  def check(workspace, _config) do
    files = MixFile.all(workspace.root)

    deps =
      for {path, file} <- files,
          dep <- MixFile.deps(file),
          MixFile.production?(dep) and not ours?(dep),
          do: {dep, %{where: "#{path}:#{dep.line}", dependency: dep.name}}

    if deps == [],
      do:
        Verdict.not_applicable(%{dependencies: 0}, [
          "mix.exs names no dependency of the running system from outside"
        ]),
      else: judge(workspace, files, deps)
  end

  # In the same repository, so it changes with it.
  defp ours?(dep),
    do: MixFile.option(dep, "path") != nil or MixFile.option(dep, "in_umbrella") != nil

  defp judge(workspace, files, deps) do
    found = Enum.group_by(deps, fn {dep, _place} -> kind(dep) end, &elem(&1, 1))
    open = Map.get(found, :open, [])
    lock = lock(workspace, hd(files))

    signals = %{
      dependencies: length(deps),
      without_an_upper_end: open,
      without_a_fixed_commit: Map.get(found, :moving, []),
      worked_out: Map.get(found, :unknown, []),
      lock_file: if(lock == :kept, do: "kept", else: "not kept")
    }

    open_faults =
      for %{where: where, dependency: name} <- open,
          do: "#{where}: the requirement of #{name} accepts every later release"

    lock_faults = if application?(workspace, files), do: lock_fault(lock), else: []

    if open_faults ++ lock_faults == [] do
      Verdict.no_fault(
        signals,
        "each of the #{length(deps)} requirement(s) that mix.exs writes out has an upper end",
        "A check cannot tell whether a requirement was chosen on purpose, or whether each change of the lock file was reviewed.",
        [
          {signals.without_a_fixed_commit,
           "dependency(s) come from git without a tag or a commit",
           "Decide whether the lock file alone says enough about them."},
          {signals.worked_out, "requirement(s) are missing or worked out by the file",
           "Look which releases they accept."},
          {if(lock == :kept, do: [], else: [%{where: "mix.exs"}]),
           "project(s) keep no mix.lock in git",
           "Decide whether it is a package for others, which needs none."}
        ]
      )
    else
      places = open ++ if(lock_faults == [], do: [], else: [%{where: "mix.exs"}])
      Verdict.refuted(signals, open_faults ++ lock_faults, places)
    end
  end

  defp kind(dep) do
    git? = Enum.any?(~w(git github), &(MixFile.option(dep, &1) != nil))

    cond do
      git? and Enum.any?(~w(ref tag), &(MixFile.option(dep, &1) != nil)) -> :bounded
      git? -> :moving
      dep.requirement == nil -> :unknown
      bounded?(dep.requirement) -> :bounded
      true -> :open
    end
  end

  # `>= 1.2.0` has no upper end. `~> 1.2`, `1.2.0` and `>= 1.2.0 and < 2.0.0` have one.
  defp bounded?(requirement) do
    requirement
    |> String.split(~r/\s+or\s+|\|\|/)
    |> Enum.all?(fn one ->
      one
      |> String.split(~r/\s+and\s+|&&/)
      |> Enum.any?(&(String.trim(&1) =~ ~r/\A(?:~>|<|==|\d)/))
    end)
  end

  defp lock(workspace, {_path, file}) do
    repository = Repository.find(workspace.root)

    name =
      case MixFile.value(file, "lockfile") do
        %Node{kind: :string, value: path} -> path
        _default -> "mix.lock"
      end

    path = Repository.in_project(repository, name)

    cond do
      path == nil -> :kept
      not Repository.exists?(repository, path) -> :missing
      GitIgnore.ignored?(repository, path) -> :ignored
      true -> :kept
    end
  end

  defp lock_fault(:kept), do: []

  defp lock_fault(:missing),
    do: ["there is no mix.lock, so a clean build takes the newest releases"]

  defp lock_fault(:ignored),
    do: ["git leaves mix.lock out, so a clean build takes the newest releases"]

  # It runs by itself, and is not a package that others put in theirs.
  defp application?(workspace, files) do
    package? = Enum.any?(files, fn {_path, file} -> MixFile.value(file, "package") != nil end)
    not package? and Enum.any?(workspace.modules, &SourceModule.uses?(&1, ["Application"]))
  end
end
