defmodule Adherence.SourceModule do
  @moduledoc """
  One `defmodule` without the modules inside it: its code, its functions, its attributes,
  and what it has in scope.
  """

  alias __MODULE__
  alias Adherence.{Node, Place}

  defmodule Function do
    @moduledoc """
    One clause of a function or macro. `kind` is `def`, `defp`, `defmacro` or `defmacrop`,
    and `id` is the number of its node.
    """

    @enforce_keys [:id, :place, :kind, :name, :params, :body]
    defstruct @enforce_keys
  end

  # `imports` has the modules of `used` too: what either brings in is in scope.
  @enforce_keys [:name, :file, :code, :functions, :attributes]
  defstruct @enforce_keys ++ [imports: MapSet.new(), used: MapSet.new(), injected_aliases: %{}]

  @type t :: %__MODULE__{}

  @definitions ~w(def defp defmacro defmacrop)

  @doc "The calls that define a function or a macro."
  def definitions, do: @definitions

  @doc "The module at the place of a `defmodule`."
  def new({%Node{kind: :defmodule} = node, _around} = place, file) do
    code = Place.walk_module(place)

    %SourceModule{
      name: node.value,
      file: file,
      code: code,
      functions: code |> functions() |> Enum.group_by(& &1.name),
      attributes: attributes(code)
    }
  end

  defp functions(code) do
    for {%Node{kind: :call, value: value, children: [head | rest]}, _} = place <- code,
        value in @definitions,
        not Place.inside?(place, ["quote"]),
        do: function(place, head, List.first(rest))
  end

  defp function({node, _around} = place, head, body) do
    {name, params} = name_and_params(head)

    %Function{
      id: node.id,
      place: place,
      kind: node.value,
      name: name,
      params: params,
      body: body
    }
  end

  defp name_and_params(%Node{kind: :call, value: "when", children: [head, _guard]}),
    do: name_and_params(head)

  defp name_and_params(%Node{kind: :call} = head), do: {head.value, head.children}
  defp name_and_params(%Node{kind: :var} = head), do: {head.value, []}
  defp name_and_params(%Node{}), do: {"", []}

  # The first value that the module gives to each.
  defp attributes(code) do
    for {%Node{kind: :define, value: name, children: [value]}, _} = place <- code,
        not Place.inside?(place, @definitions),
        reduce: %{},
        do: (attributes -> Map.put_new(attributes, name, value))
  end

  @doc "All clauses of its functions and macros, in the order of the source."
  def functions_in_order(%SourceModule{functions: functions}) do
    functions |> Map.values() |> Enum.concat() |> Enum.sort_by(& &1.id)
  end

  @doc "The clauses of the function with this name."
  def function(%SourceModule{functions: functions}, name), do: Map.get(functions, name, [])

  @doc "Does the module define a function with this name?"
  def defines?(%SourceModule{functions: functions}, name), do: is_map_key(functions, name)

  @doc "Does it `use` one of these modules, itself or through the project's own `use`?"
  def uses?(%SourceModule{used: used}, names), do: Enum.any?(names, &(&1 in used))

  @doc "Is it a mix task, which a person runs and the system does not?"
  def tool?(%SourceModule{} = module),
    do: uses?(module, ["Mix.Task"]) or String.starts_with?(module.name, "Mix.Tasks.")

  @doc """
  The name of what a call or capture calls, through the aliases that a `use` brought in.
  The syntax tree has followed the ones in the file.
  """
  def full_name(%SourceModule{injected_aliases: aliases}, %Node{value: value})
      when map_size(aliases) == 0,
      do: value

  def full_name(%SourceModule{injected_aliases: aliases}, %Node{value: value}) do
    with [first, rest] <- String.split(value, ".", parts: 2),
         %{^first => full} <- aliases do
      "#{full}.#{rest}"
    else
      _no_alias -> value
    end
  end

  @doc """
  The one of these full names that a call or capture stands for, or nil. `wanted` is made
  by `Adherence.Names.wanted/1`.
  """
  def find_name(%SourceModule{} = module, %Node{kind: kind} = node, wanted)
      when kind in [:call, :capture] do
    name = full_name(module, node)

    cond do
      is_map_key(wanted.full, name) -> name
      not is_map_key(wanted.holders, name) or defines?(module, name) -> nil
      true -> imported(module, name, Map.fetch!(wanted.holders, name))
    end
  end

  def find_name(%SourceModule{}, %Node{}, _wanted), do: nil

  defp imported(module, name, holders) do
    holder = Enum.find(holders, &(&1 in module.imports))
    holder && "#{holder}.#{name}"
  end

  @doc "`lib/shop.ex:12` for a node of this module."
  def where(%SourceModule{file: file}, %Node{line: line}), do: "#{file.path}:#{line}"
end
