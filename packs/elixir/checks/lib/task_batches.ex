defmodule Adherence.TaskBatches do
  @moduledoc "Is there a limit to the tasks that a collection starts, and to the wait for them?"

  @behaviour Adherence.Runner

  alias Adherence.{Comments, Judgement, Names, Node, Place, SourceModule, Verdict, Workspace}

  @streams Names.wanted(~w(
             Task.async_stream Task.Supervisor.async_stream Task.Supervisor.async_stream_nolink
           ))
  @tasks Names.wanted(~w(Task.async Task.Supervisor.async Task.Supervisor.async_nolink))
  @loops ~w(Enum.flat_map Enum.map Stream.map for)
  @bounds ~w(Enum.chunk_every Enum.slice Enum.take Stream.chunk_every)

  @impl true
  def check(workspace, _config) do
    calls =
      for module <- Workspace.running_modules(workspace),
          {%Node{kind: kind} = node, _around} = place when kind in [:call, :capture] <-
            module.code,
          not Place.inside?(place, ["quote"]),
          do: {module, place, node}

    streams =
      for {module, _place, node} <- calls,
          node.kind == :call and SourceModule.find_name(module, node, @streams) != nil,
          do: {module, node}

    batches =
      for {module, place, node} <- calls,
          SourceModule.find_name(module, node, @tasks) != nil,
          collection = collection(place),
          do: {module, node, size(collection, place)}

    if streams == [] and batches == [],
      do: Verdict.not_applicable(%{batches: 0}, ["no code starts a task for each item"]),
      else: judge(streams, batches)
  end

  defp judge(streams, batches) do
    unbounded = for {module, node, :any} <- batches, do: finding(module, node)
    unsure = for {module, node, :unsure} <- batches, do: finding(module, node)
    endless = for {module, node} <- streams, endless?(module, node), do: {module, node}
    {explained, endless} = Enum.split_with(endless, &explained?/1)
    [explained, endless] = for list <- [explained, endless], do: Enum.map(list, &finding/1)

    silent =
      for {module, node} <- streams, not chosen?(node), do: finding(module, node)

    Judgement.of(
      %{
        streams: length(streams),
        batches_of_single_tasks: length(batches),
        a_task_for_each_item: unbounded,
        endless_streams: endless,
        streams_without_max_concurrency: silent
      },
      [
        {unbounded, "place(s) start a task for each item of a collection at once, with no limit"},
        {endless, "stream(s) of tasks have `timeout: :infinity`"}
      ],
      "each of the #{length(streams)} stream(s) of tasks has a time limit, and no code visibly starts a task for each item of any collection",
      "Only a test under load shows whether the limits are right.",
      [
        {silent,
         "stream(s) of tasks do not say `max_concurrency`, so the number of cores decides",
         "Look whether that is right for what the tasks use."},
        {unsure, "place(s) start a task for each item of a range, a part, or what a caller gives",
         "Look how many that can be."},
        {explained, "stream(s) of tasks have `timeout: :infinity`, with a comment beside them",
         "Look whether the comment has a plan for work that never ends."}
      ]
    )
  end

  defp finding({module, node}), do: finding(module, node)
  defp finding(module, node), do: %{where: SourceModule.where(module, node), call: node.value}

  # ---- A task for each item ------------------------------------------------

  # What the nearest loop goes through, for a task that is made in the function of the loop.
  defp collection({node, around}) do
    case Enum.find(
           around,
           &(Node.call?(&1, @loops) or Node.call?(&1, SourceModule.definitions()))
         ) do
      %Node{value: "for"} = loop ->
        body = Node.option(loop, "do")

        if body != nil and (body.id == node.id or Node.inside?(node, body)) do
          Enum.find_value(loop.children, fn
            %Node{value: "<-", children: [_, source]} -> source
            _other -> nil
          end)
        end

      %Node{value: name, children: [source, fun | _]} when name in @loops ->
        if fun.id == node.id or Node.inside?(node, fun), do: source

      _no_loop ->
        nil
    end
  end

  # `:fixed` for what the code itself lists, `:unsure` when something visibly limits it.
  defp size(collection, place) do
    scope = Place.enclosing(place, SourceModule.definitions())

    cond do
      written?(collection, scope) -> :fixed
      Node.any?(collection, &(&1.value == "..")) -> :unsure
      given?(collection, scope) -> :unsure
      scope != nil and Node.any?(scope, &Node.call?(&1, @bounds)) -> :unsure
      true -> :any
    end
  end

  defp written?(%Node{kind: kind}, _scope) when kind in [:list, :attribute, :map], do: true

  defp written?(%Node{kind: :var, value: name}, scope) when scope != nil do
    Enum.any?(Node.walk(scope), fn node ->
      match?(
        %Node{value: "=", children: [%Node{kind: :var, value: ^name}, %Node{kind: :list}]},
        node
      )
    end)
  end

  defp written?(%Node{}, _scope), do: false

  # The callers of the function decide how many there are.
  defp given?(%Node{kind: :var, value: name}, %Node{children: [head | _]}),
    do: Node.count_variable(head, name) > 0

  defp given?(%Node{}, _scope), do: false

  # ---- Streams -------------------------------------------------------------

  defp endless?(module, node) do
    case Node.option(node, "timeout") do
      %Node{kind: :attribute, value: name} ->
        value = module.attributes[name]
        value != nil and Node.atom?(value, ["infinity"])

      %Node{} = limit ->
        Node.atom?(limit, ["infinity"])

      nil ->
        false
    end
  end

  defp explained?({module, node}) do
    comments = Comments.read(module.file.source)
    Enum.any?([node, Node.option(node, "timeout")], &(Comments.around(comments, &1.line) != []))
  end

  # Options that come from somewhere else can hold it.
  defp chosen?(node) do
    last = List.last(node.children)
    Node.option?(node, "max_concurrency") or last.kind in [:var, :attribute, :call]
  end
end
