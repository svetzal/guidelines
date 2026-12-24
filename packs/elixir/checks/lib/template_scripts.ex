defmodule Adherence.TemplateScripts do
  @moduledoc "The `<script>` and `<link>` tags in the templates of a workspace."

  alias Adherence.{Node, Templates}

  # Data, and no code that runs.
  @data ~w(application/json application/ld+json importmap speculationrules text/template text/x-template)

  @doc """
  Each `<script>` with its `template`, `where`, the `text` in it, its `src` (text, code or
  `:none`), and `hook?` for one that LiveView takes out of the template.
  """
  def scripts(templates) do
    for template <- templates,
        {%{kind: :tag, name: "script"} = tag, _around} <- Templates.walk(template),
        Templates.attribute(tag, "type") not in @data do
      %{
        template: template,
        where: "#{template.path}:#{tag.line}",
        text: for(%{kind: :text, text: text} <- tag.children, into: "", do: text),
        src: Templates.attribute(tag, "src"),
        name: Templates.attribute(tag, "name"),
        # `:type={Phoenix.LiveView.ColocatedHook}`
        hook?: Templates.attribute(tag, ":type") != :none
      }
    end
  end

  @doc "Is it a whole page, with its own `<html>`?"
  def page?(template) do
    Enum.any?(Templates.walk(template), fn {node, _around} ->
      node.kind == :tag and node.name == "html"
    end)
  end

  @doc "The host of an address on another server, or nil."
  def host(address) when is_binary(address) do
    case Regex.run(~r{\A\s*(?:https?:)?//([^/:?#]+)}, address, capture: :all_but_first) do
      [host] -> String.downcase(host)
      nil -> nil
    end
  end

  def host(%Node{kind: :string, value: address}), do: host(address)

  def host(%Node{kind: :text, children: [%Node{kind: :string, value: start} | _]}),
    do: host(start)

  def host(_other), do: nil
end
