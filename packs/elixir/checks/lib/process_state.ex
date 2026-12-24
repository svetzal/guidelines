defmodule Adherence.ProcessState do
  @moduledoc "Does the running system keep data in the process dictionary?"

  @behaviour Adherence.Runner

  alias Adherence.{Comments, Judgement, Names, Node, Place, SourceModule, Verdict, Workspace}

  @puts Names.wanted(~w(:erlang.put Process.put))
  @reads Names.wanted(~w(:erlang.erase :erlang.get Process.delete Process.get Process.get_keys))

  @impl true
  def check(workspace, _config) do
    modules = Workspace.running_modules(workspace)
    calls = calls(modules, @puts)

    # `:"$callers"` and `:"$ancestors"` are the keys of OTP and of Elixir itself.
    {frameworks, own} = Enum.split_with(calls, &String.starts_with?(key(&1), "$"))
    {explained, plain} = Enum.split_with(own, &explained?/1)
    [explained, plain] = for calls <- [explained, plain], do: Enum.map(calls, &finding/1)
    reads = for {module, node} <- calls(modules, @reads), do: SourceModule.where(module, node)

    if modules == [],
      do: Verdict.not_applicable(%{modules: 0}, ["the project has no running system"]),
      else: judge(length(modules), plain, explained, length(frameworks), length(reads))
  end

  defp judge(modules, plain, explained, frameworks, reads) do
    Judgement.of(
      %{
        modules: modules,
        values_put: plain,
        values_put_with_a_comment: explained,
        values_put_under_a_key_of_otp: frameworks,
        reads: reads
      },
      [{plain, "call(s) put a value in the process dictionary"}],
      "no code of the #{modules} module(s) puts a value of its own in the process dictionary without a word about it",
      "Tests and mix tasks are not looked at.",
      [
        {explained, "call(s) put a value in the process dictionary, with a comment beside them",
         "Look whether the comment names a framework that asks for it."}
      ]
    )
  end

  defp calls(modules, wanted) do
    for module <- modules,
        {%Node{kind: :call} = node, _around} = place <- module.code,
        SourceModule.find_name(module, node, wanted) != nil,
        not Place.inside?(place, ["quote"]),
        do: {module, node}
  end

  defp finding({module, node} = call),
    do: %{where: SourceModule.where(module, node), key: key(call)}

  defp key({_module, %Node{children: [%Node{value: "" <> key} | _]}}), do: key
  defp key(_call), do: "?"

  defp explained?({module, node}),
    do: module.file.source |> Comments.read() |> Comments.around(node.line) != []
end
