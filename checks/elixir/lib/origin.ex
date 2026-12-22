defmodule Adherence.Origin do
  @moduledoc """
  Where a value comes from, as far as the source shows it. It is one of these:

    * `:fixed`: written in the code, such as a literal, a module attribute, a comparison
    * `:unknown`: nothing here shows where it comes from
    * an `Adherence.Origin.Outside`: it visibly comes from somebody else
  """

  defmodule Outside do
    @moduledoc """
    A value from elsewhere: the parameters of a request, an event or a channel message,
    decoded JSON, a file or an HTTP response.

    `source` says where it came in. For a map, `only` are the keys that can hold a value
    from outside, or nil for any key, and `without` are keys that the code has since given
    a value of its own.

    `checked?` is true when a function on its way asks whether it is one of the values
    that are allowed. Whether the answer then decides anything is for a reader.
    """

    alias __MODULE__

    @enforce_keys [:source]
    defstruct [:source, only: nil, without: MapSet.new(), checked?: false]

    @doc "Can a value from outside be at this key?"
    def can_set?(%Outside{only: only, without: without}, key),
      do: key not in without and (only == nil or key in only)

    @doc "A value that can be either."
    def either(%Outside{} = one, %Outside{} = other) do
      %Outside{
        # What is told of the two is how the unchecked one came in.
        source: if(one.checked? and not other.checked?, do: other.source, else: one.source),
        only: if(one.only && other.only, do: MapSet.union(one.only, other.only)),
        without:
          one.without
          |> MapSet.union(other.without)
          |> Enum.reject(&(can_set?(one, &1) or can_set?(other, &1)))
          |> MapSet.new(),
        checked?: one.checked? and other.checked?
      }
    end

    @doc "The same value with only these keys from outside."
    def restrict(%Outside{} = outside, only),
      do: %{outside | only: only, without: MapSet.new()}

    @doc "The map after the code gave these keys a value of its own."
    def drop(%Outside{} = outside, keys),
      do: %{outside | without: MapSet.union(outside.without, keys)}

    @doc "The map after a value from outside was put at this key."
    def put(%Outside{} = outside, key),
      do: %{outside | without: MapSet.delete(outside.without, key)}
  end

  @type t :: :fixed | :unknown | %Outside{}

  @doc "What a value is that can be any of these."
  def join(origins), do: Enum.reduce(origins, :fixed, &join(&2, &1))

  defp join(%Outside{} = known, %Outside{} = other), do: Outside.either(known, other)
  defp join(%Outside{} = known, _other), do: known
  defp join(_known, %Outside{} = other), do: other
  defp join(:fixed, :unknown), do: :unknown
  defp join(known, _other), do: known

  @doc "What a map holds at a key, which is `:unknown` when the code set it."
  def at(%Outside{} = map, key) do
    if Outside.can_set?(map, key), do: any_value(map), else: :unknown
  end

  def at(origin, _key), do: origin

  @doc "What a map holds at a key that the code does not write out."
  def any_value(%Outside{} = map), do: Outside.restrict(map, nil)
  def any_value(origin), do: origin
end
