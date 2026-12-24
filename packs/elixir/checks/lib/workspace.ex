defmodule Adherence.Workspace do
  @moduledoc """
  Every Elixir file of a project: its modules, what each has in scope, and which of them
  are the running system.
  """

  alias __MODULE__
  alias Adherence.{Names, Node, Place, SourceFiles, SourceModule, Syntax}

  # `modules` are in the order of the files and of the source. Where two have one name,
  # `by_name` has the first. `unread` has the files that do not parse, with the reason.
  # `root` is the folder of the project.
  @enforce_keys [:root, :modules, :by_name, :unread]
  defstruct @enforce_keys

  @type t :: %__MODULE__{}

  # Folders of a mix project whose code the running system does not hold.
  @tool_folders ~w(bench config examples priv rel scripts test)

  @directives ~w(import use)

  # Numbers for the nodes of one file. More than a file can have.
  @ids_per_file 0x100000000

  @doc "Reads the project in a folder. `{:error, sentence}` says why there is nothing to judge."
  def read(root) do
    case SourceFiles.find(root) do
      [] -> {:error, "There is no Elixir source file here."}
      files -> files |> trees() |> new(root)
    end
  end

  # Only trees go from one process to the other, and no `Adherence.Place`s.
  defp trees(files) do
    files
    |> Enum.with_index()
    |> Task.async_stream(&tree/1,
      max_concurrency: System.schedulers_online(),
      # A verdict must not depend on the clock, and the parser always comes to an end.
      timeout: :infinity
    )
    |> Enum.zip_with(files, fn {:ok, result}, file -> {file, reraised(result)} end)
  end

  defp tree({file, index}) do
    Syntax.read(file.source, index * @ids_per_file)
  rescue
    error -> {:raised, error, __STACKTRACE__}
  end

  defp reraised({:raised, error, stacktrace}), do: reraise(error, stacktrace)
  defp reraised(result), do: result

  defp new(read, root) do
    unread = for {file, {:error, error}} <- read, do: {file, error}

    cond do
      Enum.any?(read, &match?({_file, :too_many_names}, &1)) ->
        {:error, "The code here has more different names than this check can hold."}

      length(unread) == length(read) ->
        {:error, "Elixir can parse none of the #{length(unread)} file(s) here."}

      true ->
        modules = for {file, {:ok, tree}} <- read, module <- modules(tree, file), do: module
        templates = by_name(modules)
        modules = Enum.map(modules, &with_scope(&1, templates))
        {:ok, %Workspace{root: root, modules: modules, by_name: by_name(modules), unread: unread}}
    end
  end

  defp modules(tree, file) do
    file = Map.merge(file, purpose(file.parts))

    for {%Node{kind: :defmodule}, _around} = place <- Place.walk({tree, []}),
        do: SourceModule.new(place, file)
  end

  defp purpose([first | _] = parts) do
    test_code? = first == "test"
    name = List.last(parts)

    %{
      test_code?: test_code?,
      holds_tests?: test_code? and String.ends_with?(name, "_test.exs"),
      production?: String.ends_with?(name, ".ex") and first not in @tool_folders
    }
  end

  defp by_name(modules), do: modules |> Enum.reverse() |> Map.new(&{&1.name, &1})

  # ---- What a module has in scope ------------------------------------------

  defp with_scope(module, templates) do
    directives =
      for {node, _around} = place <- module.code,
          Node.call?(node, @directives),
          # What it quotes is for others.
          not Place.inside?(place, ["quote"]),
          do: node

    {module, _seen} = bring_in(directives, {module, MapSet.new()}, templates)
    module
  end

  # Adds what these `import`, `use` and `alias` lines give the module.
  defp bring_in(directives, module_and_seen, templates) do
    Enum.reduce(directives, module_and_seen, fn
      %Node{kind: :alias, value: full, children: [short]}, {module, seen} ->
        aliases = Map.put_new(module.injected_aliases, short.value, full)
        {%{module | injected_aliases: aliases}, seen}

      %Node{kind: :call, children: [%Node{kind: :module, value: name} | rest]} = node, acc ->
        bring_in_module(node.value, name, choice(rest), acc, templates)

      %Node{}, acc ->
        acc
    end)
  end

  defp bring_in_module("import", name, _choice, {module, seen}, _templates),
    do: {%{module | imports: MapSet.put(module.imports, name)}, seen}

  defp bring_in_module("use", name, choice, {module, seen}, templates) do
    imports = MapSet.put(module.imports, name)
    module = %{module | imports: imports, used: MapSet.put(module.used, name)}

    if is_map_key(templates, name) and {name, choice} not in seen do
      templates
      |> Map.fetch!(name)
      |> quoted_by_use(choice)
      |> bring_in({module, MapSet.put(seen, {name, choice})}, templates)
    else
      {module, seen}
    end
  end

  # `:controller` in `use ShopWeb, :controller`.
  defp choice([%Node{value: value} | _]), do: value
  defp choice([]), do: nil

  # The directives that `use Template, choice` puts in a module.
  #
  # They are read from the `quote` blocks of `__using__`, or of `using` in a case
  # template, and from the functions those call: `apply(__MODULE__, which, [])` calls the
  # one that the choice names.
  defp quoted_by_use(template, choice) do
    using = for {node, _around} = place <- template.code, Node.call?(node, ["using"]), do: place
    starts = clauses_of(template, "__using__") ++ using
    chooses? = Enum.any?(starts, fn {node, _} -> Node.any?(node, &Node.call?(&1, ["apply"])) end)
    chosen = if chooses? and choice, do: clauses_of(template, choice), else: []
    quoted_from(starts ++ chosen, template, MapSet.new())
  end

  defp quoted_from([], _template, _seen), do: []

  defp quoted_from([{start, _around} = place | starts], template, seen) do
    if start.id in seen do
      quoted_from(starts, template, seen)
    else
      quoted =
        for {node, _} = inner <- Place.walk(place), Place.inside?(inner, ["quote"]), do: node

      called = Enum.flat_map(quoted, &called_by_unquote(&1, template))
      directives = Enum.filter(quoted, &(&1.kind == :alias or Node.call?(&1, @directives)))
      directives ++ quoted_from(starts ++ called, template, MapSet.put(seen, start.id))
    end
  end

  defp called_by_unquote(%Node{kind: :call, value: "unquote"} = node, template) do
    for %Node{kind: kind, value: name} <- Node.walk(node),
        kind in [:call, :var],
        place <- clauses_of(template, name),
        do: place
  end

  defp called_by_unquote(%Node{}, _template), do: []

  defp clauses_of(template, name),
    do: template |> SourceModule.function(name) |> Enum.map(& &1.place)

  # ---- Parts of the workspace ----------------------------------------------

  @doc "The modules in `test/`."
  def test_modules(%Workspace{modules: modules}), do: Enum.filter(modules, & &1.file.test_code?)

  @doc "The modules of the running system: no tests, scripts or mix tasks."
  def running_modules(%Workspace{modules: modules}), do: Enum.filter(modules, &running?/1)

  @doc "Is the module a part of the running system?"
  def running?(%SourceModule{} = module),
    do: module.file.production? and not SourceModule.tool?(module)

  @doc """
  The clauses of the project's functions that a name in a module can mean, each with its
  module: `[{module, function}]`.
  """
  def functions_called(%Workspace{by_name: by_name}, %SourceModule{} = module, name) do
    owners =
      case Names.split(name) do
        {"", ^name} ->
          if SourceModule.defines?(module, name), do: [module], else: imported(module, by_name)

        {holder, _name} ->
          by_name |> Map.take([holder]) |> Map.values()
      end

    {_holder, name} = Names.split(name)
    for owner <- owners, function <- SourceModule.function(owner, name), do: {owner, function}
  end

  defp imported(module, by_name) do
    for name <- Enum.sort(module.imports), owner = by_name[name], do: owner
  end

  @doc "The files that Elixir could not parse, as findings."
  def parse_errors(%Workspace{unread: unread}) do
    for {file, {message, line}} <- unread do
      %{where: if(line, do: "#{file.path}:#{line}", else: file.path), error: message}
    end
  end
end
