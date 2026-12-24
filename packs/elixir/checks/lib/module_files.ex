defmodule Adherence.ModuleFiles do
  @moduledoc "Can a reader tell from the name of a module which file it is in?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Verdict, Workspace}

  @impl true
  def check(workspace, _config) do
    # The compiler of protocol buffers names its files itself.
    files =
      for {path, [first | _] = modules} <-
            workspace |> Workspace.running_modules() |> Enum.group_by(& &1.file.path),
          hd(first.file.parts) == "lib" and not String.ends_with?(path, ".pb.ex"),
          do: {path, Enum.map(modules, & &1.name)}

    files = Enum.sort(files)

    if files == [],
      do: Verdict.not_applicable(%{files: 0}, ["there is no module in `lib`"]),
      else: judge(files)
  end

  defp judge(files) do
    lost = for {path, names} <- files, not named?(path, names), do: %{where: path, modules: names}

    several =
      for {path, names} <- files,
          named?(path, names),
          strangers = strangers(path, names),
          strangers != [],
          do: %{where: path, modules: strangers}

    Judgement.of(
      %{files: length(files), files_with_another_name: lost, files_with_other_modules: several},
      [{lost, "file(s) have a name that none of their modules has"}],
      "each of the #{length(files)} file(s) in `lib` has the name of a module in it",
      "A check cannot tell whether a helper belongs beside the module that uses it.",
      [
        {several, "file(s) also have a module that is not named under the main one",
         "Look whether it deserves a file of its own."}
      ]
    )
  end

  # `ShopWeb.API.Orders` is in `shop_web/api/orders.ex`. How words are joined does not matter.
  defp named?(path, names) do
    file = path |> Path.basename() |> Path.rootname() |> plain()
    Enum.any?(names, &(plain(last(&1)) == file or String.ends_with?(plain(&1), file)))
  end

  defp strangers(path, names) do
    file = path |> Path.basename() |> Path.rootname() |> plain()
    main = Enum.find(names, hd(names), &(plain(last(&1)) == file))
    Enum.reject(names, &(&1 == main or String.starts_with?(&1, main <> ".")))
  end

  defp last(name), do: name |> String.split(".") |> List.last()
  defp plain(name), do: name |> String.replace(["_", ".", "-"], "") |> String.downcase()
end
