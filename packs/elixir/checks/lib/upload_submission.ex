defmodule Adherence.UploadSubmission do
  @moduledoc "Does a LiveView keep a file before the person submits the form?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Names, Node, SourceModule, Verdict, Workspace}

  @allow Names.wanted(~w(Phoenix.LiveView.allow_upload))
  @takes ~w(consume_uploaded_entries consume_uploaded_entry)

  @impl true
  def check(workspace, _config) do
    uploads =
      for module <- Workspace.running_modules(workspace),
          {%Node{kind: :call} = node, _around} <- module.code,
          SourceModule.find_name(module, node, @allow) != nil or
            (node.value == "allow_upload" and length(node.children) > 2),
          do: {module, node}

    if uploads == [],
      do: Verdict.not_applicable(%{uploads: 0}, ["no LiveView allows an upload"]),
      else: judge(workspace, uploads)
  end

  defp judge(workspace, uploads) do
    automatic =
      for {module, node} <- uploads,
          match?(%Node{value: "true"}, Node.option(node, "auto_upload")),
          do: {%{where: SourceModule.where(module, node)}, keeps?(workspace, module, node)}

    kept = for {finding, true} <- automatic, do: finding
    sent = for {finding, false} <- automatic, do: finding

    Judgement.of(
      %{uploads: length(uploads), kept_when_sent: kept, sent_when_chosen: sent},
      [
        {kept,
         "upload(s) send a file as soon as it is chosen and keep it in the `progress` function, before the form is submitted"}
      ],
      "none of the #{length(uploads)} upload(s) visibly keeps a file before the form is submitted",
      "A check cannot tell whether a form that is not accepted leaves a file behind.",
      [
        {sent, "upload(s) have `auto_upload: true`",
         "Look whether the person has to see the file before the submit, and what happens to it without one."}
      ]
    )
  end

  # Does the function for the progress take the file out of the upload?
  defp keeps?(workspace, module, node) do
    case Node.option(node, "progress") do
      nil -> false
      progress -> takes?(workspace, module, progress, 2)
    end
  end

  defp takes?(workspace, module, code, depth) do
    Enum.any?(Node.walk(code), fn node ->
      node.kind in [:call, :capture] and
        (Node.base_name(node) in @takes or
           (depth > 0 and
              workspace
              |> Workspace.functions_called(module, SourceModule.full_name(module, node))
              |> Enum.any?(fn {owner, function} ->
                function.body != nil and takes?(workspace, owner, function.body, depth - 1)
              end)))
    end)
  end
end
