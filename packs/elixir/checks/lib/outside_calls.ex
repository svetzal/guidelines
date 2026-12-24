defmodule Adherence.OutsideCalls do
  @moduledoc """
  Does the code reach other systems over HTTP through a gateway of its own?

  A gateway is a module with a `@behaviour`, with callbacks, or with an adapter that it
  uses. A test can put another module in its place.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Layers, Names, Node, Repositories, SourceModule, Verdict}
  alias Adherence.{Workspace}

  # The functions of a client that send something.
  @sends ~w(delete get head options patch post put request)
  @clients (for client <- ~w(HTTPoison Req Tesla), name <- @sends, bang <- ["", "!"] do
              "#{client}.#{name}#{bang}"
            end) ++
             ~w(
               ExAws.request ExAws.request! ExAws.stream! Finch.async_request Finch.request
               Finch.request! Finch.stream Finch.stream_while Mint.HTTP.connect
               Req.run Req.run! :gun.open :hackney.request :httpc.request
             )

  @impl true
  def check(workspace, _config) do
    wanted = Names.wanted(@clients)
    data = Repositories.wanted(Repositories.names(workspace), Repositories.data_functions())

    calls =
      for module <- Workspace.running_modules(workspace),
          {%Node{kind: :call} = node, _around} <- module.code,
          name = SourceModule.find_name(module, node, wanted),
          do: {role(module, data), %{where: SourceModule.where(module, node), call: name}}

    if calls == [],
      do:
        Verdict.not_applicable(%{requests: 0}, ["no code sends a request with a client for HTTP"]),
      else: judge(calls)
  end

  defp judge(calls) do
    of = fn wanted -> for {^wanted, one} <- calls, do: one end

    Judgement.of(
      %{
        requests: length(calls),
        in_a_gateway: length(of.(:gateway)),
        in_the_web_layer: of.(:web),
        beside_the_database: of.(:data),
        without_a_behaviour: of.(:plain)
      },
      [
        {of.(:web), "request(s) to another system are sent by the web layer itself"},
        {of.(:data),
         "request(s) to another system are sent by a module that also asks the database, and that has no behaviour"}
      ],
      "neither the web layer nor a module that asks the database sends a request to another system itself",
      "A check does not see each way out, such as a file store, a mail server or a package that sends requests.",
      [
        {of.(:plain), "request(s) to another system are in a module without a behaviour",
         "Look whether a test can put something else in its place."}
      ]
    )
  end

  defp role(module, data) do
    cond do
      Enum.any?(module.code, fn {node, _around} -> contract?(node) end) -> :gateway
      Enum.any?(module.used, &String.ends_with?(&1, "Adapter")) -> :gateway
      Layers.web?(module) -> :web
      asks?(module, data) and not calls_itself?(module) -> :data
      true -> :plain
    end
  end

  defp contract?(%Node{kind: :define, value: value}), do: value == "behaviour"
  defp contract?(%Node{kind: :other, value: value}), do: value == "@callback"
  defp contract?(%Node{}), do: false

  # A test of the running release asks its own address.
  defp calls_itself?(module) do
    Enum.any?(module.code, fn {node, _around} ->
      node.kind == :string and node.value =~ ~r/127\.0\.0\.1|localhost/
    end)
  end

  defp asks?(module, data),
    do: Enum.any?(module.code, fn {node, _} -> Repositories.asked(module, node, data) != nil end)
end
