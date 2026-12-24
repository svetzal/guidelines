defmodule Adherence.DatePackages do
  @moduledoc "Is there a package that does what `Date`, `Time`, `DateTime` and `Calendar` do?"

  @behaviour Adherence.Runner

  alias Adherence.{Comments, Documents, MixFile, Verdict}

  # They do what the standard library does now.
  @replaced ~w(calecto calendar chronos good_times timex timex_ecto)

  # They read dates that people write, which the standard library does not.
  @parsers ~w(date_time_parser datix)

  @impl true
  def check(workspace, _config) do
    files = MixFile.all(workspace.root)

    deps =
      for {path, file} <- files,
          dep <- MixFile.deps(file),
          do: {dep.name, %{where: "#{path}:#{dep.line}", dependency: dep.name}, path, dep.line}

    if files == [],
      do: Verdict.not_applicable(%{}, ["there is no mix.exs that can be read"]),
      else: judge(workspace.root, deps)
  end

  defp judge(root, deps) do
    replaced = for {name, place, path, line} <- deps, name in @replaced, do: {place, path, line}
    parsers = for {name, place, _path, _line} <- deps, name in @parsers, do: place
    {reasoned, bare} = Enum.split_with(replaced, &reason?(root, &1))
    [reasoned, bare] = for group <- [reasoned, bare], do: Enum.map(group, &elem(&1, 0))

    signals = %{
      packages_for_dates: bare,
      packages_for_dates_that_the_project_writes_about: reasoned,
      packages_that_parse_dates: parsers
    }

    if bare == [] do
      Verdict.no_fault(
        signals,
        "mix.exs names no package for dates and times that nothing explains",
        "This check knows only the common packages for dates: #{Enum.join(@replaced ++ @parsers, ", ")}.",
        [
          {reasoned, "package(s) for dates have a comment or a document that names them",
           "Look whether it gives something to parse that the standard library cannot."},
          {parsers, "package(s) parse dates",
           "Look whether a document says what the standard library cannot parse."}
        ]
      )
    else
      evidence =
        for %{where: where, dependency: name} <- bare,
            do:
              "#{where} depends on #{name}, which does what `Date`, `Time` and `DateTime` do, and nothing in the project says why"

      Verdict.refuted(signals, evidence, bare)
    end
  end

  defp reason?(root, {%{dependency: name}, path, line}) do
    comments = Comments.read(Path.join(root, path))
    Comments.around(comments, line) != [] or Documents.naming(root, ~r/\b#{name}\b/i) != []
  end
end
