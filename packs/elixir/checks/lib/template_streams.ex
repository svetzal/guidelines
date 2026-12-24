defmodule Adherence.TemplateStreams do
  @moduledoc """
  Do the templates keep the contract of LiveView for streams?

  The element around the items has an id and `phx-update="stream"`, and each item has the id
  that the stream gives it. Without them LiveView cannot find the item that changed.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, Templates}

  @impl true
  def check(workspace, _config) do
    {templates, unread} = Templates.sorted(workspace)

    places = for template <- templates, place <- Templates.walk(template), do: {template, place}
    loops = for {template, place} <- places, loop = loop(place), do: {template, loop}

    updates =
      for {template, {node, _around}} <- places,
          is_binary(update = Templates.attribute(node, "phx-update")),
          update in ~w(append prepend stream),
          do: {template, node, update}

    if loops == [] and updates == [],
      do:
        Templates.nothing_in(%{streams: 0}, "no template that can be read draws a stream", unread),
      else: judge(loops, updates, length(templates), unread)
  end

  defp judge(loops, updates, templates, unread) do
    old = for {template, node, update} <- updates, update != "stream", do: at(template, node)

    nameless =
      for {template, node, "stream"} <- updates,
          Templates.html?(node) and not Templates.can_have?(node, "id"),
          do: at(template, node)

    found = for {template, loop} <- loops, what <- lacks(loop), do: {what, at(template, loop)}
    of = fn wanted -> for {^wanted, place} <- found, do: place end

    Judgement.of(
      %{
        templates: templates,
        streams: length(loops),
        old_updates: old,
        containers_without_an_id: nameless,
        streams_outside_a_stream_container: of.(:container),
        items_without_their_id: of.(:item),
        streams_that_a_component_holds: of.(:unsure),
        templates_that_cannot_be_read: unread
      },
      [
        {old, ~s(element(s\) have `phx-update="append"` or `"prepend"`, which streams replace)},
        {nameless, ~s(element(s\) have `phx-update="stream"` and no id)},
        {of.(:container), ~s(stream(s\) are drawn in an element without `phx-update="stream"`)},
        {of.(:item), "stream(s) are drawn without the id that the stream gives each item"}
      ],
      clean(length(loops)),
      "Only a test in LiveView shows that one item changes and the others stay.",
      [
        {of.(:unsure), "stream(s) are drawn inside a component, or at the top of one",
         ~s(Look whether the element around the items has an id and `phx-update="stream"`.)},
        Templates.unread_question(unread)
      ]
    )
  end

  defp clean(0), do: "each element with `phx-update=\"stream\"` has an id"

  defp clean(loops),
    do: "each of the #{loops} stream(s) in the templates has a container and an id for each item"

  defp at(template, %{line: line}), do: %{where: "#{template.path}:#{line}"}

  # A tag with `:for={{id, x} <- @streams.name}`, or a block with `for` around tags.
  defp loop({%{kind: :tag} = tag, around}) do
    with %Node{} = code <- Templates.attribute(tag, ":for"),
         {:ok, pattern} <- drawn(code) do
      %{line: tag.line, pattern: pattern, items: [tag], around: around}
    else
      _no_stream -> nil
    end
  end

  defp loop({%{kind: :code, node: %Node{kind: :call, value: "for"} = code} = block, around}) do
    case drawn(code) do
      {:ok, pattern} ->
        items =
          for %{children: nodes} <- block.children, %{kind: :tag} = tag <- nodes, do: tag

        %{line: block.line, pattern: pattern, items: items, around: around}

      nil ->
        nil
    end
  end

  defp loop(_place), do: nil

  # The pattern for the items of a stream, when this goes through one.
  defp drawn(code) do
    Enum.find_value(Node.walk(code), fn
      %Node{kind: :call, value: "<-", children: [pattern, source]} ->
        if stream?(source), do: {:ok, pattern}

      _node ->
        nil
    end)
  end

  defp stream?(%Node{kind: :call, value: "." <> _, children: [from | _]}),
    do: match?(%Node{kind: :attribute, value: "streams"}, from)

  defp stream?(%Node{}), do: false

  defp lacks(loop), do: container(loop) ++ item(loop)

  defp container(%{around: around}) do
    case Enum.find(around, &(&1.kind == :tag)) do
      nil ->
        [:unsure]

      tag ->
        cond do
          streams?(Templates.attribute(tag, "phx-update")) -> []
          not Templates.html?(tag) -> [:unsure]
          Templates.attribute(tag, :spread) != :none -> [:unsure]
          true -> [:container]
        end
    end
  end

  # `phx-update="stream"`, or code that can give that.
  defp streams?("stream"), do: true

  defp streams?(%Node{} = code),
    do: Node.any?(code, &(&1.kind != :string or &1.value == "stream"))

  defp streams?(_other), do: false

  defp item(%{pattern: pattern, items: items}) do
    id = id_name(pattern)

    cond do
      items == [] or id == :unknown ->
        []

      Enum.any?(items, &has?(&1, id)) ->
        []

      Enum.all?(items, &(Templates.html?(&1) and Templates.attribute(&1, :spread) == :none)) ->
        [:item]

      true ->
        []
    end
  end

  defp id_name(%Node{kind: :tuple, children: [%Node{kind: :var, value: name}, _item]}), do: name
  defp id_name(%Node{}), do: :unknown

  defp has?(tag, name) do
    case Templates.attribute(tag, "id") do
      %Node{} = code -> Node.any?(code, &(&1.kind == :var and &1.value == name))
      _text -> false
    end
  end
end
