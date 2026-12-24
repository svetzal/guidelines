defmodule Adherence.TermDecoders do
  @moduledoc """
  Is data from outside the project decoded as Erlang terms?

  `:erlang.binary_to_term` makes functions and atoms of what it reads. With `[:safe]` it
  makes no new atoms, and a function in the data is still one that the code can call.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Names, Node, Sinks, SourceModule, Workspace}

  @names Names.wanted(~w(:erlang.binary_to_term :erlang.binary_to_existing_term))

  @impl true
  def check(workspace, _config) do
    safe =
      for module <- workspace.modules,
          Workspace.running?(module),
          {node, _around} <- module.code,
          decodes?(module, node) and safe?(node),
          do: %{where: SourceModule.where(module, node)}

    Sinks.check(workspace, &data_argument/2, %{
      name: "term_decoders",
      do: "decode Erlang terms",
      fault: "decode data from outside the project as Erlang terms",
      doubt: "call(s) decode Erlang terms whose origin the code does not show",
      ask:
        "Look whether somebody else can write them, and use `Plug.Crypto.non_executable_binary_to_term/2` or a format such as JSON when they can.",
      # A project keeps its own terms in files, such as a cache.
      own?: &String.starts_with?(&1, "a file"),
      questions: [
        {safe, "call(s) decode terms with `:safe`, which lets functions through",
         "Look whether somebody else can write what they decode."}
      ]
    })
  end

  defp data_argument(module, node), do: if(decodes?(module, node) and not safe?(node), do: 0)

  defp decodes?(module, node), do: SourceModule.find_name(module, node, @names) != nil

  defp safe?(%Node{children: [_data, options]}),
    do: Node.any?(options, &Node.atom?(&1, ["safe"]))

  defp safe?(%Node{}), do: false
end
