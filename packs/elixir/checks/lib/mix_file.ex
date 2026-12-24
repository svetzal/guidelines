defmodule Adherence.MixFile do
  @moduledoc """
  What a `mix.exs` says, as far as it is written out. Nothing in it is run, so a value that
  the file works out is not known here.
  """

  alias __MODULE__
  alias Adherence.{Node, Syntax}

  # `project` has the entries of `project/0`, `envs` the environment of a task when nothing
  # else sets it, and `functions` the code of each function.
  # `text` is there for the numbers of lines, which the syntax tree has only for some.
  @enforce_keys [:path, :text, :project, :envs, :functions]
  defstruct @enforce_keys

  defmodule Dep do
    @moduledoc """
    A dependency. `requirement` is nil when there is none or the file works it out, and
    `options` are the entries after it.
    """
    @enforce_keys [:name, :line, :requirement, :options]
    defstruct @enforce_keys
  end

  @doc """
  The `mix.exs` of a project and those of the apps in its umbrella, as `{path, file}`.
  """
  def all(root) do
    case at(root, "mix.exs") do
      nil ->
        []

      {_path, file} = own ->
        apps =
          with %Node{kind: :string, value: folder} <- value(file, "apps_path"),
               {:ok, names} <- File.ls(Path.join(root, folder)) do
            for name <- Enum.sort(names), app = at(root, "#{folder}/#{name}/mix.exs"), do: app
          else
            _no_umbrella -> []
          end

        [own | apps]
    end
  end

  defp at(root, path) do
    with {:ok, text} <- File.read(Path.join(root, path)),
         %MixFile{} = file <- read(text, path) do
      {path, file}
    else
      _unreadable -> nil
    end
  end

  @doc "Reads the text of a `mix.exs`, or gives nil when it cannot be parsed."
  def read(text, path) do
    case Syntax.read_text(text, path, 0) do
      {:ok, tree} -> new(tree, text, path)
      _unreadable -> nil
    end
  end

  defp new(tree, text, path) do
    functions =
      for %Node{kind: :call, value: kind, children: [head | rest]} <- Node.walk(tree),
          kind in ["def", "defp"],
          body = rest |> List.last() |> Node.keywords() |> List.keyfind("do", 0),
          reduce: %{},
          do: (all -> Map.put_new(all, name(head), elem(body, 1)))

    file = %MixFile{path: path, text: text, project: [], envs: %{}, functions: functions}
    project = entries(file, functions["project"])
    file = %{file | project: project}
    old = value(file, project, "preferred_cli_env")
    new = value(file, entries(file, functions["cli"]), "preferred_envs")

    %{
      file
      | envs:
          for(
            {task, env} <- entries(file, old) ++ entries(file, new),
            into: %{},
            do: {task, env.value}
          )
    }
  end

  defp name(%Node{kind: :call, value: "when", children: [head | _]}), do: name(head)
  defp name(%Node{value: value}), do: value

  @doc "The value of an entry of `project/0`, or nil."
  def value(%MixFile{} = file, key), do: value(file, file.project, key)

  @doc "The value of one of these entries, or nil."
  def value(%MixFile{} = file, entries, key) do
    case List.keyfind(entries, key, 0) do
      {^key, node} -> resolve(file, node)
      nil -> nil
    end
  end

  @doc "`[{name, value}]` of a keyword list, also when a function of the file gives it."
  def entries(%MixFile{} = file, node), do: file |> resolve(node) |> Node.keywords()

  # What a call of a function of the file gives, or an attribute: the last expression.
  defp resolve(file, node, left \\ 5)
  defp resolve(_file, nil, _left), do: nil
  defp resolve(_file, node, 0), do: node

  defp resolve(file, %Node{kind: :block, children: [_ | _] = children}, left),
    do: resolve(file, List.last(children), left)

  defp resolve(file, %Node{kind: kind, value: name, children: []} = node, left)
       when kind in [:call, :var] do
    case file.functions do
      %{^name => body} -> resolve(file, body, left - 1)
      _no_function -> node
    end
  end

  defp resolve(_file, node, _left), do: node

  @doc "`mix.exs:12` for the line that sets this key, or the path alone."
  def where(%MixFile{path: path, text: text}, key),
    do: at_line(path, line_of(text, ~r/^\s*(?:\[\s*|[^#\n]*[\s\[,])?#{key}:\s/m))

  defp at_line(path, nil), do: path
  defp at_line(path, line), do: "#{path}:#{line}"

  defp line_of(text, pattern) do
    case Regex.run(pattern, text, return: :index) do
      [{at, length} | _] ->
        text
        |> binary_part(0, at + length)
        |> String.trim_trailing()
        |> :binary.matches("\n")
        |> length()
        |> Kernel.+(1)

      nil ->
        nil
    end
  end

  @doc "The first line that matches a pattern, in the same way."
  def where_matches(%MixFile{path: path, text: text}, pattern),
    do: at_line(path, line_of(text, pattern))

  @doc "The steps of an alias, or nil: texts, and `:unknown` for a function."
  def alias_steps(%MixFile{} = file, name) do
    case value(file, entries(file, value(file, "aliases")), name) do
      nil -> nil
      %Node{kind: :list, children: steps} -> Enum.map(steps, &step/1)
      step -> [step(step)]
    end
  end

  defp step(%Node{kind: :string, value: text}), do: text
  defp step(%Node{}), do: :unknown

  @doc "The dependencies that the file writes out."
  def deps(%MixFile{} = file) do
    for dep <- in_deps(value(file, "deps"), file) do
      # A pair has no line of its own in the syntax tree.
      %{dep | line: line_of(file.text, ~r/\{\s*:#{dep.name}\b/) || dep.line}
    end
  end

  defp in_deps(nil, _file), do: []

  defp in_deps(%Node{kind: :call, value: name, children: []} = node, file) do
    case resolve(file, node) do
      ^node -> []
      %Node{value: ^name, children: []} -> []
      found -> in_deps(found, file)
    end
  end

  # The options of a dependency are pairs too.
  defp in_deps(node, file) do
    case dep(node) do
      nil -> Enum.flat_map(node.children, &in_deps(&1, file))
      dep -> [dep]
    end
  end

  defp dep(%Node{kind: :tuple, line: line, children: [%Node{kind: :atom, value: name} | rest]}) do
    case rest do
      [%Node{kind: :string, value: text}] ->
        dep(name, line, text, [])

      [%Node{kind: :string, value: text}, options] ->
        dep(name, line, text, Node.keywords(options))

      [%Node{kind: :list} = options] ->
        dep(name, line, nil, Node.keywords(options))

      [_worked_out, %Node{kind: :list} = options] ->
        dep(name, line, nil, Node.keywords(options))

      _no_dep ->
        nil
    end
    |> plausible()
  end

  defp dep(%Node{}), do: nil

  defp dep(name, line, requirement, options),
    do: %Dep{name: name, line: line, requirement: requirement, options: options}

  # `only: [:dev, :test]` is a pair of an atom and a list too.
  defp plausible(%Dep{requirement: nil, options: []}), do: nil
  defp plausible(%Dep{name: name}) when name in ~w(only env runtime app), do: nil
  defp plausible(dep), do: dep

  @doc "The value of an option of a dependency, or nil."
  def option(%Dep{options: options}, key) do
    case List.keyfind(options, key, 0) do
      {^key, node} -> node
      nil -> nil
    end
  end

  @doc "Does the running system have the dependency?"
  def production?(%Dep{} = dep) do
    only = option(dep, "only")
    only == nil or Enum.any?(Node.walk(only), &Node.atom?(&1, ["prod"]))
  end
end
