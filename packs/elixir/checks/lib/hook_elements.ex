defmodule Adherence.HookElements do
  @moduledoc """
  Has each element with a hook an id, and does what does the hook change in it?
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, SourceFiles, Templates, TemplateScripts}

  @impl true
  def check(workspace, _config) do
    {templates, unread} = Templates.sorted(workspace)

    elements =
      for template <- templates,
          {%{kind: :tag} = tag, around} <- Templates.walk(template),
          (hook = Templates.attribute(tag, "phx-hook")) not in [:none, nil],
          do: %{template: template, tag: tag, around: around, hook: name(hook)}

    if elements == [],
      do:
        Templates.nothing_in(
          %{elements_with_a_hook: 0},
          "no template that can be read has a hook",
          unread
        ),
      else: judge(workspace, elements, templates, unread)
  end

  defp name(%Node{kind: :string, value: name}), do: name
  defp name(name) when is_binary(name), do: name
  defp name(_worked_out), do: nil

  defp judge(workspace, elements, templates, unread) do
    nameless =
      for %{tag: tag} = one <- elements,
          Templates.html?(tag) and not Templates.can_have?(tag, "id"),
          do: finding(one)

    code = code(workspace, templates)

    changed =
      for %{tag: tag, hook: hook} = one <- elements,
          changes?(code[hook]),
          not left_alone?(tag, one.around),
          do: finding(one)

    Judgement.of(
      %{
        elements_with_a_hook: length(elements),
        without_an_id: nameless,
        changed_by_the_hook_and_by_live_view: changed,
        templates_that_cannot_be_read: unread
      },
      [
        {nameless, "element(s) with a hook have no id"}
      ],
      "each of the #{length(elements)} element(s) with a hook has an id",
      "A check cannot tell what a package that a hook starts does with the element.",
      [
        {changed, ~s(element(s\) get contents from their hook and have no `phx-update="ignore"`),
         "Look whether a patch of LiveView takes the contents away."},
        Templates.unread_question(unread)
      ]
    )
  end

  defp finding(one),
    do: %{where: "#{one.template.path}:#{one.tag.line}", hook: one.hook}

  # LiveView writes nothing in an element that has nothing of its own, and still empties it.
  defp left_alone?(tag, around) do
    Enum.any?([tag | around], fn
      %{kind: :tag} = one ->
        Templates.attribute(one, "phx-update") != :none or
          Templates.attribute(one, :spread) != :none

      _node ->
        false
    end)
  end

  defp changes?(nil), do: false

  # Something makes or takes away elements in the one that the hook is on.
  # With `updated` the hook makes it again after each patch.
  defp changes?(code) do
    not (code =~ ~r/\bupdated\b/) and changes_contents?(code)
  end

  defp changes_contents?(code) do
    code =~ ~r/this\.el\.(?:innerHTML|innerText|textContent)\s*=[^=]/ or
      code =~ ~r/this\.el\.(?:append|appendChild|prepend|insertBefore|replaceChildren)\(/ or
      code =~ ~r/this\.el\.insertAdjacent\w+\(/
  end

  # ---- The code of the hooks -----------------------------------------------

  # `%{name => code}`, of hooks in the templates and in `assets/js`.
  defp code(workspace, templates) do
    beside =
      for %{hook?: true, name: name, text: text} <- TemplateScripts.scripts(templates),
          is_binary(name),
          into: %{},
          do: {name, text}

    texts =
      for file <- SourceFiles.find(workspace.root, [".js", ".ts"]),
          match?(["assets" | _], file.parts),
          {:ok, text} <- [File.read(file.source)],
          String.valid?(text),
          do: text

    for text <- texts, {name, body} <- objects(text), into: beside, do: {name, body}
  end

  # `Chart: { .. }` and `const Chart = { .. }`, up to the brace that ends them.
  defp objects(text) do
    for [{at, length}, {name_at, name_length}] <-
          Regex.scan(~r/\b([A-Z]\w*)\s*(?::|=)\s*\{/, text, return: :index),
        body = binary_part(text, at + length, byte_size(text) - at - length),
        do: {binary_part(text, name_at, name_length), up_to_end(body, body, 0, 1)}
  end

  defp up_to_end(all, _rest, size, 0), do: binary_part(all, 0, size)
  defp up_to_end(all, "", _size, _depth), do: all
  defp up_to_end(all, "{" <> rest, size, depth), do: up_to_end(all, rest, size + 1, depth + 1)
  defp up_to_end(all, "}" <> rest, size, depth), do: up_to_end(all, rest, size + 1, depth - 1)
  defp up_to_end(all, <<_, rest::binary>>, size, depth), do: up_to_end(all, rest, size + 1, depth)
end
