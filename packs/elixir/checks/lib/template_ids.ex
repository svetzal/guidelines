defmodule Adherence.TemplateIds do
  @moduledoc "Do forms and the other elements that something looks for have one id each?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, Templates}

  @forms ~w(form .form .simple_form)
  @sends ~w(phx-submit phx-change)
  @branches ~w(case cond if unless with)

  @impl true
  def check(workspace, _config) do
    {templates, unread} = Templates.sorted(workspace)

    tags =
      for template <- templates,
          {%{kind: :tag} = tag, around} <- Templates.walk(template),
          not drawing?(around),
          do: {template, tag, around}

    forms =
      for {_template, %{name: name} = tag, _around} = one <- tags,
          name in @forms and Enum.any?(@sends, &(Templates.attribute(tag, &1) != :none)),
          do: one

    fixed =
      for {template, tag, around} <- tags,
          name = fixed_id(tag),
          do: %{template: template, tag: tag, around: around, id: name}

    if forms == [] and fixed == [],
      do:
        Templates.nothing_in(
          %{forms: 0, fixed_ids: 0},
          "no template that can be read has a form of LiveView or an id",
          unread
        ),
      else: judge(forms, fixed, unread)
  end

  # The parts of a drawing name each other by ids, and nothing else does.
  defp drawing?(around), do: Enum.any?(around, &(&1.kind == :tag and &1.name == "svg"))

  defp fixed_id(tag) do
    id = Templates.attribute(tag, "id")
    # What a component does with an id is its own matter.
    if is_binary(id) and id != "" and (Templates.html?(tag) or tag.name in [".form", ".input"]),
      do: id
  end

  defp judge(forms, fixed, unread) do
    nameless =
      for {template, tag, _around} <- forms,
          not Templates.can_have?(tag, "id"),
          do: %{where: "#{template.path}:#{tag.line}"}

    repeated = for one <- fixed, repeated?(one), do: finding(one)

    twice =
      fixed
      |> Enum.reject(&(repeated?(&1) or conditional?(&1)))
      |> Enum.group_by(&{&1.template.path, first_line(&1.template), &1.id})
      |> Enum.flat_map(fn {_key, [_first | rest]} ->
        Enum.map(rest, fn one -> finding(one) end)
      end)
      |> Enum.sort_by(& &1.where)

    Judgement.of(
      %{
        forms: length(forms),
        fixed_ids: length(fixed),
        forms_without_an_id: nameless,
        ids_repeated_by_a_loop: repeated,
        ids_used_twice: twice,
        templates_that_cannot_be_read: unread
      },
      [
        {nameless, "form(s) of LiveView have no id"},
        {repeated, "element(s) in a loop have a fixed id, so each item gets the same one"},
        {twice, "element(s) have the id of another one in the same template"}
      ],
      "each of the #{length(forms)} form(s) of LiveView has an id, and no template visibly uses an id twice",
      "Only the whole page shows whether two components use one id, or whether another element needs one.",
      [Templates.unread_question(unread)]
    )
  end

  defp finding(one), do: %{where: "#{one.template.path}:#{one.tag.line}", id: one.id}
  defp first_line(%{nodes: [first | _]}), do: first.line
  defp first_line(_template), do: 1

  defp repeated?(%{tag: tag, around: around}), do: Enum.any?([tag | around], &loop?/1)

  # A loop through a list that is written there can have one item.
  defp loop?(%{kind: :tag} = tag) do
    case Templates.attribute(tag, ":for") do
      %Node{} = code -> not written?(code)
      _no_loop -> false
    end
  end

  defp loop?(%{kind: :code, node: %Node{kind: :call, value: "for"} = code}),
    do: not written?(code)

  defp loop?(_node), do: false

  defp written?(code) do
    Node.any?(code, fn node ->
      match?(%Node{kind: :call, value: "<-", children: [_, %Node{kind: :list}]}, node)
    end)
  end

  defp conditional?(%{tag: tag, around: around}) do
    Enum.any?([tag | around], fn
      %{kind: :tag} = tag -> Templates.attribute(tag, ":if") != :none or slot?(tag)
      %{kind: :code, node: node} -> Node.call?(node, @branches) or node.kind != :call
      _node -> false
    end)
  end

  # A component decides whether it draws a slot.
  defp slot?(tag), do: String.starts_with?(tag.name, ":")
end
