defmodule Adherence.TailwindSources do
  @moduledoc """
  Does Tailwind 4 find the classes that a Phoenix project uses?

  `phx.new` writes `@import "tailwindcss" source(none)` and one `@source` for each folder
  with classes.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Css, Paths, SourceFiles, Verdict}

  @old_settings ~w(tailwind.config.js tailwind.config.ts tailwind.config.cjs tailwind.config.mjs)

  @impl true
  def check(workspace, _config) do
    root = workspace.root

    imports =
      for file <- Css.files(root), found <- Css.matches(file, import_of_4()), do: {file, found}

    if imports == [],
      do:
        Verdict.not_applicable(%{style_sheets_with_tailwind_4: []}, [
          "no style sheet has the import of Tailwind 4"
        ]),
      else: judge(root, imports)
  end

  defp import_of_4, do: ~r/@import\s+["']tailwindcss["']([^;]*)/

  defp judge(root, imports) do
    looked = Enum.map(imports, &look(root, &1))
    faults = Enum.flat_map(looked, & &1.faults) ++ old_settings(root, imports)
    asked = Enum.flat_map(looked, & &1.asked)

    signals = %{
      style_sheets_with_tailwind_4: for({_file, {place, _}} <- imports, do: place),
      sources: Enum.flat_map(looked, & &1.sources)
    }

    if faults == [] do
      Verdict.no_fault(
        signals,
        "the @source directives name folders that are there, and cover each folder of the web layer that has templates",
        "Only a build shows whether the style sheet has the classes that the templates use.",
        [
          {asked,
           "import(s) of Tailwind 4 leave out `source(none)`, so it looks for classes in every file from where the build starts",
           "Look whether that is wanted."}
        ]
      )
    else
      Verdict.refuted(signals, Enum.map(faults, &elem(&1, 0)), Enum.map(faults, &elem(&1, 1)))
    end
  end

  defp look(root, {file, {place, [rest]}}) do
    folder = Paths.folder(file.path)

    sources =
      for {at, [negated, path]} <- Css.matches(file, ~r/@source\s+(not\s+)?["']([^"']+)["']/),
          negated == "",
          do: %{where: at.where, path: path, folder: Paths.join(folder, fixed_part(path))}

    base = Regex.run(~r/source\(\s*["']([^"']+)["']\s*\)/, rest, capture: :all_but_first)
    base = if base, do: [Paths.join(folder, hd(base))], else: []
    covered = base ++ for(%{folder: path} <- sources, path != nil, do: path)
    none? = rest =~ ~r/source\(\s*none\s*\)/

    gone =
      for %{folder: path} = source <- sources,
          path != nil and own?(path) and not File.exists?(Path.join(root, path)),
          do: {"#{source.where} names #{source.path}, which is not there", %{where: source.where}}

    settings =
      for {at, [path]} <- Css.matches(file, ~r/@config\s+["']([^"']+)["']/),
          do: {"#{at.where} takes its settings from #{path}, as Tailwind 3 did", at}

    without =
      if none? and sources == [],
        do: [{"#{place.where} finds no classes: it has `source(none)` and no `@source`", place}],
        else: []

    missed =
      if (none? and sources != []) or base != [],
        do:
          for(
            web <- web_folders(root, file.project),
            not Enum.any?(covered, &(Paths.inside?(web, &1) or Paths.inside?(&1, web))),
            do: {"#{place.where} has no `@source` for the templates in #{web}", place}
          ),
        else: []

    %{
      faults: gone ++ settings ++ without ++ missed,
      asked: if(none? or base != [], do: [], else: [place]),
      sources: Enum.map(sources, &Map.take(&1, [:where, :path]))
    }
  end

  # `../../lib/shop_web` for `../../lib/shop_web/**/*.heex`.
  defp fixed_part(path) do
    parts = path |> String.split("/") |> Enum.take_while(&(not (&1 =~ ~r/[*{(\[]/)))
    if parts == [], do: ".", else: Enum.join(parts, "/")
  end

  # What a package manager puts there is not in a clone.
  defp own?(path), do: not (path =~ ~r/(?:\A|\/)(?:_build|deps|node_modules)(?:\/|\z)/)

  # `lib/shop_web`, and `apps/shop_web/lib/shop_web` in an umbrella.
  defp web_folders(root, project) do
    for file <- SourceFiles.find(root, [".heex"]),
        Css.project(file) == project,
        [folder] <- [Regex.run(~r/\A(?:.*\/)?lib\/\w+_web(?=\/)/, file.path)],
        uniq: true,
        do: folder
  end

  defp old_settings(root, imports) do
    for project <- imports |> Enum.map(fn {file, _found} -> file.project end) |> Enum.uniq(),
        name <- @old_settings,
        path <- [Path.join(project, name), Path.join([project, "assets", name])],
        File.regular?(Path.join(root, path)),
        do:
          {"#{path} has settings of Tailwind 3 next to the style sheet of Tailwind 4",
           %{where: path}}
  end
end
