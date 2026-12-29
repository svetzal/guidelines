defmodule Adherence.BundledAssets do
  @moduledoc "Do the pages load scripts and styles from the project's own bundles?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Templates, TemplateScripts, Verdict}

  # These have to come from their own servers: the terms of the service say so, or the
  # script is only one of its parts.
  @services ~w(
    challenges.cloudflare.com checkout.stripe.com js.braintreegateway.com js.hcaptcha.com
    js.stripe.com maps.googleapis.com sandbox.web.squarecdn.com web.squarecdn.com
    www.google.com www.paypal.com
  )

  @impl true
  def check(workspace, _config) do
    {templates, unread} = Templates.sorted(workspace)

    if templates == [] and unread == [],
      do: Verdict.not_applicable(%{templates: 0}, ["the project has no HEEx template"]),
      else: judge(templates, unread)
  end

  defp judge(templates, unread) do
    scripts = for one <- TemplateScripts.scripts(templates), not one.hook?, do: one

    away =
      for(
        {one, host} <- Enum.map(scripts, &{&1.where, TemplateScripts.host(&1.src)}),
        do: {one, host}
      ) ++
        styles(templates)

    away = for {where, host} <- away, host != nil, do: %{where: where, host: host}
    {services, vendors} = Enum.split_with(away, &(&1.host in @services))

    inline =
      for %{src: :none} = one <- scripts,
          TemplateScripts.page?(one.template),
          do: {theme?(one), %{where: one.where}}

    own = for {false, one} <- inline, do: one
    theme = for {true, one} <- inline, do: one

    Judgement.of(
      %{
        templates: length(templates),
        files_from_other_servers: vendors,
        files_of_services: services,
        inline_scripts_in_pages: own,
        scripts_that_set_the_theme: theme,
        templates_that_cannot_be_read: unread
      },
      [
        {vendors,
         "script(s) or style sheet(s) come from another server, and not from the bundle"},
        {own, "inline script(s) are in a page, and not in `app.js`"}
      ],
      "no page of the #{length(templates)} template(s) read loads a script or a style sheet from another server, or has a script of its own",
      "Only a build shows that the bundles have all that the pages use.",
      [
        {services, "script(s) come from a service that serves its own",
         "Look whether the service asks for that."},
        {theme, "inline script(s) set the theme before the page is drawn",
         "Look whether each one does only that, and whether a content security policy lets it run, by a nonce or a hash."},
        Templates.unread_question(unread)
      ]
    )
  end

  defp styles(templates) do
    for template <- templates,
        {%{kind: :tag, name: "link"} = tag, _around} <- Templates.walk(template),
        Templates.attribute(tag, "rel") == "stylesheet",
        do:
          {"#{template.path}:#{tag.line}", TemplateScripts.host(Templates.attribute(tag, "href"))}
  end

  # The script of `phx.new`, or one that puts a theme on the page: as `data-theme`, or as
  # the class `dark` of Tailwind.
  defp theme?(%{text: text}) do
    text =~ ~r/phx:(?:set-)?theme/ or
      text =~ ~r/setAttribute\(\s*["']data-theme["']/ or
      text =~ ~r/\.dataset\.theme\s*=(?!=)/ or
      text =~ ~r/\.classList\.(?:add|toggle)\(\s*["']dark["']/
  end
end
