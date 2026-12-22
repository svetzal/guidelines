defmodule Adherence.Names do
  @moduledoc """
  The parts of names such as `Shop.Repo.get`, `:timer.sleep`, `.assigns` and `==`, and
  sets of full names to look for.
  """

  @doc """
  `{"Shop.Repo", "get"}` for `Shop.Repo.get`. A name without a dot has `""` as holder.
  """
  def split(name) do
    case :binary.matches(name, ".") do
      [] ->
        {"", name}

      dots ->
        {at, 1} = List.last(dots)
        {binary_part(name, 0, at), binary_part(name, at + 1, byte_size(name) - at - 1)}
    end
  end

  @doc "`Shop` for `Shop.Repo.get`, or nil for a name without a dot."
  def root(name) do
    case String.split(name, ".", parts: 2) do
      [root, _rest] -> root
      [_no_dot] -> nil
    end
  end

  @doc """
  `get!` for `Shop.Repo.get!`, `:timer.get!` and `.get!`: the word at the end, with its
  `!` or `?`. A name that does not end in a word, such as `==`, stays as it is.
  """
  def base(name), do: last_word(name, name, 0, 0)

  # `start` is where the word began that ends at `at`.
  defp last_word(<<char, rest::binary>>, name, start, at)
       when char in ?a..?z or char in ?A..?Z or char in ?0..?9 or char == ?_ or char > 127,
       do: last_word(rest, name, start, at + 1)

  defp last_word(rest, name, start, at)
       when rest in ["", "!", "?"] and at > start,
       do: binary_part(name, start, byte_size(name) - start)

  defp last_word(<<_char, rest::binary>>, name, _start, at),
    do: last_word(rest, name, at + 1, at + 1)

  defp last_word("", name, _start, _at), do: name

  @doc "Is this one word, without a `!` or a `?`?"
  def word?(""), do: false
  def word?(name), do: plain?(name)

  defp plain?(<<char, rest::binary>>)
       when char in ?a..?z or char in ?A..?Z or char in ?0..?9 or char == ?_ or char > 127,
       do: plain?(rest)

  defp plain?(rest), do: rest == ""

  @doc "Is this one word, with or without a `!` or a `?` at its end?"
  def function?(name), do: word?(name) or word?(String.replace(name, ~r/[!?]\z/, ""))

  @doc "Full names to look for with `Adherence.SourceModule.find_name/3`."
  def wanted(names) do
    names = Enum.sort(names)

    %{
      full: Map.new(names, &{&1, true}),
      # `%{"sleep" => ["Process"]}` for `Process.sleep`.
      holders: names |> Enum.map(&split/1) |> Enum.group_by(&elem(&1, 1), &elem(&1, 0))
    }
  end
end
