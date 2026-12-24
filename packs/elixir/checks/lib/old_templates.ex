defmodule Adherence.OldTemplates do
  @moduledoc "Are the templates HEEx, with the forms of `Phoenix.Component`?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Layers, Names, Node, SourceFiles, SourceModule, Templates, Verdict}
  alias Adherence.{Workspace}

  @forms ~w(form_for inputs_for)
  @holders ["", "Phoenix.HTML", "Phoenix.HTML.Form"]

  @impl true
  def check(workspace, _config) do
    web = workspace |> Workspace.running_modules() |> Enum.filter(&Layers.web?/1)
    {templates, unread} = Templates.sorted(workspace)
    eex = for %{parts: [first | _]} = file <- files(workspace), first != "priv", do: file

    old = Enum.any?(web, fn module -> old_sigils(module) ++ forms(module) != [] end)

    if web == [] or (templates ++ unread ++ eex == [] and not old) do
      Verdict.not_applicable(%{templates: 0}, ["no template belongs to a web layer"])
    else
      judge(web, templates, unread, eex)
    end
  end

  defp files(workspace), do: SourceFiles.find(workspace.root, [".html.eex", ".html.leex"])

  defp judge(web, templates, unread, eex) do
    sigils = Enum.flat_map(web, &old_sigils/1)
    in_code = Enum.flat_map(web, &forms/1)

    in_templates =
      for template <- templates,
          {code, _line} <- Templates.code(template),
          node <- Node.walk(code),
          form?(template.module, node),
          uniq: true,
          do: %{where: "#{template.path}:#{node.line}"}

    {live, plain} = Enum.split_with(eex, &String.ends_with?(&1.path, ".leex"))
    live = for file <- live, do: %{where: file.path}
    plain = for file <- plain, do: %{where: file.path}

    Judgement.of(
      %{
        templates: length(templates),
        old_sigils: sigils,
        old_forms: in_code ++ in_templates,
        leex_files: live,
        eex_files: plain,
        templates_that_cannot_be_read: unread
      },
      [
        {sigils, "template(s) are written in `~E` or `~L`, and not in `~H`"},
        {in_code ++ in_templates,
         "call(s) of `form_for` or `inputs_for` of Phoenix.HTML, which `<.form>` and `<.inputs_for>` replace"},
        {live, "template file(s) are `.leex`, which `.heex` replaces"}
      ],
      "each of the #{length(templates)} template(s) read is HEEx, and none has a form of Phoenix.HTML",
      "Only a build shows that the templates compile with this version of Phoenix.",
      [
        {plain, "template file(s) of HTML are `.eex`, which checks no tags",
         "Look whether they can be `.heex`."},
        Templates.unread_question(unread)
      ]
    )
  end

  defp old_sigils(module) do
    for {%Node{kind: :sigil, value: value} = node, _around} <- module.code,
        value in ~w(sigil_E sigil_L),
        do: %{where: SourceModule.where(module, node)}
  end

  defp forms(module) do
    for {node, _around} <- module.code,
        form?(module, node),
        do: %{where: SourceModule.where(module, node)}
  end

  # `<.inputs_for>` is a tag, and no call.
  defp form?(module, %Node{kind: :call, value: value, children: [_first, _second | _]}) do
    {holder, name} = Names.split(value)

    name in @forms and holder in @holders and
      not (holder == "" and module != nil and SourceModule.defines?(module, name))
  end

  defp form?(_module, %Node{}), do: false
end
