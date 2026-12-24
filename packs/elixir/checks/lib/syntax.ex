defmodule Adherence.Syntax do
  @moduledoc """
  The syntax tree of a source file as `Adherence.Node`s.

  Elixir's own parser reads the file. Nothing of the source is compiled, evaluated or
  loaded, and nothing here judges it. Three things are worked out that a reader of the
  code does without noticing:

    * a module has its full name, through `alias` and the modules around it
    * `x |> f(y)` is the call `f(x, y)`
    * `~w(a b)a` is the list `[:a, :b]`
  """

  alias Adherence.Node

  # What these attributes hold is documentation or types, and never runs.
  @not_code [:doc, :moduledoc, :typedoc, :spec, :type, :typep, :opaque, :callback] ++
              [:macrocallback]

  # Their text is a template or prose that no check reads, and it can be long.
  @template_sigils [:sigil_H, :sigil_L, :sigil_E]

  # The parser makes an atom of every name, and Elixir ends when it has too many. So
  # reading stops with this many left for the rest of the program.
  @atoms_left 50_000

  @doc """
  Reads a file and numbers its nodes from `first_id`.

  The answer is `{:ok, node}`, `{:error, {message, line}}` when the file cannot be read
  or parsed, or `:too_many_names`.
  """
  def read(path, first_id) do
    case File.read(path) do
      {:ok, source} -> read_text(source, path, first_id)
      {:error, reason} -> {:error, {"cannot be read: #{inspect(reason)}", nil}}
    end
  end

  @doc """
  Reads the text of a file, as `read/2` does. The path is only for messages, and `line` is
  the line of the file that the text starts at.
  """
  def read_text(source, path, first_id, line \\ 1) do
    with {:ok, quoted} <- parse(source, path, line) do
      {node, _next_id} =
        quoted |> node_of(%{module: nil, aliases: %{}, line: line}) |> number(first_id)

      {:ok, node}
    else
      {:error, {meta, message, token}} -> {:error, {describe(message, token), line_in(meta)}}
    end
  catch
    :too_many_names -> :too_many_names
  end

  defp parse(source, path, line) do
    room = :erlang.system_info(:atom_limit) - @atoms_left

    Code.string_to_quoted(source,
      file: path,
      line: line,
      emit_warnings: false,
      warnings: false,
      static_atoms_encoder: fn name, _meta -> atom(name, room) end
    )
  rescue
    error -> {:error, {[], Exception.message(error), ""}}
  end

  defp atom(name, room) do
    if :erlang.system_info(:atom_count) < room,
      do: {:ok, String.to_atom(name)},
      else: throw(:too_many_names)
  end

  defp describe({before, rest}, token), do: describe("#{before}#{token}#{rest}", "")

  defp describe(message, token) do
    "#{message}#{token}" |> String.split("\n") |> hd() |> String.trim()
  end

  defp line_in(meta) when is_list(meta), do: meta[:line]
  defp line_in(line) when is_integer(line), do: line

  # Numbers a node, then what is in it. The answer has the next free number too.
  defp number({kind, line, value, children}, id) do
    {children, next_id} = Enum.map_reduce(children, id + 1, &number/2)

    node = %Node{
      id: id,
      last: next_id - 1,
      kind: kind,
      line: line,
      value: value,
      children: children
    }

    {node, next_id}
  end

  # Text that is not UTF-8, such as "\xFF", is read one byte at a time.
  defp readable(text) do
    if String.valid?(text), do: text, else: :unicode.characters_to_binary(text, :latin1)
  end

  # ---- Nodes, as `{kind, line, value, children}` -----------------------------

  defp node(kind, env, value, children \\ []), do: {kind, env.line, value, children}

  defp nodes(list, env), do: Enum.map(list, &node_of(&1, env))

  defp node_of(atom, env) when is_atom(atom), do: node(:atom, env, Atom.to_string(atom))
  defp node_of(text, env) when is_binary(text), do: node(:string, env, readable(text))
  defp node_of(number, env) when is_integer(number), do: node(:number, env, "#{number}")
  defp node_of(number, env) when is_float(number), do: node(:number, env, "#{number}")
  defp node_of({left, right}, env), do: node(:tuple, env, nil, nodes([left, right], env))

  defp node_of(list, env) when is_list(list) do
    # 'text' is a list of characters.
    if list != [] and Enum.all?(list, &is_integer/1) and List.ascii_printable?(list),
      do: node(:string, env, List.to_string(list)),
      else: node(:list, env, nil, nodes(list, env))
  end

  defp node_of({form, meta, arguments}, env) do
    form_of(form, arguments, %{env | line: meta[:line] || env.line})
  end

  defp node_of(other, env), do: node(:other, env, inspect(other))

  # ---- Forms ---------------------------------------------------------------

  defp form_of(:__block__, expressions, env) do
    {children, _env} = Enum.map_reduce(expressions, env, &{node_of(&1, &2), after_it(&1, &2)})
    node(:block, env, nil, children)
  end

  defp form_of(:__aliases__, segments, env) do
    case full_name({:__aliases__, [], segments}, env) do
      nil -> node(:other, env, "module")
      name -> node(:module, env, name)
    end
  end

  defp form_of(:__MODULE__, context, env) when is_atom(context),
    do: node(:module, env, env.module || "__MODULE__")

  defp form_of(:alias, [target | options], env) do
    targets = for {full, short} <- aliases(target, options, env), do: alias_node(full, short, env)
    if length(targets) == 1, do: hd(targets), else: node(:block, env, nil, targets)
  end

  # `import A.{B, C}`
  defp form_of(directive, [{{:., _, [_, :{}]}, _, _} = target | options], env)
       when directive in [:import, :require, :use] do
    calls =
      for {full, _short} <- aliases(target, [], env) do
        node(:call, env, "#{directive}", [node(:module, env, full) | nodes(options, env)])
      end

    node(:block, env, nil, calls)
  end

  defp form_of(form, [name | rest], env) when form in [:defmodule, :defprotocol] do
    full = module_name(name, env)
    node(:defmodule, env, full, nodes(rest, %{env | module: full}))
  end

  defp form_of(:defimpl, [protocol | rest], env) do
    full = "#{full_name(protocol, env)}.#{implemented_for(rest, env)}"
    node(:defmodule, env, full, nodes(rest, %{env | module: full}))
  end

  defp form_of(:@, [{:doc, _, [false]}], env), do: node(:other, env, "@doc false")

  defp form_of(:@, [{name, _, [value]}], env) do
    if name in @not_code,
      do: node(:other, env, "@#{name}"),
      else: node(:define, env, "#{name}", [node_of(value, env)])
  end

  defp form_of(:@, [{name, _, _}], env), do: node(:attribute, env, "#{name}")

  defp form_of(:{}, items, env), do: node(:tuple, env, nil, nodes(items, env))
  defp form_of(:%{}, items, env), do: node(:map, env, nil, nodes(items, env))

  defp form_of(:%, [name, {:%{}, _, items}], env) do
    value = name |> node_of(env) |> elem(2)
    node(:struct, env, value, nodes(items, env))
  end

  defp form_of(:fn, clauses, env), do: node(:fn, env, nil, nodes(clauses, env))

  defp form_of(:->, [patterns, body], env),
    do: node(:clause, env, nil, [node(:list, env, nil, nodes(patterns, env)), node_of(body, env)])

  defp form_of(:&, [{:/, _, [{name, _, context}, arity]}], env)
       when is_atom(name) and is_atom(context) and is_integer(arity),
       do: node(:capture, env, "#{name}", [node_of(arity, env)])

  defp form_of(:&, [{:/, _, [{{:., _, [_, _]} = called, _, []}, arity]}], env)
       when is_integer(arity) do
    {_call, _line, name, _receiver} = form_of(called, [], env)
    node(:capture, env, name, [node_of(arity, env)])
  end

  defp form_of(:&, [index], env) when is_integer(index), do: node(:var, env, "&#{index}")
  defp form_of(:&, [body], env), do: node(:fn, env, "&", [node_of(body, env)])

  defp form_of(:|>, [left, right], env), do: piped(left, right, env)

  defp form_of(:<<>>, parts, env), do: node(:text, env, nil, Enum.map(parts, &part_of(&1, env)))

  defp form_of({:., _, [called]}, arguments, env),
    do: node(:call, env, ".()", nodes([called | arguments], env))

  defp form_of({:., _, [receiver, name]}, arguments, env) do
    case {module_called(receiver, env), name} do
      {nil, name} when is_atom(name) ->
        on_value(receiver, name, arguments, env)

      {module, name} when is_atom(name) ->
        node(:call, env, "#{module}.#{name}", nodes(arguments, env))

      _unquoted ->
        node(:call, env, "unquote", nodes([receiver | arguments], env))
    end
  end

  defp form_of(name, context, env) when is_atom(name) and is_atom(context),
    do: node(:var, env, "#{name}")

  defp form_of(name, arguments, env) when is_atom(name) do
    if sigil?(name), do: sigil(name, arguments, env), else: local_call(name, arguments, env)
  end

  defp form_of(called, arguments, env),
    do: node(:call, env, "unquote", nodes([called | arguments], env))

  defp local_call(name, arguments, env),
    do: node(:call, env, "#{name}", nodes(arguments, env))

  # `socket.assigns` and `module.run(x)`: the first child is what the dot is on.
  defp on_value(receiver, name, arguments, env),
    do: node(:call, env, ".#{name}", nodes([receiver | arguments], env))

  defp piped(left, {:|>, meta, [middle, right]}, env),
    do: piped({:|>, meta, [left, middle]}, right, env)

  defp piped(left, {name, meta, context}, env) when is_atom(name) and is_atom(context),
    do: node_of({name, meta, [left]}, env)

  defp piped(left, {form, meta, arguments}, env) when is_list(arguments),
    do: node_of({form, Keyword.delete(meta, :no_parens), [left | arguments]}, env)

  defp piped(left, right, env), do: node(:call, env, "|>", nodes([left, right], env))

  # ---- Text ----------------------------------------------------------------

  # `"a #{b}"` is the text "a " and then `b`.
  defp part_of({:"::", _, [{{:., _, [Kernel, :to_string]}, _, [value]}, _]}, env),
    do: node_of(value, env)

  defp part_of(part, env), do: node_of(part, env)

  defp sigil?(name), do: String.starts_with?(Atom.to_string(name), "sigil_")

  defp sigil(name, [{:<<>>, _, [text]}, modifiers], env)
       when name in [:sigil_w, :sigil_W] and is_binary(text) do
    kind = if modifiers == ~c"a", do: :atom, else: :string
    node(:list, env, nil, Enum.map(String.split(text), &node(kind, env, &1)))
  end

  defp sigil(name, _arguments, env) when name in @template_sigils,
    do: node(:sigil, env, "#{name}")

  defp sigil(name, [text | _modifiers], env),
    do: node(:sigil, env, "#{name}", [node_of(text, env)])

  defp sigil(name, _arguments, env), do: node(:sigil, env, "#{name}")

  # ---- Names ---------------------------------------------------------------

  defp module_called(module, _env) when is_atom(module) and module != nil do
    case Atom.to_string(module) do
      "Elixir." <> name -> name
      name when name in ["true", "false"] -> nil
      name -> ":" <> name
    end
  end

  defp module_called({:__aliases__, _, _} = name, env), do: full_name(name, env)
  defp module_called({:__MODULE__, _, context}, env) when is_atom(context), do: env.module
  defp module_called(_value, _env), do: nil

  defp full_name({:__MODULE__, _, _}, env), do: env.module

  defp full_name({:__aliases__, _, [{:__MODULE__, _, _} | rest]}, env),
    do: Enum.join([env.module | rest], ".")

  defp full_name({:__aliases__, _, [:"Elixir" | rest]}, _env), do: Enum.join(rest, ".")

  defp full_name({:__aliases__, _, [first | rest]}, env) when is_atom(first) do
    if Enum.all?(rest, &is_atom/1) do
      first = Atom.to_string(first)
      Enum.join([Map.get(env.aliases, first, first) | rest], ".")
    end
  end

  defp full_name(_expression, _env), do: nil

  # A module inside another has the name of both.
  defp module_name({:__aliases__, _, [first | _]} = name, %{module: outer})
       when is_binary(outer) and is_atom(first) and first != :"Elixir" do
    "#{outer}.#{full_name(name, %{module: outer, aliases: %{}})}"
  end

  defp module_name(name, env), do: full_name(name, env) || "unquote"

  defp implemented_for(rest, env) do
    options = rest |> List.flatten() |> Enum.filter(&match?({_, _}, &1))

    case List.keyfind(options, :for, 0) do
      {:for, target} -> full_name(target, env) || "unquote"
      nil -> env.module || "unquote"
    end
  end

  # `[{full name, short name}]` of an alias directive.
  defp aliases({{:., _, [outer, :{}]}, _, names}, _options, env) do
    outer = full_name(outer, env)

    for {:__aliases__, _, segments} <- names, outer != nil do
      {Enum.join([outer | segments], "."), last_segment(segments)}
    end
  end

  defp aliases(target, options, env) do
    with [[as: {:__aliases__, _, [short]}]] when is_atom(short) <- options,
         full when full != nil <- full_name(target, env) do
      [{full, Atom.to_string(short)}]
    else
      nil -> []
      _no_other_name -> for full <- [full_name(target, env)], full, do: {full, last_segment(full)}
    end
  end

  defp last_segment(segments) when is_list(segments), do: "#{List.last(segments)}"
  defp last_segment(name), do: name |> String.split(".") |> List.last()

  defp alias_node(full, short, env), do: node(:alias, env, full, [node(:string, env, short)])

  # What an expression changes for the ones after it in the same block.
  defp after_it({:alias, _, [target | options]}, env),
    do: add_aliases(env, aliases(target, options, env))

  defp after_it({directive, _, [target, [as: _] = options]}, env)
       when directive == :require,
       do: add_aliases(env, aliases(target, [options], env))

  defp after_it({:defmodule, _, [{:__aliases__, _, [first | _]} = name | _]}, env)
       when is_binary(env.module) and is_atom(first) do
    if module_name(name, env) == full_name(name, %{env | aliases: %{}}),
      do: env,
      else: add_aliases(env, [{"#{env.module}.#{first}", Atom.to_string(first)}])
  end

  defp after_it(_expression, env), do: env

  defp add_aliases(env, pairs) do
    named = Map.new(pairs, fn {full, short} -> {short, full} end)
    %{env | aliases: Map.merge(env.aliases, named)}
  end
end
