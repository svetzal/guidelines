defmodule Adherence.Waits do
  @moduledoc "How do tests wait for other processes: for a signal, or for a time?"

  @behaviour Adherence.Runner

  alias Adherence.{Names, Node, SourceModule, Tests, Verdict, Workspace}

  @sleeps Names.wanted(~w(:timer.sleep Process.sleep))

  # Functions that run the function they are given at once, so that a sleep in it is a
  # sleep of the test, next to those of `Enum` and `Stream`. Any other `fn` is code that
  # something else runs, such as a stub.
  @captures ~w(capture_io capture_log with_io with_log)
  @run_at_once @captures ++
                 ~w[assert_raise catch_error catch_exit catch_throw on_exit then tap .()]

  # What a loop asks when it waits for a process to start or to end. A monitor or a
  # reply says the same without asking again.
  @process_state Names.wanted(~w(
    DynamicSupervisor.count_children DynamicSupervisor.which_children GenServer.whereis
    Process.alive? Process.info Process.whereis Registry.lookup Registry.whereis_name
    Supervisor.count_children Supervisor.which_children
  ))

  @process_modules ~w(
    Agent DynamicSupervisor GenServer Process Registry Supervisor Task Task.Supervisor
    :sys :timer :gen_server :gen_statem
  )

  @process_calls ~w(
    assert_receive refute_receive receive send spawn spawn_link spawn_monitor
    start_supervised start_supervised! start_link_supervised start_link_supervised!
    stop_supervised stop_supervised!
  )

  @impl true
  def check(workspace, _config) do
    tests = Tests.all(workspace)

    if tests == [] or not works_with_processes?(workspace) do
      reason = "no test starts, messages or waits for a process"
      Verdict.not_applicable(%{tests: length(tests)}, [reason])
    else
      judge(length(tests), sleeps(tests, workspace))
    end
  end

  defp judge(tests, sleeps) do
    signals = %{
      tests: tests,
      fixed_waits: sleeps.fixed,
      polls_of_processes: sleeps.process_polls,
      other_polls_with_sleeps: sleeps.other_polls,
      sleeps_in_code_handed_on: sleeps.not_the_test
    }

    faults = [
      {sleeps.fixed, "sleep(s) make a test wait for a fixed time instead of a signal"},
      {sleeps.process_polls, "loop(s) ask again and again for the state of a process"}
    ]

    case for {[_ | _] = found, fault} <- faults, do: "#{length(found)} #{fault}" do
      [] ->
        Verdict.no_fault(
          signals,
          "no test waits for a fixed time or polls the state of a process",
          "A check cannot tell whether each test waits for the signal that its assertion needs.",
          [
            {sleeps.other_polls, "loop(s) in tests sleep between looks at something else",
             "Whether that has a signal to wait for is for a reader to judge."}
          ]
        )

      evidence ->
        Verdict.refuted(signals, evidence, sleeps.fixed ++ sleeps.process_polls)
    end
  end

  # Every sleep in test code, sorted by what it does there:
  #
  #   * `fixed`: the test stops for a time and goes on, whatever has happened
  #   * `process_polls`: a loop asks for the state of a process and sleeps in between
  #   * `other_polls`: a loop sleeps between looks at something else, such as a port or
  #     another program, which may have no signal to wait for
  #   * `not_the_test`: code that a test hands to something else, such as a slow stub
  defp sleeps(tests, workspace) do
    test_modules = Workspace.test_modules(workspace)

    setups =
      for module <- test_modules,
          {node, _around} = place <- module.code,
          Node.call?(node, ~w(setup setup_all)) and Node.option?(node, "do"),
          do: {module, place}

    starts = Enum.map(tests, &{&1.module, &1.place}) ++ setups

    # `sleeps` are `{sort, module, node}`, the last one found first. `handed` has what each
    # helper is called with, by its id.
    walked =
      Enum.reduce(starts, %{seen: MapSet.new(), sleeps: [], handed: %{}}, fn {module, place},
                                                                             walked ->
        follow(module, place, nil, workspace, walked)
      end)

    in_flow =
      walked.sleeps
      |> Enum.reverse()
      |> Enum.group_by(&sort(&1, walked.handed), fn {_loop, module, node} -> {module, node} end)

    not_the_test =
      for module <- test_modules,
          {node, _around} <- module.code,
          sleep?(module, node) and node.id not in walked.seen,
          do: finding(module, node)

    %{
      fixed: in_reading_order(in_flow[:fixed]),
      process_polls: in_reading_order(in_flow[:process_poll]),
      other_polls: in_reading_order(in_flow[:other_poll]),
      not_the_test: not_the_test
    }
  end

  # Walks what a test runs itself, and the helpers it calls. `helper` is the
  # `{module, function}` that this code is of, or nil.
  defp follow(module, start, helper, workspace, walked) do
    module
    |> own_flow(start)
    |> Enum.reduce(walked, fn {node, _around} = place, walked ->
      walked = note_sleep(walked, module, place, helper)

      if node.kind == :call,
        do: follow_helpers(module, node, workspace, walked),
        else: walked
    end)
  end

  defp note_sleep(walked, module, {node, _around} = place, helper) do
    if sleep?(module, node) and node.id not in walked.seen do
      loop = if helper && calls_itself?(helper), do: helper, else: enclosing_loop(place)
      sleeps = [{loop, module, node} | walked.sleeps]
      %{walked | seen: MapSet.put(walked.seen, node.id), sleeps: sleeps}
    else
      walked
    end
  end

  defp follow_helpers(module, node, workspace, walked) do
    name = SourceModule.full_name(module, node)

    for {owner, function} <- Workspace.functions_called(workspace, module, name),
        owner.file.test_code?,
        reduce: walked do
      %{seen: seen, handed: handed} = walked ->
        walked = %{
          walked
          | handed: Map.update(handed, function.id, node.children, &(node.children ++ &1))
        }

        if function.id in seen do
          walked
        else
          walked = %{walked | seen: MapSet.put(seen, function.id)}
          follow(owner, function.place, {owner, function}, workspace, walked)
        end
    end
  end

  defp sort({nil, _module, _node}, _handed), do: :fixed

  # A helper that calls itself. What it is called with can ask for the process too.
  defp sort({{owner, function}, _module, _node}, handed) do
    {code, _around} = function.place
    poll([code | Map.get(handed, function.id, [])], owner)
  end

  defp sort({%Node{} = loop, module, _node}, _handed), do: poll([loop], module)

  defp poll(code, module) do
    if Enum.any?(code, &asks_for_process?(module, &1)), do: :process_poll, else: :other_poll
  end

  defp finding(module, node) do
    call = if Node.call?(node, ["receive"]), do: "receive with only an after", else: node.value
    %{where: SourceModule.where(module, node), call: call}
  end

  defp in_reading_order(nil), do: []

  defp in_reading_order(found) do
    found
    |> Enum.sort_by(fn {module, node} -> {module.file.path, node.line} end)
    |> Enum.map(fn {module, node} -> finding(module, node) end)
  end

  # A call that stops for a time. `:infinity` keeps a process alive instead.
  defp sleep?(module, %Node{kind: :call} = node) do
    if SourceModule.find_name(module, node, @sleeps) do
      match?([limit | _] when limit.kind != :atom or limit.value != "infinity", node.children)
    else
      bare_after?(node)
    end
  end

  defp sleep?(_module, %Node{}), do: false

  # `receive do after 100 -> :ok end`
  defp bare_after?(%Node{value: "receive"} = node) do
    messages = Node.option(node, "do")
    limits = node |> Node.option("after") |> limits()

    (messages == nil or messages.children == []) and limits != [] and
      not Enum.any?(limits, &(Node.atom?(&1, ["infinity"]) or &1.value == "0"))
  end

  defp bare_after?(%Node{}), do: false

  defp limits(nil), do: []

  defp limits(%Node{children: clauses}),
    do: for(%Node{children: [%Node{children: [limit | _]} | _]} <- clauses, do: limit)

  # The places of this code that run when it does, not the functions it passes on.
  defp own_flow(module, place), do: own_flow(module, place, [])

  defp own_flow(module, {node, around} = place, rest) do
    inner = [node | around]

    [
      place
      | List.foldr(node.children, rest, fn child, rest ->
          if runs?(module, child, node), do: own_flow(module, {child, inner}, rest), else: rest
        end)
    ]
  end

  defp runs?(_module, %Node{kind: :defmodule}, _parent), do: false
  defp runs?(_module, %Node{kind: :call, value: "quote"}, _parent), do: false
  defp runs?(module, %Node{kind: :fn}, parent), do: runs_at_once?(module, parent)
  defp runs?(_module, %Node{}, _parent), do: true

  defp runs_at_once?(module, %Node{kind: :call} = call) do
    name = SourceModule.full_name(module, call)

    name in @run_at_once or
      case Names.split(name) do
        {holder, function} when holder in ["Enum", "Stream"] -> Names.function?(function)
        {"ExUnit." <> part, function} -> Names.word?(part) and function in @captures
        _other -> false
      end
  end

  defp runs_at_once?(_module, %Node{}), do: false

  defp calls_itself?({_module, %{body: nil}}), do: false

  defp calls_itself?({_module, %{name: name, body: body}}),
    do: Node.any?(body, &Node.call?(&1, [name]))

  # The `Enum` or `Stream` call whose function holds this place, up to the test.
  defp enclosing_loop({_node, []}), do: nil

  defp enclosing_loop({node, [parent | around]}) do
    cond do
      Node.call?(parent, Tests.macros()) -> nil
      node.kind == :fn and loop?(parent) -> parent
      true -> enclosing_loop({parent, around})
    end
  end

  # `Enum.each` goes through a list to its end. The others can stop.
  defp loop?(%Node{kind: :call, value: "Enum.each"}), do: false

  defp loop?(%Node{kind: kind, value: value}),
    do: kind == :call and String.starts_with?(value, ["Enum.", "Stream."])

  defp asks_for_process?(module, code),
    do: Node.any?(code, &(SourceModule.find_name(module, &1, @process_state) != nil))

  # Does any test code start, message or wait for a process?
  defp works_with_processes?(workspace) do
    Enum.any?(Workspace.test_modules(workspace), fn module ->
      Enum.any?(module.code, fn {node, _around} ->
        node.kind == :call and process_work?(SourceModule.full_name(module, node))
      end)
    end)
  end

  defp process_work?(name) do
    name in @process_calls or
      case Names.split(name) do
        {module, function} when module in @process_modules -> Names.function?(function)
        _other -> false
      end
  end
end
