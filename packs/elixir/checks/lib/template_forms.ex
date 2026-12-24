defmodule Adherence.TemplateForms do
  @moduledoc "Do the templates read a form, or the changeset behind it?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, Templates}

  @forms ~w(form .form .simple_form)

  @impl true
  def check(workspace, _config) do
    {templates, unread} = Templates.sorted(workspace)

    forms =
      for template <- templates,
          {%{kind: :tag, name: name} = tag, _around} when name in @forms <-
            Templates.walk(template),
          do: {template, tag}

    found =
      for template <- templates,
          {code, _line} <- Templates.code(template),
          node <- Node.walk(code),
          node.kind == :attribute and changeset?(node.value),
          uniq: true,
          do: %{where: "#{template.path}:#{node.line}", reads: "@" <> node.value}

    if forms == [] and found == [],
      do: Templates.nothing_in(%{forms: 0}, "no template that can be read has a form", unread),
      else: judge(forms, found, unread)
  end

  defp changeset?(name), do: name == "changeset" or String.ends_with?(name, "_changeset")

  defp judge(forms, found, unread) do
    Judgement.of(
      %{
        forms: length(forms),
        templates_that_read_a_changeset: found,
        templates_that_cannot_be_read: unread
      },
      [{found, "place(s) in templates read a changeset, and not a form that `to_form/2` makes"}],
      "none of the #{length(forms)} form(s) in the templates is visibly made of a changeset",
      "Only a test shows that a form keeps what a person typed, and shows its errors.",
      [Templates.unread_question(unread)]
    )
  end
end
