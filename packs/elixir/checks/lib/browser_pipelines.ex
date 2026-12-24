defmodule Adherence.BrowserPipelines do
  @moduledoc """
  Does each pipeline of a Phoenix router that serves pages check CSRF tokens and set the
  secure headers?
  """

  @behaviour Adherence.Runner

  alias Adherence.{Comments, Node, SourceModule, Verdict, Workspace}

  @forgery ~w(protect_from_forgery Plug.CSRFProtection)
  @headers ~w(put_secure_browser_headers)

  @impl true
  def check(workspace, _config) do
    routers =
      for module <- workspace.modules,
          Workspace.running?(module) and SourceModule.uses?(module, ["Phoenix.Router"]),
          do: {module, pipelines(module)}

    pages = for {module, all} <- routers, one <- all, page?(one), do: {module, one, all}

    if pages == [],
      do:
        Verdict.not_applicable(%{pipelines_for_pages: 0}, [
          "no router has a pipeline that serves pages"
        ]),
      else: judge(workspace, pages)
  end

  defp judge(workspace, pages) do
    lacks =
      for {module, pipeline, all} <- pages, {name, plugs} <- wanted(pipeline) do
        if not has?(pipeline, plugs) do
          finding = %{
            where: SourceModule.where(module, pipeline.node),
            pipeline: pipeline.name,
            lacks: name
          }

          {doubt(workspace, module, pipeline, all, plugs), finding}
        end
      end

    lacks = Enum.reject(lacks, &(&1 == nil))
    faults = for {nil, finding} <- lacks, do: finding
    doubts = for {doubt, finding} <- lacks, doubt != nil, do: Map.put(finding, :but, doubt)
    signals = %{pipelines_for_pages: length(pages), lacking: faults, lacking_with_a_doubt: doubts}

    if faults == [] do
      Verdict.no_fault(
        signals,
        "no pipeline for pages visibly lacks the check of CSRF tokens or the secure headers",
        "A check cannot tell whether a change of the headers, such as a policy for content, has a good reason.",
        [
          {doubts,
           "pipeline(s) lack one of them, and #{doubts |> Enum.map(& &1.but) |> Enum.uniq() |> Enum.join(", or ")}",
           "Look whether that is enough."}
        ]
      )
    else
      evidence =
        for one <- faults,
            do: "#{one.where}: the pipeline :#{one.pipeline} serves pages without `#{one.lacks}`"

      Verdict.refuted(signals, evidence, Enum.uniq_by(faults, & &1.where))
    end
  end

  # Without a session there is nothing that a forged request could use.
  defp wanted(pipeline) do
    forgery =
      if has?(pipeline, ["fetch_session"]), do: [{"protect_from_forgery", @forgery}], else: []

    forgery ++ [{"put_secure_browser_headers", @headers}]
  end

  defp doubt(workspace, module, pipeline, all, plugs) do
    cond do
      Enum.any?(all, &(&1.name in partners(module, pipeline.name) and has?(&1, plugs))) ->
        "another pipeline goes with it that has it"

      comment?(module, pipeline.node) ->
        "a comment stands with it"

      elsewhere?(workspace, plugs) ->
        "other code of the project does it"

      true ->
        nil
    end
  end

  defp pipelines(module) do
    for {%Node{kind: :call, value: "pipeline", children: [%Node{kind: :atom, value: name} | _]} =
           node, _around} <- module.code do
      plugs =
        for %Node{kind: :call, value: "plug", children: [plug | arguments]} <- Node.walk(node),
            do: {plug.value, arguments}

      %{name: name, node: node, plugs: plugs}
    end
  end

  defp has?(pipeline, names), do: Enum.any?(pipeline.plugs, &(elem(&1, 0) in names))

  defp page?(pipeline) do
    accepts =
      for {"accepts", arguments} <- pipeline.plugs,
          argument <- arguments,
          %Node{kind: :string, value: format} <- Node.walk(argument),
          do: format

    "html" in accepts or
      (accepts == [] and has?(pipeline, ~w(fetch_live_flash fetch_flash put_root_layout)))
  end

  # The pipelines that some route goes through together with this one: in the same
  # `pipe_through`, or in that of a scope around it.
  defp partners(module, name) do
    through =
      for {%Node{kind: :call, value: "pipe_through", children: [names | _]} = node, around} <-
            module.code do
        scopes = for %Node{kind: :call, value: "scope", id: id} <- around, do: id
        {node.id, scopes, for(%Node{kind: :atom, value: value} <- Node.walk(names), do: value)}
      end

    for {_id, scopes, names} <- through,
        name in names,
        {_other, others, more} <- through,
        others -- scopes == [] or scopes -- others == [],
        partner <- more,
        partner != name,
        uniq: true,
        do: partner
  end

  defp comment?(module, node) do
    last = node |> Node.walk() |> Enum.map(& &1.line) |> Enum.max()
    comments = Comments.read(module.file.source)
    own = for line <- node.line..last//1, text = comments[line], do: text
    own ++ Comments.around(comments, node.line) != []
  end

  defp elsewhere?(workspace, plugs) do
    headers = if plugs == @headers, do: ~w(content-security-policy x-frame-options), else: []

    Enum.any?(workspace.modules, fn module ->
      Workspace.running?(module) and not SourceModule.uses?(module, ["Phoenix.Router"]) and
        Enum.any?(module.code, fn {node, _around} ->
          node.value in headers or
            (node.kind in [:call, :capture, :atom, :module, :alias] and
               (node.value in plugs or
                  (node.kind in [:call, :capture] and Node.base_name(node) in plugs)))
        end)
    end)
  end
end
