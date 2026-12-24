defmodule Adherence.Templates do
  @moduledoc """
  The HEEx templates of a workspace, as trees of tags.

  They are the `.heex` files and the `~H` texts in the code. This is a small reader of the
  project's own, and no HEEx engine: it knows tags, attributes, `{..}`, `<% .. %>` and
  comments, and reads each expression with Elixir's parser. A template that it cannot read to
  the end, or whose tags do not close, is unread. It has a reason, and no check may judge it.

  A template has its `path`, the `module` of a `~H`, `nodes`, and `unread`, which is nil or
  `{line, reason}`. A node is one of these:

    * `%{kind: :tag, name: name, attributes: attributes, line: line, children: nodes}`, where
      `name` is `"div"`, `".button"`, `"Layouts.app"` or `":item"` for a slot. An attribute is
      `{name, value, line}`, and the name of `{@rest}` is `:spread`. The value is text, an
      `Adherence.Node` for `{..}`, or nil for an attribute without one.
    * `%{kind: :code, node: node, line: line, children: nodes}` for `{..}` and `<%= .. %>`. One
      with a block has a child `%{kind: :part, node: node, line: line, children: nodes}` for each of its
      parts: up to an `else`, or to the next `->`.
    * `%{kind: :text, text: text, line: line, children: []}`
  """

  alias Adherence.{SourceFiles, Syntax, Verdict, Workspace}

  @void ~w(area base br col embed hr img input link meta param source track wbr)
  # What is in them is no HEEx, apart from `<% %>`.
  @raw ~w(script style)

  # More than this and a `}` was never closed.
  @longest_code 20_000

  @doc "Every template of the running system."
  def all(%Workspace{} = workspace) do
    files =
      for file <- SourceFiles.find(workspace.root, [".heex"]),
          hd(file.parts) not in ~w(test bench examples),
          {:ok, text} <- [File.read(file.source)],
          do: new(text, 1, file.path, nil)

    files ++ Enum.flat_map(running_files(workspace), &in_code/1)
  end

  @doc "The templates that a check can judge, and those that it cannot, as findings."
  def sorted(workspace) do
    {read, unread} = workspace |> all() |> Enum.split_with(&(&1.unread == nil))

    unread =
      for %{path: path, unread: {line, reason}} <- unread,
          do: %{where: "#{path}:#{line}", reason: reason}

    {read, unread}
  end

  @doc "What a verdict says of the templates that the reader could not read."
  def unread_question(unread) do
    {unread, "template(s) cannot be read by this check, and it says nothing about them",
     "Look at them yourself."}
  end

  @doc "The verdict when the templates that can be read do not raise the question of the intent."
  def nothing_in(signals, reason, []), do: Verdict.not_applicable(signals, [reason])

  def nothing_in(signals, reason, unread) do
    signals = Map.put(signals, :templates_that_cannot_be_read, unread)
    limit = "Whether the intent applies here depends on what a person finds in them."
    Verdict.no_fault(signals, reason, limit, [unread_question(unread)])
  end

  @doc """
  Every node in a template with the nodes around it, from the inside out:
  `{node, [parent, grandparent, ..]}`.
  """
  def walk(%{nodes: nodes}), do: walk(nodes, [], [])

  defp walk(nodes, around, rest) do
    List.foldr(nodes, rest, fn node, rest ->
      [{node, around} | walk(node.children, [node | around], rest)]
    end)
  end

  @doc "The code in a template, as `{node of the syntax tree, line}`: in attributes too."
  def code(template) do
    for {node, _around} <- walk(template), found <- code_of(node), do: found
  end

  defp code_of(%{kind: :tag, attributes: attributes}),
    do: for({_name, %Adherence.Node{} = value, line} <- attributes, do: {value, line})

  defp code_of(%{kind: kind, node: node, line: line}) when kind in [:code, :part],
    do: [{node, line}]

  defp code_of(_text), do: []

  @doc "The value of an attribute, `nil` when it has none, or `:none` without the attribute."
  def attribute(%{kind: :tag, attributes: attributes}, name) do
    case List.keyfind(attributes, name, 0) do
      {^name, value, _line} -> value
      nil -> :none
    end
  end

  def attribute(_other, _name), do: :none

  @doc "Has the tag this attribute, or can it be among those of a `{@rest}`?"
  def can_have?(tag, name),
    do: attribute(tag, name) != :none or attribute(tag, :spread) != :none

  @doc "Is it a tag of HTML, and no component or slot?"
  def html?(%{kind: :tag, name: <<first, _rest::binary>>}), do: first in ?a..?z
  def html?(_other), do: false

  # ---- Where templates are -------------------------------------------------

  defp running_files(workspace) do
    for(module <- Workspace.running_modules(workspace), do: {module.file, module})
    |> Enum.group_by(&elem(&1, 0), &elem(&1, 1))
    |> Enum.sort_by(fn {file, _modules} -> file.path end)
  end

  defp in_code({file, modules}) do
    with {:ok, source} <- File.read(file.source),
         true <- String.contains?(source, "~H"),
         {:ok, tree} <- parse(source) do
      for {text, line} <- sigils(tree), do: new(text, line, file.path, holder(modules, line))
    else
      _no_template -> []
    end
  end

  # The syntax tree is only walked for texts, so every name in it can be the same one.
  defp parse(source) do
    Code.string_to_quoted(source,
      emit_warnings: false,
      static_atoms_encoder: fn name, _meta ->
        {:ok, if(name == "sigil_H", do: :sigil_H, else: :name)}
      end
    )
  rescue
    _error -> :error
  end

  defp sigils(tree) do
    {_tree, found} =
      Macro.prewalk(tree, [], fn
        {:sigil_H, meta, [{:<<>>, _, [text]}, _modifiers]} = node, found when is_binary(text) ->
          # The text of a heredoc starts on the next line.
          first = if meta[:delimiter] == ~s("""), do: meta[:line] + 1, else: meta[:line]
          {node, [{text, first} | found]}

        node, found ->
          {node, found}
      end)

    Enum.reverse(found)
  end

  # The last module that starts before the line.
  defp holder(modules, line) do
    modules
    |> Enum.filter(fn module -> Enum.any?(module.code, fn {node, _} -> node.line <= line end) end)
    |> List.last()
  end

  @doc "Reads the text of a template that starts at a line of a file."
  def new(text, line, path, module) do
    {nodes, unread} =
      try do
        {text |> tokens(line, false, []) |> tree(), nil}
      catch
        {:unread, line, reason} -> {[], {line, reason}}
      end

    %{path: path, module: module, nodes: nodes, unread: unread}
  end

  # ---- Tokens --------------------------------------------------------------

  # `{:text, text, line}`, `{:code, text, line}`, `{:block, text, line}` for `<% .. %>`,
  # `{:open, name, attributes, closed?, line}` and `{:close, name, line}`.
  # `curly?` is false in `phx-no-curly-interpolation`, which holds the name of its tag.
  defp tokens("", _line, _raw, found), do: Enum.reverse(found)

  defp tokens("<%!--" <> rest, line, raw, found),
    do: skip(rest, "--%>", line, raw, found)

  defp tokens("<!--" <> rest, line, raw, found),
    do: skip(rest, "-->", line, raw, found)

  defp tokens("<%%" <> rest, line, raw, found), do: tokens(rest, line, raw, found)

  defp tokens("<%#" <> rest, line, raw, found), do: skip(rest, "%>", line, raw, found)

  defp tokens("<%" <> rest, line, raw, found) do
    {code, rest} = until(rest, "%>", line)
    code = String.trim_leading(code, "=")
    tokens(rest, line + lines(code), raw, [{:block, code, line} | found])
  end

  # In a `<script>` only its own end counts.
  defp tokens("</" <> rest = text, line, raw, found) do
    case Regex.run(~r/\A([:.\w-]+)\s*>/, rest) do
      [_all, name] when is_binary(raw) and name != raw ->
        plain(text, line, raw, found)

      [all, name] ->
        rest = binary_part(rest, byte_size(all), byte_size(rest) - byte_size(all))
        raw = if raw in [name, {:plain, name}], do: false, else: raw
        tokens(rest, line + lines(all), raw, [{:close, name, line} | found])

      nil when is_binary(raw) ->
        plain(text, line, raw, found)

      nil ->
        throw({:unread, line, "it has a `</` that ends no tag"})
    end
  end

  defp tokens(<<"<", first, _::binary>> = text, line, raw, found)
       when not is_binary(raw) and (first in ?a..?z or first in ?A..?Z or first in [?., ?:]) do
    "<" <> rest = text
    [name] = Regex.run(~r/\A[:.\w-]+/, rest)
    rest = binary_part(rest, byte_size(name), byte_size(rest) - byte_size(name))
    {attributes, closed?, rest, after_it} = attributes(rest, line, [])
    token = {:open, name, attributes, closed?, line}

    inside =
      cond do
        closed? or name in @void -> raw
        name in @raw -> name
        List.keymember?(attributes, "phx-no-curly-interpolation", 0) -> {:plain, name}
        true -> raw
      end

    tokens(rest, after_it, inside, [token | found])
  end

  defp tokens("{" <> rest, line, false, found) do
    {code, rest} = braces(rest, line)
    tokens(rest, line + lines(code), false, [{:code, code, line} | found])
  end

  defp tokens("\\{" <> rest, line, raw, found), do: tokens(rest, line, raw, found)
  defp tokens(text, line, raw, found), do: plain(text, line, raw, found)

  # Text up to the next sign that can mean something.
  defp plain(<<first::utf8, rest::binary>>, line, raw, found) do
    {more, rest} =
      case :binary.match(rest, ["<", "{", "\\"]) do
        {at, _length} -> {binary_part(rest, 0, at), binary_part(rest, at, byte_size(rest) - at)}
        :nomatch -> {rest, ""}
      end

    text = <<first::utf8, more::binary>>

    found =
      case found do
        [{:text, before, at} | others] -> [{:text, before <> text, at} | others]
        _other -> [{:text, text, line} | found]
      end

    tokens(rest, line + lines(text), raw, found)
  end

  defp plain(_not_utf8, line, _raw, _found), do: throw({:unread, line, "it is not UTF-8"})

  defp skip(rest, ending, line, raw, found) do
    {comment, rest} = until(rest, ending, line)
    tokens(rest, line + lines(comment), raw, found)
  end

  defp until(text, ending, line) do
    case String.split(text, ending, parts: 2) do
      [inside, rest] -> {inside, rest}
      [_no_end] -> throw({:unread, line, "it has no `#{ending}` for what starts here"})
    end
  end

  defp lines(text), do: length(:binary.matches(text, "\n"))

  # The code up to the `}` that ends it: the first one with which Elixir can parse it.
  defp braces(text, line), do: braces(text, line, 0)

  defp braces(text, line, from) do
    with true <- from < min(byte_size(text), @longest_code),
         {at, 1} <- :binary.match(text, "}", scope: {from, byte_size(text) - from}) do
      code = binary_part(text, 0, at)

      if whole?(code),
        do: {code, binary_part(text, at + 1, byte_size(text) - at - 1)},
        else: braces(text, line, at + 1)
    else
      _no_end -> throw({:unread, line, "it has a `{` with code that Elixir cannot parse"})
    end
  end

  # `x <- xs, x.ok?` and `name: 1` are only whole in brackets, and `if @a, do: 1` only
  # without.
  defp whole?(code), do: parses?(code) or parses?("[" <> code <> "\n]")

  defp parses?(code) do
    match?(
      {:ok, _},
      Code.string_to_quoted(code,
        emit_warnings: false,
        static_atoms_encoder: fn _name, _meta -> {:ok, :name} end
      )
    )
  rescue
    _error -> false
  end

  # ---- Attributes ----------------------------------------------------------

  # `{attributes, closed?, rest, line}`
  defp attributes(text, line, found) do
    trimmed = String.trim_leading(text)
    blank = binary_part(text, 0, byte_size(text) - byte_size(trimmed))
    line = line + lines(blank)

    case trimmed do
      "/>" <> rest ->
        {Enum.reverse(found), true, rest, line}

      ">" <> rest ->
        {Enum.reverse(found), false, rest, line}

      "<%!--" <> rest ->
        {comment, rest} = until(rest, "--%>", line)
        attributes(rest, line + lines(comment), found)

      "{" <> rest ->
        {code, rest} = braces(rest, line)
        found = [{:spread, expression(code, line), line} | found]
        attributes(rest, line + lines(code), found)

      _name ->
        named_attribute(trimmed, line, found)
    end
  end

  defp named_attribute(text, line, found) do
    case Regex.run(~r/\A[^\s=>\/"'<{]+/, text) do
      [name] ->
        rest = binary_part(text, byte_size(name), byte_size(text) - byte_size(name))
        {value, rest, after_it} = value(rest, line)
        attributes(rest, after_it, [{name, value, line} | found])

      nil ->
        throw({:unread, line, "it has a tag with an attribute that this reader does not know"})
    end
  end

  defp value(rest, line) do
    case Regex.run(~r/\A\s*=\s*/, rest) do
      nil ->
        {nil, rest, line}

      [equals] ->
        rest = binary_part(rest, byte_size(equals), byte_size(rest) - byte_size(equals))
        line = line + lines(equals)
        written(rest, line)
    end
  end

  defp written("{" <> rest, line) do
    {code, rest} = braces(rest, line)
    {expression(code, line), rest, line + lines(code)}
  end

  defp written(<<quote, rest::binary>>, line) when quote in [?", ?'] do
    {text, rest} = until(rest, <<quote>>, line)
    {text, rest, line + lines(text)}
  end

  defp written(_rest, line),
    do: throw({:unread, line, "it has an attribute with a value that has no quotes"})

  # ---- Expressions ---------------------------------------------------------

  # `x <- xs, x.ok?` is a list with two items.
  defp expression(code, line) do
    with {:error, _reason} <- Syntax.read_text(code, "a template", 0, line),
         {:ok, node} <- Syntax.read_text("[" <> code <> "\n]", "a template", 0, line) do
      unwrapped(node)
    else
      {:ok, node} -> unwrapped(node)
      _error -> throw({:unread, line, "it has code that Elixir cannot parse"})
    end
  end

  # ---- The tree ------------------------------------------------------------

  # Each open tag, block or part of a block waits in `open` with the nodes before it.
  defp tree(tokens), do: tree(tokens, [], [])

  defp tree([], nodes, []), do: Enum.reverse(nodes)

  defp tree([], _nodes, [{waiting, _before} | _]),
    do: throw({:unread, waiting.line, "it has a tag or a block without an end"})

  defp tree([{:text, text, line} | rest], nodes, open),
    do: tree(rest, [%{kind: :text, text: text, line: line, children: []} | nodes], open)

  defp tree([{:code, code, line} | rest], nodes, open),
    do: tree(rest, [code(expression(code, line), line, []) | nodes], open)

  defp tree([{:open, name, attributes, closed?, line} | rest], nodes, open) do
    tag = %{kind: :tag, name: name, attributes: attributes, line: line, children: []}

    if closed? or name in @void,
      do: tree(rest, [tag | nodes], open),
      else: tree(rest, [], [{tag, nodes} | open])
  end

  # `</br>` ends nothing.
  defp tree([{:close, name, _line} | rest], nodes, open) when name in @void,
    do: tree(rest, nodes, open)

  defp tree([{:close, name, _line} | rest], nodes, [
         {%{kind: :tag, name: name} = tag, before} | open
       ]),
       do: tree(rest, [%{tag | children: Enum.reverse(nodes)} | before], open)

  defp tree([{:close, name, line} | _rest], _nodes, _open),
    do: throw({:unread, line, "it has a `</#{name}>` that does not fit the tags before it"})

  defp tree([{:block, code, line} | rest], nodes, open) do
    case {part(code), open} do
      {:whole, _open} ->
        tree(rest, [code(expression(code, line), line, []) | nodes], open)

      {:start, _open} ->
        block = code(started(code, line), line, [])
        part = %{kind: :part, node: block.node, line: line, children: []}
        tree(rest, [], [{part, []}, {block, nodes} | open])

      {:middle, [{%{kind: :part} = part, parts} | open]} ->
        part = %{part | children: Enum.reverse(nodes)}
        next = %{kind: :part, node: middle(code, line), line: line, children: []}
        tree(rest, [], [{next, [part | parts]} | open])

      {:end, [{%{kind: :part} = part, parts}, {block, before} | open]} ->
        parts = Enum.reverse([%{part | children: Enum.reverse(nodes)} | parts])
        tree(rest, [%{block | children: parts} | before], open)

      _unmatched ->
        throw({:unread, line, "it has a block whose parts do not fit the tags around them"})
    end
  end

  defp code(node, line, children), do: %{kind: :code, node: node, line: line, children: children}

  # Which part of a block is `if @open do`, `else`, `nil ->`, `end` or `end)`?
  defp part(code) do
    code = code |> without_comment() |> String.trim()

    cond do
      code =~ ~r/\A(?:end\b[\s)\]}]*|\)|\}|\])\z/ -> :end
      code in ~w(else after rescue catch) -> :middle
      code =~ ~r/\Aend\b.*->\z/s -> :middle
      code =~ ~r/\bfn\b[^>]*->\z/s -> :start
      code =~ ~r/->\z/ -> :middle
      code =~ ~r/\bdo\z/ -> :start
      true -> :whole
    end
  end

  defp without_comment(code), do: String.replace(code, ~r/\A\s*#[^\n]*\n/, "")

  # `for item <- @items do` with an end of its own, so that Elixir can parse it.
  defp started(code, line) do
    code = String.trim(code)
    endings = ["\nend", "\nnil end)", "\nnil end))", "\nnil end"]

    Enum.find_value(endings, fn ending ->
      case Syntax.read_text(code <> ending, "a template", 0, line) do
        {:ok, node} -> unwrapped(node)
        _error -> nil
      end
    end) || throw({:unread, line, "it has a block that Elixir cannot parse"})
  end

  # `{:ok, user} ->`, or nothing for `else`.
  defp middle(code, line) do
    case Syntax.read_text("fn " <> String.trim(code) <> " nil end", "a template", 0, line) do
      {:ok, node} -> unwrapped(node)
      _error -> elem(Syntax.read_text("nil", "a template", 0, line), 1)
    end
  end

  defp unwrapped(%{kind: :block, children: [one]}), do: one
  defp unwrapped(node), do: node
end
