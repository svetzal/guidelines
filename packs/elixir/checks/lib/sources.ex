defmodule Adherence.Sources do
  @moduledoc "Where values from outside come into the code of a project."

  alias Adherence.{Names, Node, SourceModule}
  alias Adherence.Origin.Outside

  # `{callback, parameters} => the ones that a client fills in`, by what the module uses.
  @callbacks [
    {"Phoenix.LiveView",
     %{{"handle_event", 3} => [0, 1], {"handle_params", 3} => [0, 1], {"mount", 3} => [0]}},
    {"Phoenix.LiveComponent", %{{"handle_event", 3} => [0, 1]}},
    {"Phoenix.Channel", %{{"handle_in", 3} => [0, 1], {"join", 3} => [0, 1]}},
    {"Phoenix.Socket", %{{"connect", 2} => [0], {"connect", 3} => [0]}}
  ]

  @request_fields ~w(
    body_params cookies params path_info path_params query_params query_string req_cookies
    req_headers request_path
  )

  @decoders ~w(
    :json.decode JSON.decode JSON.decode! Jason.decode Jason.decode! Poison.decode
    Poison.decode!
  )

  @file_reads ~w(File.read File.read! File.stream! IO.gets IO.read IO.stream)

  @request_reads Names.wanted(~w(Plug.Conn.get_req_header Plug.Conn.read_body))

  @http_clients ~w(Finch HTTPoison Req Tesla :hackney :httpc)

  @doc "What the parameters of a function hold when a framework calls it."
  def parameters(module, function) do
    from_client = if function.kind == "def", do: from_client(module, function), else: %{}

    for {_param, index} <- Enum.with_index(function.params),
        do: Map.get(from_client, index, :unknown)
  end

  # `%{position => origin}`
  defp from_client(module, %{name: name, params: params, place: {node, _around}}) do
    count = length(params)
    where = SourceModule.where(module, node)

    positions =
      for {used, callbacks} <- @callbacks,
          SourceModule.uses?(module, [used]),
          position <- Map.get(callbacks, {name, count}, []),
          do: position

    callback = Map.new(positions, &{&1, outside("the parameters of #{name}", where)})

    if count == 2 and SourceModule.uses?(module, ["Phoenix.Controller"]) and
         params |> hd() |> Node.any?(&the_request?/1),
       do: Map.put(callback, 1, outside("the parameters of the request", where)),
       else: callback
  end

  defp the_request?(%Node{kind: :var, value: name}), do: String.trim_leading(name, "_") == "conn"
  defp the_request?(%Node{value: value}), do: value == "Plug.Conn"

  @doc "What this call reads that somebody else wrote, or nil. `name` is its full name."
  def read_by(module, node, name, given) do
    fixed? = match?([:fixed | _], given)

    source =
      cond do
        name in @decoders -> if not fixed?, do: "decoded JSON"
        name in @file_reads -> if not fixed?, do: "a file"
        SourceModule.find_name(module, node, @request_reads) != nil -> "the request"
        Names.root(name) in @http_clients -> "an HTTP response"
        true -> nil
      end

    source && outside(source, SourceModule.where(module, node))
  end

  @doc "What `conn.params` and its like hold, or nil for any other field."
  def request_field(module, %Node{children: [receiver | _]} = node, field) do
    if field in @request_fields and conn?(receiver),
      do: outside("conn.#{field}", SourceModule.where(module, node))
  end

  @doc "What a pattern such as `%Plug.Conn{params: params}` takes out of a request, or nil."
  def matched_field(%Node{value: field, line: line}) when field in @request_fields,
    do: %Outside{source: "the #{field} of a request, line #{line}"}

  def matched_field(%Node{}), do: nil

  @doc "Is it the variable `conn`?"
  def conn?(%Node{kind: kind, value: value}), do: kind == :var and value == "conn"

  defp outside(source, where), do: %Outside{source: "#{source} at #{where}"}
end
