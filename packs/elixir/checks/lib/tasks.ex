defmodule Adherence.Tasks do
  @moduledoc "Does something keep hold of the work that a workspace starts beside its own?"

  @behaviour Adherence.Runner

  import Adherence.Assertion, only: [assertion?: 1]

  alias Adherence.{Names, Node, Place, SourceModule, Verdict, Workspace}

  # Nothing hears of it when one of these fails, and nothing stops it.
  @detached ~w(:erlang.spawn Node.spawn Task.start spawn)

  # Their failure reaches the process that started them.
  @linked ~w(:erlang.spawn_link Node.spawn_link Task.start_link spawn_link)

  @watched ~w(:erlang.spawn_monitor spawn_monitor)

  @awaited ~w(Task.async)

  @supervised ~w(
    Task.Supervisor.async Task.Supervisor.async_nolink Task.Supervisor.start_child
  )

  # They start tasks and wait for them, with the option `timeout` as the limit.
  @streams ~w(
    Task.Supervisor.async_stream Task.Supervisor.async_stream_nolink Task.async_stream
  )

  # Their second argument, or an option, is the limit.
  @waits ~w(Task.await Task.await_many Task.shutdown Task.yield Task.yield_many)

  @all Names.wanted(
         @detached ++ @linked ++ @watched ++ @awaited ++ @supervised ++ @streams ++ @waits
       )

  # Watching a process by hand: then somebody hears of its end.
  @watches Names.wanted(~w(:erlang.link :erlang.monitor Process.link Process.monitor))

  @impl true
  def check(workspace, _config) do
    calls = workspace |> Workspace.running_modules() |> task_calls()
    started = Enum.count(calls, fn {_module, _place, name} -> name not in @waits end)
    sorted = Enum.group_by(calls, &role/1, &finding/1)

    signals = %{
      tasks_and_processes_started: started,
      detached: sorted[:detached] || [],
      never_awaited: sorted[:never_awaited] || [],
      endless_waits: sorted[:endless_wait] || [],
      assertions_in_detached_processes: unseen_assertions(workspace),
      linked_by_hand: sorted[:linked_by_hand] || []
    }

    judge(signals, calls)
  end

  defp judge(signals, calls) do
    faults = [
      {signals.detached, "call(s) start work that nothing supervises, links or monitors"},
      {signals.never_awaited, "call(s) of Task.async start a task that nothing awaits"},
      {signals.endless_waits, "wait(s) for a task have no time limit"},
      {signals.assertions_in_detached_processes,
       "process(es) in a test make an assertion whose failure the test does not see"}
    ]

    evidence = for {[_ | _] = found, fault} <- faults, do: "#{length(found)} #{fault}"

    cond do
      evidence != [] ->
        Verdict.refuted(signals, evidence, Enum.flat_map(faults, &elem(&1, 0)))

      calls == [] ->
        reason = "the running system starts no tasks or processes by hand"
        Verdict.not_applicable(signals, [reason])

      true ->
        Verdict.no_fault(
          signals,
          "#{signals.tasks_and_processes_started} place(s) start a task or a process, and " <>
            "none lets go of it or waits for it without a time limit",
          "A check cannot tell what the caller does when a task fails or takes too long.",
          [
            {signals.linked_by_hand,
             "place(s) link work to the process that starts it, instead of giving it a supervisor",
             "Whether its failure should end that process too is for a reader to judge."}
          ]
        )
    end
  end

  # What a call is an example of:
  #
  #   * `:detached`: nothing notices when it fails, or ends it with the system
  #   * `:never_awaited`: the code drops the task, so its answer and its time limit are
  #     nobody's
  #   * `:endless_wait`: a wait for a task with `:infinity` as its limit
  #   * `:linked_by_hand`: no fault, for the failure reaches the process that started it
  defp role({module, place, name}) when name in @detached,
    do: if(watched?(module, place), do: :held, else: :detached)

  defp role({_module, place, name}) when name in @linked,
    do: if(starts_the_module?(place), do: :held, else: :linked_by_hand)

  defp role({module, place, name}) when name in @awaited,
    do: if(dropped?(place) and not takes_messages?(module), do: :never_awaited, else: :held)

  defp role({module, {node, _around}, name}) when name in @streams or name in @waits,
    do: if(endless?(limit(node, name), module), do: :endless_wait, else: :held)

  defp role({_module, _place, _name}), do: :held

  # In a test, an assertion in a process that the test does not hear of.
  defp unseen_assertions(workspace) do
    for {module, {node, _around} = place, name} = call <-
          workspace |> Workspace.test_modules() |> task_calls(),
        name in @detached,
        not watched?(module, place),
        Node.any?(node, &assertion?/1),
        do: finding(call)
  end

  defp finding({module, {node, _around}, _name}),
    do: %{where: SourceModule.where(module, node), call: node.value}

  defp task_calls(modules) do
    for module <- modules,
        {%Node{kind: :call} = node, _around} = place <- module.code,
        name = SourceModule.find_name(module, node, @all) || without_import(module, node),
        not Place.inside?(place, ["quote"]),
        do: {module, place, name}
  end

  # `spawn` needs no import.
  defp without_import(module, %Node{value: name}) do
    if is_map_key(@all.full, name) and not SourceModule.defines?(module, name), do: name
  end

  # Does the function that starts it also monitor or link a process?
  defp watched?(module, place) do
    case Place.enclosing(place, SourceModule.definitions() ++ ["test"]) do
      nil -> false
      holder -> Node.any?(holder, &(SourceModule.find_name(module, &1, @watches) != nil))
    end
  end

  # `def start_link(_), do: Task.start_link(&run/0)`: a supervisor calls this.
  defp starts_the_module?({_node, around}) do
    Enum.any?(around, fn
      %Node{kind: :call, value: "def", children: [head | _]} ->
        Node.any?(head, &(&1.value == "start_link"))

      %Node{} ->
        false
    end)
  end

  # Does nothing get the task: no variable that is read, no caller, no list?
  defp dropped?({node, [%Node{kind: :call, value: "=", children: [pattern, value]} | _]} = place)
       when value.id == node.id,
       do: unread?(pattern, place) and not last?(Place.parent(place))

  # `Enum.each` drops what its function returns.
  defp dropped?({_node, [%Node{kind: :fn}, caller | _]}), do: Node.call?(caller, ["Enum.each"])

  defp dropped?({_node, [%Node{kind: :clause}, holder, caller | _]}),
    do: holder.kind == :fn and Node.call?(caller, ["Enum.each"])

  defp dropped?(place), do: Place.statement?(place) and not last?(place)

  defp unread?(%Node{kind: :var, value: "_" <> _}, _place), do: true

  defp unread?(%Node{kind: :var, value: name}, place) do
    scope = Place.enclosing(place, SourceModule.definitions())
    scope != nil and Node.count_variable(scope, name) < 2
  end

  defp unread?(%Node{}, _place), do: false

  # Is it the value of the body it is in?
  defp last?({node, [%Node{kind: :block, children: expressions} | _]}),
    do: List.last(expressions).id == node.id

  defp last?(_place), do: true

  # Does it receive the answer itself, with `handle_info({ref, answer}, state)`?
  defp takes_messages?(module) do
    Enum.any?(
      SourceModule.function(module, "handle_info"),
      &match?([%Node{kind: :tuple} | _], &1.params)
    ) or Enum.any?(module.code, fn {node, _around} -> Node.call?(node, ["receive"]) end)
  end

  defp limit(node, name) when name in @streams, do: Node.option(node, "timeout")

  defp limit(node, _name),
    do: Node.option(node, "timeout") || Node.option(node, "limit") || Enum.at(node.children, 1)

  defp endless?(nil, _module), do: false

  defp endless?(%Node{kind: :attribute, value: name}, module) do
    value = module.attributes[name]
    value != nil and Node.atom?(value, ["infinity"])
  end

  defp endless?(%Node{} = limit, _module), do: Node.atom?(limit, ["infinity"])
end
