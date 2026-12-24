defmodule Adherence.RepositoryDoubles do
  @moduledoc "Do the tests use the real repository, and no stand-in for it?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, Repositories, SourceFiles, SourceModule, Syntax, Verdict}
  alias Adherence.{Workspace}

  # The first argument is the module that they stand in for, or a list of them.
  @doubles ~w(
    Mimic.copy Mimic.expect Mimic.stub Mimic.stub_with Hammox.stub_with
    :meck.new :meck.expect Patch.patch patch with_mock with_mocks setup_with_mocks test_with_mock
    Mock.with_mock Mock.with_mocks Rewire.rewire rewire
  )

  @impl true
  def check(workspace, _config) do
    repositories = Repositories.names(workspace)

    cond do
      repositories == [] ->
        Verdict.not_applicable(%{repositories: 0}, ["the project has no Ecto repository"])

      Workspace.test_modules(workspace) == [] ->
        Verdict.not_applicable(%{tests: 0}, ["the project has no test code"])

      true ->
        judge(workspace, repositories)
    end
  end

  defp judge(workspace, repositories) do
    in_modules =
      for module <- Workspace.test_modules(workspace),
          {%Node{kind: :call} = node, _around} <- module.code,
          stands_in?(SourceModule.full_name(module, node), node, repositories),
          do: %{where: SourceModule.where(module, node), call: node.value}

    in_scripts =
      for {file, node} <- outside_modules(workspace),
          stands_in?(node.value, node, repositories),
          do: %{where: "#{file.path}:#{node.line}", call: node.value}

    doubles = in_scripts ++ in_modules

    Judgement.of(
      %{repositories: length(repositories), stand_ins_for_the_repository: doubles},
      [{doubles, "call(s) in tests put a stand-in in the place of the repository"}],
      "no test code visibly puts a stand-in in the place of a repository",
      "A check cannot tell how fast the tests are, or whether they keep every other effect out."
    )
  end

  # `test_helper.exs` has no module, and most projects define their mocks there.
  defp outside_modules(workspace) do
    for %{parts: ["test" | _]} = file <- SourceFiles.find(workspace.root, [".exs"]),
        {:ok, tree} <- [Syntax.read(file.source, 0)],
        node <- outside(tree),
        do: {file, node}
  end

  defp outside(%Node{kind: :defmodule}), do: []
  defp outside(%Node{kind: :call} = node), do: [node | Enum.flat_map(node.children, &outside/1)]
  defp outside(%Node{children: children}), do: Enum.flat_map(children, &outside/1)

  # `defmock(RepoMock, for: Shop.Repo)`
  defp stands_in?(name, node, repositories) when name in ~w(defmock Mox.defmock Hammox.defmock) do
    case Node.option(node, "for") do
      nil -> false
      for -> Node.any?(for, &repository?(&1, repositories ++ ["Ecto.Repo"]))
    end
  end

  defp stands_in?(name, %Node{children: [first | _]}, repositories) when name in @doubles do
    case first do
      %Node{kind: :list, children: items} -> Enum.any?(items, &first_is?(&1, repositories))
      %Node{} -> repository?(first, repositories)
    end
  end

  defp stands_in?(_name, _node, _repositories), do: false

  defp first_is?(%Node{kind: :tuple, children: [first | _]}, names), do: repository?(first, names)
  defp first_is?(node, names), do: repository?(node, names)

  defp repository?(%Node{kind: kind, value: name}, names), do: kind == :module and name in names
end
