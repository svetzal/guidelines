defmodule Adherence.TestProcesses do
  @moduledoc """
  Does ExUnit own the processes that tests start?

  A process that a test starts with `start_link` is linked to the test. It gets its exit
  signal when the test ends, and nothing waits until it is gone.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Names, Judgement, Node, Place, SourceModule, Tests, Verdict, Workspace}

  @starts ~w(
    Agent.start Agent.start_link DynamicSupervisor.start_link GenServer.start
    GenServer.start_link Registry.start_link Supervisor.start_link Task.Supervisor.start_link
    :gen_server.start :gen_server.start_link :gen_statem.start :gen_statem.start_link
  )
  @wanted Names.wanted(@starts)
  @supervised ~w(
    start_supervised start_supervised! start_link_supervised start_link_supervised!
    ExUnit.Callbacks.start_supervised ExUnit.Callbacks.start_supervised!
  )
  @blocks ["setup", "setup_all", "describe"] ++ Tests.macros()
  @servers ~w(Agent DynamicSupervisor GenServer GenStateMachine Supervisor)

  @impl true
  def check(workspace, _config) do
    modules = Workspace.test_modules(workspace)

    supervised =
      for module <- modules,
          {node, _around} <- module.code,
          Node.call?(node, @supervised),
          do: node

    started =
      for module <- modules,
          {%Node{kind: :call} = node, _around} = place <- module.code,
          starts?(workspace, module, node),
          not Place.inside?(place, ["quote"]),
          not serves_a_supervisor?(place),
          not starts_itself?(module, place),
          do: {role(place), finding(module, node)}

    if started == [] and supervised == [],
      do: Verdict.not_applicable(%{processes: 0}, ["no test visibly starts a process"]),
      else: judge(started, length(supervised))
  end

  defp judge(started, supervised) do
    of = fn wanted -> for {^wanted, one} <- started, do: one end

    Judgement.of(
      %{
        started_under_supervision: supervised,
        started_by_hand: of.(:by_hand),
        starts_that_are_the_subject: of.(:subject)
      },
      [{of.(:by_hand), "call(s) in tests start a process that ExUnit does not own"}],
      "no test visibly starts a process by hand beside the #{supervised} that ExUnit owns",
      "Only runs in random order show whether a process or a name stays behind.",
      [
        {of.(:subject), "call(s) start a process by hand in a test of its start or its end",
         "Look whether `start_supervised` can do it."}
      ]
    )
  end

  defp finding(module, node), do: %{where: SourceModule.where(module, node), call: node.value}

  defp starts?(workspace, module, node) do
    SourceModule.find_name(module, node, @wanted) != nil or
      own_server?(workspace, SourceModule.full_name(module, node))
  end

  # `Shop.Basket.start_link(..)`, when that module is a process of the project.
  defp own_server?(workspace, name) do
    with {holder, "start_link"} when holder != "" <- Names.split(name),
         %SourceModule{} = owner <- workspace.by_name[holder] do
      SourceModule.uses?(owner, @servers)
    else
      _other -> false
    end
  end

  # Inside `start_link` or `init` of a helper, a supervisor or the process itself calls it.
  defp serves_a_supervisor?({_node, around}) do
    Enum.any?(around, fn
      %Node{kind: :call, value: "def", children: [head | _]} ->
        Node.any?(head, &(&1.value in ["start_link", "init", "start"]))

      %Node{} ->
        false
    end)
  end

  # A stand-in that is a process, and the function of its own that starts it: what is tested
  # calls that.
  defp starts_itself?(module, place) do
    SourceModule.uses?(module, @servers) and
      Place.enclosing(place, SourceModule.definitions()) != nil
  end

  # A test of how a process starts, fails or ends has to do that itself.
  defp role(place) do
    test = Place.enclosing(place, @blocks) || Place.enclosing(place, SourceModule.definitions())

    cond do
      fails?(place) -> :subject
      test != nil and Node.any?(test, &about_the_process?/1) -> :subject
      names_the_start?(place) -> :subject
      true -> :by_hand
    end
  end

  defp about_the_process?(node) do
    (node.kind == :atom and node.value == "trap_exit") or
      Node.call?(node, ~w(Process.exit Process.monitor)) or
      (node.kind == :call and Node.base_name(node) == "stop")
  end

  # `describe "start_link/1"`
  defp names_the_start?({_node, around}) do
    Enum.any?(around, fn node ->
      Node.call?(node, @blocks) and
        match?([%Node{kind: :string} | _], node.children) and
        hd(node.children).value =~ "start_link"
    end)
  end

  # `assert {:error, _} = start_link(..)`
  defp fails?({_node, around}) do
    case Enum.find(around, &Node.call?(&1, ["=", "==", "assert_raise", "catch_exit"])) do
      %Node{value: value, children: [left | _]} when value in ["=", "=="] ->
        Node.any?(left, &Node.atom?(&1, ["error", "ignore"]))

      %Node{} ->
        true

      nil ->
        false
    end
  end
end
