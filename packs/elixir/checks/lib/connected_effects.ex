defmodule Adherence.ConnectedEffects do
  @moduledoc """
  Does a LiveView start its subscriptions, timers and messages only when it is connected?

  `mount/3` runs two times: for the first page over HTTP, and again on the socket. The
  process of the first page ends with the answer.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, Place, SourceModule, Verdict, Workspace}

  @timers ~w(
    Process.send_after :erlang.send_after :timer.send_after :timer.send_interval
    :timer.apply_interval
  )
  # Between a call and the function that holds it, code that runs later or elsewhere.
  @later ~w(assign_async start_async Task.start Task.async attach_hook)

  @impl true
  def check(workspace, _config) do
    starts =
      for module <- Workspace.running_modules(workspace),
          function <- starts(module),
          function.body != nil,
          do: {module, function}

    if starts == [] do
      Verdict.not_applicable(%{mounts: 0}, ["no LiveView has a `mount/3` or an `on_mount/4`"])
    else
      judge(length(starts), starts |> Enum.flat_map(&effects(workspace, &1)) |> Enum.uniq())
    end
  end

  defp starts(module) do
    mounts = if SourceModule.uses?(module, ["Phoenix.LiveView"]), do: 3, else: :none

    for function <- SourceModule.functions_in_order(module),
        {function.name, length(function.params)} in [{"mount", mounts}, {"on_mount", 4}],
        do: function
  end

  defp judge(mounts, effects) do
    Judgement.of(
      %{mounts: mounts, effects_without_a_connection: effects},
      [
        {effects,
         "subscription(s), timer(s) or message(s) start in a mount that does not ask `connected?` first"}
      ],
      "none of the #{mounts} mount(s) visibly starts a subscription, a timer or a message before the socket is connected",
      "A check cannot tell which loads are expensive enough to wait for the socket."
    )
  end

  # In the function itself, and in the functions that it calls.
  defp effects(workspace, {module, function}),
    do: effects(workspace, module, function, [function.id], 3)

  defp effects(workspace, module, function, seen, depth) do
    for {node, _around} = place <- Place.walk({function.body, [elem(function.place, 0)]}),
        node.kind == :call,
        runs_now?(place),
        one <- effect(module, node) ++ inside(workspace, module, node, seen, depth),
        do: one
  end

  defp inside(_workspace, _module, _node, _seen, 0), do: []

  defp inside(workspace, module, node, seen, depth) do
    for {owner, called} <-
          Workspace.functions_called(workspace, module, SourceModule.full_name(module, node)),
        called.id not in seen and called.body != nil,
        length(called.params) == length(node.children),
        one <- effects(workspace, owner, called, [called.id | seen], depth - 1),
        do: one
  end

  defp effect(module, node) do
    name = SourceModule.full_name(module, node)

    if subscribes?(name) or name in @timers or to_itself?(name, node),
      do: [%{where: SourceModule.where(module, node), call: node.value}],
      else: []
  end

  defp subscribes?(name),
    do: name == "Phoenix.PubSub.subscribe" or String.ends_with?(name, "Endpoint.subscribe")

  defp to_itself?(name, node) do
    name in ["send", "Process.send"] and
      match?([%Node{kind: :call, value: "self"} | _], node.children)
  end

  # Not under anything that asks about the connection, and not in code for later.
  defp runs_now?({node, around}), do: runs_now?(node, around)

  defp runs_now?(_node, []), do: true

  defp runs_now?(node, [parent | around]) do
    cond do
      Node.call?(parent, @later) -> false
      asks_before?(parent, node) -> false
      true -> runs_now?(parent, around)
    end
  end

  # `if connected?(socket), do: ..`, `connected?(socket) && ..`, `case connected?(socket)`,
  # or an earlier line that keeps the answer or asks and stops.
  defp asks_before?(%Node{children: children}, node) do
    children
    |> Enum.take_while(&(&1.id != node.id))
    |> Enum.any?(&asks?/1)
  end

  defp asks?(%Node{} = code),
    do: Node.any?(code, &(&1.kind in [:call, :var] and &1.value =~ "connected?"))
end
