defmodule Adherence.Yaml do
  @moduledoc """
  Reads the part of YAML that workflows are written in.

  What it does not know, such as an anchor or a tag, is an error and never a guess, so that
  a check can say it cannot tell.

  A value is `{:map, line, [{key, value}]}`, `{:list, line, values}` or
  `{:text, line, text}` for anything else. A block of text has the line where its text
  starts.
  """

  @doc "`{:ok, value}`, or `:error` for a text with a part that this cannot read."
  def parse(source) do
    lines =
      source
      |> String.replace_prefix("\uFEFF", "")
      |> String.split(~r/\r?\n/)
      |> Enum.with_index(1)
      |> Enum.map(&line/1)
      |> skip_blank()

    lines = if match?([%{text: "---"} | _], lines), do: tl(lines), else: lines
    {value, rest} = block(lines, 0, 1)
    if skip_blank(rest) == [], do: {:ok, value}, else: :error
  catch
    :unreadable -> :error
  end

  @doc "The value at a key of a map, or nil."
  def at({:map, _line, entries}, key) do
    case List.keyfind(entries, key, 0) do
      {^key, value} -> value
      nil -> nil
    end
  end

  def at(_value, _key), do: nil

  @doc "The text at a key of a map, or nil."
  def text_at(value, key) do
    case at(value, key) do
      {:text, _line, text} -> text
      _other -> nil
    end
  end

  @doc "The values in a list, or none."
  def items({:list, _line, items}), do: items
  def items(_value), do: []

  @doc "The entries of a map, or none."
  def entries({:map, _line, entries}), do: entries
  def entries(_value), do: []

  @doc "Every text in a value."
  def texts({:text, _line, text}), do: [text]
  def texts({:list, _line, items}), do: Enum.flat_map(items, &texts/1)
  def texts({:map, _line, entries}), do: Enum.flat_map(entries, &texts(elem(&1, 1)))
  def texts(nil), do: []

  # ---- Lines -----------------------------------------------------------------

  defp line({text, number}) do
    bare = String.trim_leading(text, " ")
    %{indent: byte_size(text) - byte_size(bare), text: String.trim_trailing(bare), number: number}
  end

  defp skip_blank(lines), do: Enum.drop_while(lines, &blank?/1)
  defp blank?(%{text: text}), do: text == "" or comment?(text)
  defp comment?(text), do: String.starts_with?(text, "#")

  defp item(text), do: Regex.run(~r/\A-(?:(\s+)(.*))?\z/, text, capture: :all_but_first)

  # `{key, what follows the colon}`, or nil.
  defp key(text) do
    pattern =
      ~r/\A(?:"([^"\\]*)"|'([^']*)'|([\w$.\/][^\s:#'"]*(?: [^\s:#'"]+)*))\s*:(?:\s+(.*))?\z/

    case Regex.run(pattern, text, capture: :all_but_first) do
      nil -> nil
      [double] -> {double, ""}
      ["", single] -> {single, ""}
      ["", "", plain] -> {plain, ""}
      [double, single, plain, rest] -> {double <> single <> plain, rest}
    end
  end

  # ---- Blocks ----------------------------------------------------------------

  # The list or map that is indented this much or more, or an empty text.
  defp block(lines, least, number) do
    case skip_blank(lines) do
      [%{indent: indent} = first | _] = lines when indent >= least ->
        if item(first.text), do: list(lines, first, []), else: map(lines, first, [])

      lines ->
        {{:text, number, ""}, lines}
    end
  end

  defp list(lines, first, found) do
    lines = skip_blank(lines)
    line = List.first(lines)
    item = line && item(line.text)

    cond do
      line == nil or line.indent < first.indent or (line.indent == first.indent and item == nil) ->
        {{:list, first.number, Enum.reverse(found)}, lines}

      line.indent > first.indent ->
        throw(:unreadable)

      true ->
        [space, text] = if item == [], do: ["", ""], else: item
        {value, rest} = item_value(tl(lines), line, space, text)
        list(rest, first, [value | found])
    end
  end

  defp item_value(rest, line, space, text) do
    indent = line.indent + 1 + byte_size(space)

    cond do
      text == "" or comment?(text) ->
        block(rest, line.indent + 1, line.number)

      item(text) != nil or key(text) != nil ->
        block([%{line | indent: indent, text: text} | rest], indent, line.number)

      true ->
        value_after(rest, line, text)
    end
  end

  defp map(lines, first, found) do
    lines = skip_blank(lines)
    line = List.first(lines)

    if line == nil or line.indent < first.indent do
      {{:map, first.number, Enum.reverse(found)}, lines}
    else
      key = key(line.text)

      if line.indent > first.indent or key == nil or List.keymember?(found, elem(key, 0), 0),
        do: throw(:unreadable)

      {name, text} = key
      {value, rest} = value_after(tl(lines), line, text)
      map(rest, first, [{name, value} | found])
    end
  end

  # What follows `key:` or a dash.
  defp value_after(rest, line, text) do
    cond do
      text == "" or comment?(text) -> below(rest, line)
      text =~ ~r/\A[|>][-+\d]*(?:\s+#.*)?\z/ -> text_block(rest, line)
      text =~ ~r/\A[\[{]/ -> flow(rest, line, text)
      text =~ ~r/\A["']/ -> {{:text, line.number, quoted(text)}, rest}
      text =~ ~r/\A[&*!|>%@`]/ -> throw(:unreadable)
      true -> plain(rest, line, [without_comment(text)])
    end
  end

  # A list can have the indentation of the key that it belongs to.
  defp below(rest, line) do
    level_list? =
      case skip_blank(rest) do
        [%{indent: indent, text: text} | _] -> indent == line.indent and item(text) != nil
        [] -> false
      end

    block(rest, if(level_list?, do: line.indent, else: line.indent + 1), line.number)
  end

  defp plain(rest, line, parts) do
    case skip_blank(rest) do
      [%{indent: indent, text: text} | more] when indent > line.indent ->
        plain(more, line, [without_comment(text) | parts])

      rest ->
        if Enum.any?(parts, &(&1 =~ ~r/:(?:\s|\z)/)), do: throw(:unreadable)
        {{:text, line.number, parts |> Enum.reverse() |> Enum.join(" ")}, rest}
    end
  end

  defp without_comment(text), do: String.replace(text, ~r/(?:\A|\s+)#.*\z/, "")

  # The lines of `|` and of `>`, which are kept apart, so that each keeps its number.
  defp text_block(rest, line) do
    {lines, rest} = Enum.split_while(rest, &(&1.text == "" or &1.indent > line.indent))
    first = Enum.find(lines, %{indent: 0}, &(&1.text != ""))

    text =
      Enum.map_join(lines, "\n", fn
        %{text: ""} -> ""
        one -> String.duplicate(" ", max(0, one.indent - first.indent)) <> one.text
      end)

    {{:text, line.number + 1, String.trim_trailing(text)}, rest}
  end

  defp quoted(text) do
    case Regex.run(~r/\A(?:"((?:[^"\\]|\\.)*)"|'((?:[^']|'')*)')\s*(?:#.*)?\z/, text) do
      [_all, _none, single] ->
        String.replace(single, "''", "'")

      [_all, double] ->
        Regex.replace(~r/\\(.)/, double, fn _, char -> if char == "n", do: "\n", else: char end)

      [_all] ->
        ""

      nil ->
        throw(:unreadable)
    end
  end

  # ---- `[a, b]` and `{a: b}` -------------------------------------------------

  defp flow(rest, line, text) do
    {text, rest} = until_closed(without_comment(text), rest)
    {value, tokens} = text |> tokens([]) |> flow_value(line.number)
    if tokens == [], do: {value, rest}, else: throw(:unreadable)
  end

  defp until_closed(text, rest) do
    marks = Regex.replace(~r/\$\{\{.*?\}\}|"[^"]*"|'[^']*'/, text, "")
    count = fn pattern -> length(Regex.scan(pattern, marks)) end

    cond do
      count.(~r/[\[{]/) <= count.(~r/[\]}]/) -> {text, rest}
      rest == [] -> throw(:unreadable)
      true -> until_closed("#{text} #{without_comment(hd(rest).text)}", tl(rest))
    end
  end

  defp tokens("", found), do: Enum.reverse(found)

  defp tokens(text, found) do
    pattern =
      ~r/\A(?:\s+|\$\{\{.*?\}\}[^,\[\]{}]*|"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[\[\]{},]|:(?=\s)|[^\s,\[\]{}:"'](?:[^,\[\]{}:]|:(?!\s))*)/

    case Regex.run(pattern, text) do
      nil ->
        throw(:unreadable)

      [token] ->
        rest = binary_part(text, byte_size(token), byte_size(text) - byte_size(token))
        token = String.trim(token)
        tokens(rest, if(token == "", do: found, else: [token | found]))
    end
  end

  defp flow_value(["[" | tokens], number), do: flow_items(tokens, number, [])
  defp flow_value(["{" | tokens], number), do: flow_entries(tokens, number, [])

  defp flow_value([token | tokens], number) do
    cond do
      token =~ ~r/\A[\]},:&*!]/ -> throw(:unreadable)
      token =~ ~r/\A["']/ -> {{:text, number, quoted(token)}, tokens}
      true -> {{:text, number, token}, tokens}
    end
  end

  defp flow_value([], _number), do: throw(:unreadable)

  defp flow_items(["]" | tokens], number, found),
    do: {{:list, number, Enum.reverse(found)}, tokens}

  defp flow_items(tokens, number, found) do
    {value, tokens} = flow_value(tokens, number)
    flow_items(after_comma(tokens, "]"), number, [value | found])
  end

  defp flow_entries(["}" | tokens], number, found),
    do: {{:map, number, Enum.reverse(found)}, tokens}

  defp flow_entries(tokens, number, found) do
    with {{:text, _, key}, [":" | tokens]} <- flow_value(tokens, number) do
      {value, tokens} = flow_value(tokens, number)
      flow_entries(after_comma(tokens, "}"), number, [{key, value} | found])
    else
      _no_pair -> throw(:unreadable)
    end
  end

  defp after_comma(["," | tokens], _closing), do: tokens
  defp after_comma([closing | _] = tokens, closing), do: tokens
  defp after_comma(_tokens, _closing), do: throw(:unreadable)
end
