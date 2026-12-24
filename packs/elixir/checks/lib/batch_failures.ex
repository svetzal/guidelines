defmodule Adherence.BatchFailures do
  @moduledoc """
  Does one failing task of a batch leave the caller alive?

  `Task.async_stream` links each task to its caller. A task that raises takes the caller
  with it, so the caller never sees `{:exit, reason}` for that, unless it traps exits.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Names, Node, Place, SourceModule, Verdict, Workspace}

  @linked Names.wanted(~w(Task.async_stream Task.Supervisor.async_stream))
  @apart Names.wanted(~w(Task.Supervisor.async_stream_nolink))

  @impl true
  def check(workspace, _config) do
    calls =
      for module <- Workspace.running_modules(workspace),
          {%Node{kind: :call} = node, _around} = place <- module.code,
          not Place.inside?(place, ["quote"]),
          do: {module, place, node}

    linked =
      for {module, place, node} <- calls,
          SourceModule.find_name(module, node, @linked) != nil,
          do: {role(module, place, node), finding(module, node)}

    apart =
      Enum.count(calls, fn {module, _, node} ->
        SourceModule.find_name(module, node, @apart) != nil
      end)

    if linked == [] and apart == 0,
      do: Verdict.not_applicable(%{streams: 0}, ["no code runs a stream of tasks"]),
      else: judge(linked, apart)
  end

  defp judge(linked, apart) do
    of = fn wanted -> for {^wanted, one} <- linked, do: one end

    Judgement.of(
      %{
        linked_streams: length(linked),
        streams_without_a_link: apart,
        answers_that_never_come: of.(:never),
        streams_that_end_the_caller: of.(:linked)
      },
      [
        {of.(:never),
         "linked stream(s) have code for `{:exit, reason}`, which never comes: the caller ends with the task"}
      ],
      "no code waits for the failure of a task that would end the caller first",
      "Only a test with a task that raises shows what is left.",
      [
        {of.(:linked), "stream(s) of tasks are linked to the caller",
         "Look whether one failure should end the whole batch and the caller."}
      ]
    )
  end

  defp finding(module, node), do: %{where: SourceModule.where(module, node), call: node.value}

  defp role(module, place, node) do
    scope = Place.enclosing(place, SourceModule.definitions())

    cond do
      Enum.any?(module.code, fn {node, _} -> Node.atom?(node, ["trap_exit"]) end) -> :held
      catches_all?(node) -> :held
      scope == nil or not waits_for_exit?(scope) -> :linked
      # With it `{:exit, :timeout}` comes. Without a word about the options, it can be there.
      kills_late_tasks?(node) -> :linked
      true -> :never
    end
  end

  # `{:exit, reason} -> ..`
  defp waits_for_exit?(scope) do
    Node.any?(scope, fn
      %Node{kind: :tuple, children: [first, _reason]} -> Node.atom?(first, ["exit"])
      _node -> false
    end)
  end

  defp kills_late_tasks?(node) do
    last = List.last(node.children)

    Node.option?(node, "on_timeout") or Node.option?(node, "zip_input_on_exit") or
      last.kind in [:var, :attribute, :call]
  end

  # The function of the task hands every failure back itself.
  defp catches_all?(node),
    do: Node.any?(node, &(&1.kind == :atom and &1.value in ["rescue", "catch"]))
end
