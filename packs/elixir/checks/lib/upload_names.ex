defmodule Adherence.UploadNames do
  @moduledoc """
  Does the name that a client gave a file become the name that it is stored under?

  The check follows the name through the variables of one function.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Names, Node, SourceModule, Verdict, Workspace}

  # They make or take the path of a file.
  @stores Names.wanted(
            for(
              name <- ~w(copy cp cp! cp_r cp_r! open open! rename rename! stream! write write!),
              do: "File.#{name}"
            ) ++
              ~w(Path.absname Path.expand Path.join)
          )

  @of_uploads ~w(
    client_size client_type consume_uploaded_entries consume_uploaded_entry uploaded_entries
  )

  # What they give has no part of the name that can do harm.
  @harmless ~w(
    MIME.from_path Path.extname Path.type String.length String.valid? byte_size
    == != =~ === !== > < >= <= and or not ! in
  )

  # What they give is as good or as bad as what they are given.
  @passes_on ~w(
    <> || String.capitalize String.downcase String.slice String.trim String.trim_leading
    String.trim_trailing String.upcase to_string Path.rootname Path.join
  )

  @impl true
  def check(workspace, _config) do
    functions =
      for module <- Workspace.running_modules(workspace),
          function <- SourceModule.functions_in_order(module),
          function.body != nil,
          named = names(module, function),
          named != %{},
          do: {module, function, named}

    if functions == [],
      do:
        Verdict.not_applicable(%{functions_with_a_name_from_a_client: 0}, [
          "no code reads the name that a client gave a file"
        ]),
      else: judge(functions)
  end

  defp judge(functions) do
    found =
      for {module, function, named} <- functions, one <- stored(module, function, named), do: one

    direct = for {:direct, place} <- found, do: place
    changed = for {:changed, place} <- found, do: place

    signals = %{
      functions_with_a_name_from_a_client: length(functions),
      stored_under_that_name: direct,
      stored_under_a_name_made_of_it: changed
    }

    if direct == [],
      do:
        Verdict.no_fault(
          signals,
          "none of the #{length(functions)} function(s) that read the name of a client puts it in a path as it came",
          "A check cannot tell what a function of the project or a package does with a name that it is given, or whether the files stay in one folder.",
          [
            {changed, "path(s) are made of a name that some function changed first",
             "Look whether two files can get the same name, and use one from `Ecto.UUID.generate/0` when they can."}
          ]
        ),
      else:
        Verdict.refuted(
          signals,
          [
            "#{length(direct)} call(s) put the name that a client gave a file in the path it is stored under"
          ],
          direct
        )
  end

  # `%{variable => level}` for each variable that has the name in it, with nil for a name
  # that is read in place. A level is `:direct`, or `:changed` when a function had it first.
  defp names(module, function) do
    nodes = Enum.flat_map(function.params, &Node.walk/1) ++ Node.walk(function.body)
    read? = Enum.any?(nodes, &(client_name?(&1, nodes) or matched_name(&1) != nil))

    if read? do
      matched = for node <- nodes, name = matched_name(node), into: %{}, do: {name, :direct}
      follow(module, nodes, Map.put(matched, nil, :direct), 5)
    else
      %{}
    end
  end

  defp follow(_module, _nodes, named, 0), do: named

  defp follow(module, nodes, named, left) do
    found =
      for %Node{kind: :call, value: "=", children: [%Node{kind: :var, value: name}, value]} <-
            nodes,
          # A path that is made here is told of here, and not again where it is used.
          not Node.any?(value, &stores?(module, &1)),
          level = level(value, named, nodes),
          reduce: named,
          do: (named -> Map.update(named, name, level, &worse(&1, level)))

    if found == named, do: named, else: follow(module, nodes, found, left - 1)
  end

  # `entry.client_name` of LiveView, and `upload.filename` of Plug next to `upload.path`. A
  # client can also be somebody that the project works for.
  defp client_name?(%Node{kind: :call, value: ".client_name", children: [holder | _]}, nodes) do
    (holder.kind == :var and holder.value =~ ~r/entry|upload/) or
      Enum.any?(nodes, &(&1.kind == :call and Node.base_name(&1) in @of_uploads))
  end

  defp client_name?(%Node{kind: :call, value: ".filename", children: [holder | _]}, nodes) do
    shape = shape(holder)

    Enum.any?(nodes, fn
      %Node{kind: :call, value: ".path", children: [other | _]} -> shape(other) == shape
      %Node{kind: :struct, value: "Plug.Upload"} -> holder.kind == :var
      _node -> false
    end)
  end

  defp client_name?(%Node{}, _nodes), do: false

  defp shape(%Node{} = node), do: {node.kind, node.value, Enum.map(node.children, &shape/1)}

  # `%{client_name: name}` and `%Plug.Upload{filename: name}`.
  defp matched_name(%Node{kind: kind} = node) when kind in [:map, :struct] do
    names = for %Node{kind: :atom, value: value} <- Node.walk(node), do: value

    wanted =
      cond do
        holds?(node, "Plug.Upload") -> "filename"
        "client_type" in names or "client_size" in names -> "client_name"
        true -> nil
      end

    Enum.find_value(Node.walk(node), fn
      %Node{
        kind: :tuple,
        children: [%Node{kind: :atom, value: ^wanted}, %Node{kind: :var, value: name}]
      } ->
        name

      _node ->
        nil
    end)
  end

  defp matched_name(%Node{}), do: nil

  defp holds?(node, name),
    do: node.value == name or match?([%Node{value: ^name} | _], node.children)

  defp level(node, named, nodes) do
    cond do
      client_name?(node, nodes) -> :direct
      node.kind == :var -> named[node.value]
      node.kind in [:fn, :clause] -> nil
      node.kind == :call and node.value in @harmless -> nil
      node.kind == :call and node.value == "=" -> nil
      node.kind == :call and node.value not in @passes_on -> changed(inner(node, named, nodes))
      true -> inner(node, named, nodes)
    end
  end

  defp stores?(module, node), do: SourceModule.find_name(module, node, @stores) != nil

  defp inner(node, named, nodes),
    do: Enum.reduce(node.children, nil, &worse(&2, level(&1, named, nodes)))

  defp changed(nil), do: nil
  defp changed(_level), do: :changed

  defp worse(:direct, _other), do: :direct
  defp worse(_other, :direct), do: :direct
  defp worse(one, other), do: one || other

  # Of `File.cp(path, Path.join(folder, name))` only the call that is furthest out counts.
  defp stored(module, function, named) do
    nodes = Enum.flat_map(function.params, &Node.walk/1) ++ Node.walk(function.body)

    function.body
    |> Node.walk()
    |> Enum.filter(&stores?(module, &1))
    |> Enum.map(fn node -> {node, inner(node, named, nodes)} end)
    |> Enum.reject(fn {_node, level} -> level == nil end)
    |> then(fn found ->
      for {node, level} <- found,
          not Enum.any?(found, fn {other, _level} -> Node.inside?(node, other) end),
          do: {level, %{where: SourceModule.where(module, node), call: node.value}}
    end)
    |> Enum.uniq_by(fn {_level, place} -> place.where end)
  end
end
