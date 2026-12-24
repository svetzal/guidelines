defmodule Adherence.Json do
  @moduledoc """
  JSON, for an Elixir without a `JSON` module of its own.

  What is written is plain ASCII with sorted keys, so that the same verdict always is the
  same bytes, whatever the encoding of stdout.
  """

  @doc "The document for a value. The keys of a map can be atoms."
  def encode(nil), do: "null"
  def encode(flag) when is_boolean(flag), do: Atom.to_string(flag)
  def encode(number) when is_integer(number), do: Integer.to_string(number)
  def encode(text) when is_binary(text), do: [?", escape(text), ?"]

  def encode(list) when is_list(list),
    do: [?[, list |> Enum.map(&encode/1) |> Enum.intersperse(", "), ?]]

  def encode(map) when is_map(map) do
    pairs =
      map
      |> Enum.map(fn {key, value} -> {to_string(key), value} end)
      |> Enum.sort()
      |> Enum.map(fn {key, value} -> [encode(key), ": ", encode(value)] end)

    [?{, Enum.intersperse(pairs, ", "), ?}]
  end

  defp escape(text), do: for(<<char::utf8 <- text>>, do: escaped(char))

  defp escaped(?"), do: ~S(\")
  defp escaped(?\\), do: ~S(\\)
  defp escaped(?\n), do: ~S(\n)
  defp escaped(?\r), do: ~S(\r)
  defp escaped(?\t), do: ~S(\t)
  defp escaped(?\b), do: ~S(\b)
  defp escaped(?\f), do: ~S(\f)
  defp escaped(char) when char in 0x20..0x7E, do: char

  defp escaped(char) do
    for <<unit::16 <- :unicode.characters_to_binary([char], :unicode, :utf16)>> do
      digits = unit |> Integer.to_string(16) |> String.downcase() |> String.pad_leading(4, "0")
      ["\\u", digits]
    end
  end

  @doc "`{:ok, value}` for a document, or `{:error, reason}` when it is not JSON."
  def decode(text) do
    if String.valid?(text) do
      {value, rest} = text |> skip_blanks() |> value()
      if skip_blanks(rest) == "", do: {:ok, value}, else: unexpected(rest)
    else
      {:error, "it is not UTF-8 text."}
    end
  catch
    {:unexpected, ""} -> {:error, "it ends too early."}
    {:unexpected, rest} -> {:error, "line #{line_of(text, rest)} has something unexpected."}
  end

  defp unexpected(rest), do: throw({:unexpected, rest})

  defp line_of(text, rest) do
    before = binary_part(text, 0, byte_size(text) - byte_size(rest))
    length(String.split(before, "\n"))
  end

  defp skip_blanks(<<char, rest::binary>>) when char in ~c" \t\n\r", do: skip_blanks(rest)
  defp skip_blanks(rest), do: rest

  # Each of these gives the value at the start of the text, and the text after it.
  defp value("null" <> rest), do: {nil, rest}
  defp value("true" <> rest), do: {true, rest}
  defp value("false" <> rest), do: {false, rest}
  defp value("\"" <> rest), do: string(rest, [])

  defp value("[" <> rest) do
    case skip_blanks(rest) do
      "]" <> rest -> {[], rest}
      rest -> items(rest, [])
    end
  end

  defp value("{" <> rest) do
    case skip_blanks(rest) do
      "}" <> rest -> {%{}, rest}
      rest -> pairs(rest, %{})
    end
  end

  defp value(text) do
    case Regex.run(~r/\A-?(?:0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?/, text) do
      [digits] -> {String.to_integer(digits), after_prefix(text, digits)}
      [digits | _fraction] -> {digits |> Float.parse() |> elem(0), after_prefix(text, digits)}
      nil -> unexpected(text)
    end
  end

  defp after_prefix(text, prefix) do
    size = byte_size(prefix)
    binary_part(text, size, byte_size(text) - size)
  end

  defp items(text, read) do
    {item, rest} = value(text)

    case skip_blanks(rest) do
      "," <> rest -> rest |> skip_blanks() |> items([item | read])
      "]" <> rest -> {Enum.reverse([item | read]), rest}
      rest -> unexpected(rest)
    end
  end

  defp pairs("\"" <> text, read) do
    {key, rest} = string(text, [])

    case skip_blanks(rest) do
      ":" <> rest ->
        {value, rest} = rest |> skip_blanks() |> value()
        more_pairs(skip_blanks(rest), Map.put(read, key, value))

      rest ->
        unexpected(rest)
    end
  end

  defp pairs(text, _read), do: unexpected(text)

  defp more_pairs("," <> rest, read), do: rest |> skip_blanks() |> pairs(read)
  defp more_pairs("}" <> rest, read), do: {read, rest}
  defp more_pairs(rest, _read), do: unexpected(rest)

  defp string("\"" <> rest, read), do: {read |> Enum.reverse() |> List.to_string(), rest}
  defp string("\\" <> rest, read), do: unescape(rest, read)

  defp string(<<char::utf8, rest::binary>>, read) when char >= 0x20,
    do: string(rest, [char | read])

  defp string(text, _read), do: unexpected(text)

  defp unescape("n" <> rest, read), do: string(rest, [?\n | read])
  defp unescape("t" <> rest, read), do: string(rest, [?\t | read])
  defp unescape("r" <> rest, read), do: string(rest, [?\r | read])
  defp unescape("b" <> rest, read), do: string(rest, [?\b | read])
  defp unescape("f" <> rest, read), do: string(rest, [?\f | read])
  defp unescape("u" <> rest, read), do: unicode(rest, read)

  defp unescape(<<char, rest::binary>>, read) when char in ~c"\"\\/",
    do: string(rest, [char | read])

  defp unescape(text, _read), do: unexpected(text)

  # A character above U+FFFF is written as two halves. A half alone is no character.
  defp unicode(text, read) do
    case hexadecimal(text) do
      {high, "\\u" <> rest} when high in 0xD800..0xDBFF ->
        case hexadecimal(rest) do
          {low, rest} when low in 0xDC00..0xDFFF ->
            string(rest, [0x10000 + (high - 0xD800) * 0x400 + low - 0xDC00 | read])

          _no_half ->
            string("\\u" <> rest, [0xFFFD | read])
        end

      {half, rest} when half in 0xD800..0xDFFF ->
        string(rest, [0xFFFD | read])

      {char, rest} ->
        string(rest, [char | read])
    end
  end

  defp hexadecimal(<<digits::binary-size(4), rest::binary>> = text) do
    case Integer.parse(digits, 16) do
      {number, ""} when number >= 0 -> {number, rest}
      _no_number -> unexpected(text)
    end
  end

  defp hexadecimal(text), do: unexpected(text)
end
