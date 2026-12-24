defmodule Adherence.UploadTypes do
  @moduledoc """
  Does the server look at what a file is, or believe what the browser says of it?

  `client_type` in LiveView and `content_type` in `Plug.Upload` are words of the client.
  The `accept` of `allow_upload/3` compares them and the extension of the name.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Names, Node, SourceModule, Verdict, Workspace}

  # Packages that read the first bytes of a file, or open it as what it should be.
  @readers ~w(
    :epdf :zip ExImageInfo ExMarcel FileInfo FileType GenMagic Image Infer MagicNumber Majic
    Mogrify Thumbnex Vix Xlsxir
  )
  @commands ~w(convert file ffmpeg ffprobe identify magick pdfinfo pdftotext)
  @compares ~w(== != === !== in =~ String.starts_with? String.contains? Enum.member?)

  @impl true
  def check(workspace, _config) do
    modules = Workspace.running_modules(workspace)

    uploads =
      for module <- modules,
          {%Node{} = node, _around} <- module.code,
          upload?(node),
          do: %{where: SourceModule.where(module, node)}

    if uploads == [],
      do: Verdict.not_applicable(%{uploads: 0}, ["no code takes a file from a client"]),
      else: judge(modules, uploads)
  end

  defp upload?(%Node{kind: :call, value: "allow_upload", children: children}),
    do: length(children) > 2

  defp upload?(%Node{kind: kind, value: "Plug.Upload"}), do: kind in [:struct, :module]
  defp upload?(%Node{}), do: false

  defp judge(modules, uploads) do
    looks =
      for module <- modules,
          {node, _around} <- module.code,
          looks?(node),
          do: %{where: SourceModule.where(module, node)}

    believed =
      for module <- modules,
          function <- SourceModule.functions_in_order(module),
          node <- believed(function),
          do: %{where: SourceModule.where(module, node)}

    signals = %{
      uploads: length(uploads),
      decisions_on_what_the_client_says: believed,
      looks_at_the_contents: looks
    }

    believed = Enum.uniq_by(believed, & &1.where)

    Judgement.of(
      signals,
      [
        {if(looks == [], do: believed, else: []),
         "decision(s) about a file rest on the type that the client names, and no code looks at what is in one"}
      ],
      "no decision here visibly rests on the type that a client names alone",
      "A check cannot tell whether the look at the contents comes before the file is stored or used.",
      [
        {if(looks == [], do: uploads, else: []),
         "place(s) take a file, and no code that reads its first bytes is visible",
         "Look whether a file of another kind can do harm there. The `accept` of LiveView checks what the browser says."},
        {if(looks == [], do: [], else: believed),
         "decision(s) use the type that the client names, next to a look at the contents",
         "Look whether the contents decide in the end."}
      ]
    )
  end

  defp looks?(%Node{kind: kind, value: value} = node) when kind in [:call, :capture] do
    (Names.root(value) || value) in @readers or
      (value == "System.cmd" and
         match?(
           [%Node{kind: :string, value: command} | _] when command in @commands,
           node.children
         ))
  end

  # `<<0xFF, 0xD8, _::binary>>`, `"%PDF" <> _`
  defp looks?(%Node{kind: :text, children: [first | _]}), do: first.kind == :number

  defp looks?(%Node{kind: :string, value: value}),
    do: String.starts_with?(value, ["%PDF-", "GIF8", "RIFF", "\u0089PNG", "\u00FF\u00D8"])

  defp looks?(%Node{}), do: false

  # The nodes that compare the type, or take it apart, in a function that has a file.
  defp believed(%{body: nil}), do: []

  defp believed(%{params: params, body: body}) do
    nodes = Enum.flat_map(params, &Node.walk/1) ++ Node.walk(body)

    if Enum.any?(nodes, &says_type?(&1, nodes)) do
      for %Node{kind: :call} = node <- nodes,
          compared = compared(node),
          Enum.any?(compared, &the_type?(&1, nodes)),
          do: node
    else
      []
    end
  end

  defp compared(%Node{value: "case", children: [subject | _]}), do: [subject]
  defp compared(%Node{value: value, children: children}) when value in @compares, do: children
  defp compared(%Node{}), do: nil

  # The type itself, or what a function such as `String.downcase/1` makes of it.
  defp the_type?(%Node{kind: :call, children: [first | _]} = node, nodes),
    do: says_type?(node, nodes) or the_type?(first, nodes)

  defp the_type?(%Node{}, _nodes), do: false

  defp says_type?(%Node{kind: :call, value: ".client_type"}, _nodes), do: true

  defp says_type?(%Node{kind: :call, value: ".content_type", children: [holder | _]}, nodes),
    do: holder.kind == :var and Enum.any?(nodes, &path_of?(&1, holder.value))

  defp says_type?(%Node{}, _nodes), do: false

  # Is there a `path` or a `Plug.Upload` with the same name? Other things have a type too.
  defp path_of?(%Node{kind: :struct, value: "Plug.Upload"}, _name), do: true

  defp path_of?(%Node{kind: :call, value: ".path", children: [%Node{value: value} | _]}, name),
    do: value == name

  defp path_of?(%Node{}, _name), do: false
end
