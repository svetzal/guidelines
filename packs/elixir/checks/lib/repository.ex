defmodule Adherence.Repository do
  @moduledoc """
  The repository around a project, because the gates of a project are often above its
  folder. Paths are relative to the folder of the repository.
  """

  alias __MODULE__
  alias Adherence.Paths

  @hone ".hone-gates.json"
  @workflows ".github/workflows"

  # Files that can start commands too, and that no check reads.
  @other_gate_files ~w(
    .buildkite/pipeline.yml .circleci/config.yml .gitlab-ci.yml .lefthook.yml
    .pre-commit-config.yaml .semaphore/semaphore.yml .travis.yml .woodpecker.yml Jenkinsfile
    azure-pipelines.yml bitbucket-pipelines.yml buildspec.yml lefthook.yml
  )
  @hook_folders ~w(.githooks .husky)

  # A project in one of these is not a part of the code around it, so the gates of that code
  # are not its own.
  @not_its_own ~w(_build deps fixtures node_modules target testdata third_party vendor)

  # `project` is the folder of the project, which is "" when that is the repository.
  # `gate_files` say what gates run, and `other_gate_files` can and are not read.
  @enforce_keys [:root, :project, :gate_files, :other_gate_files]
  defstruct @enforce_keys

  @doc """
  Finds the repository that the folder of a project is in. Without one, the folder of the
  project is all there is.
  """
  def find(workspace) do
    workspace = Path.expand(workspace)
    {root, git?} = root(workspace, nil)
    root = root || workspace
    project = if root == workspace, do: "", else: Path.relative_to(workspace, root)
    folders = folders_down(project)
    own = fn names -> for folder <- folders, name <- names, do: Paths.join(folder, name) end
    there = fn paths -> Enum.filter(paths, &File.regular?(Path.join(root, &1))) end

    %Repository{
      root: root,
      project: project,
      gate_files: there.(own.([@hone])) ++ workflows(root, if(git?, do: [""], else: folders)),
      other_gate_files:
        there.(own.(@other_gate_files)) ++
          Enum.flat_map(own.(@hook_folders), &hooks(root, &1))
    }
  end

  @doc "Is it the file with the gates of hone?"
  def hone?(path), do: Path.basename(path) == @hone

  @doc "The text of a file, or nil when there is none that can be read as text."
  def read(%Repository{root: root}, path) do
    with {:ok, text} <- File.read(Path.join(root, path)),
         true <- String.valid?(text) do
      text
    else
      _no_text -> nil
    end
  end

  @doc "Is there a file or a folder with this path?"
  def exists?(%Repository{root: root}, path), do: File.exists?(Path.join(root, path))

  @doc "The path of a file in the folder of the project."
  def in_project(%Repository{project: project}, path), do: Paths.join(project, path)

  @doc "The path from the folder of the project, or nil for a file that is not in it."
  def from_project(%Repository{project: ""}, path), do: path

  def from_project(%Repository{project: project}, path) do
    if Paths.inside?(path, project), do: Path.relative_to(path, project)
  end

  # The nearest folder with `.git`. Without one it is the nearest with `.github`, or else
  # the furthest one that the project can be a part of.
  defp root(folder, github) do
    parent = Path.dirname(folder)
    github = github || if(File.dir?(Path.join(folder, @workflows)), do: folder)

    cond do
      File.exists?(Path.join(folder, ".git")) -> {folder, true}
      parent == folder -> {github, false}
      Path.basename(parent) in @not_its_own -> {github || folder, false}
      true -> root(parent, github)
    end
  end

  # The folders from the root down to the project, both included.
  defp folders_down(project) do
    parts = Path.split(project)
    ["" | Enum.map(1..length(parts)//1, &(parts |> Enum.take(&1) |> Path.join()))]
  end

  # GitHub reads only the workflows at the root of a repository.
  defp workflows(root, folders) do
    Enum.find_value(folders, [], fn folder ->
      path = Paths.join(folder, @workflows)
      found = for name <- names(root, path), name =~ ~r/\.ya?ml\z/, do: Path.join(path, name)
      if found != [], do: found
    end)
  end

  defp hooks(root, folder),
    do: for(name <- names(root, folder), name =~ ~r/\A[a-z-]+\z/, do: Path.join(folder, name))

  defp names(root, folder) do
    case File.ls(Path.join(root, folder)) do
      {:ok, names} -> Enum.sort(names)
      {:error, _reason} -> []
    end
  end
end
