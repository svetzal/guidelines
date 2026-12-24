defmodule Adherence.PltCache do
  @moduledoc """
  Does the CI that runs Dialyzer keep the PLT of the project between runs?

  The intent asks for four things that files say in full: the PLT is in `priv/plts`, the
  job has a cache for that folder, the key of the cache changes with the dependencies, and
  git leaves the folder alone.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Gates, GateVerdict, GitIgnore, MixFile, Node, Repository, Verdict}

  @folder "priv/plts"

  @impl true
  def check(workspace, _config) do
    gates = Gates.read(workspace)

    runs =
      Enum.filter(
        gates.runs,
        &(&1.task == "dialyzer" and &1.job != nil and GateVerdict.of_project?(gates, &1))
      )

    jobs = for job <- gates.jobs, run = Enum.find(runs, &(&1.job == job.id)), do: {job, run}
    signals = %{jobs_with_dialyzer: for({job, _run} <- jobs, do: "#{job.path}:#{job.line}")}

    if jobs == [] do
      Verdict.not_applicable(signals, [
        "no job of a workflow that this check can follow runs `mix dialyzer`"
      ])
    else
      judge(gates, jobs, signals)
    end
  end

  defp judge(gates, jobs, signals) do
    found =
      [place(gates.mix_file), ignored(gates)] ++
        Enum.map(jobs, fn {job, run} -> cached(gates, job, run) end)

    faults = for {:fault, text, place} <- found, do: {text, place}
    doubts = for {:doubt, text, place} <- found, do: {text, place}

    cond do
      faults != [] ->
        places = for {_text, place} <- faults, place != nil, do: place
        places = if places == [], do: [%{where: "mix.exs"}], else: places
        Verdict.refuted(signals, Enum.map(faults, &elem(&1, 0)), Enum.uniq(places))

      doubts != [] ->
        places = for {_text, place} <- doubts, do: place || %{where: "mix.exs"}
        texts = Enum.map(doubts, &elem(&1, 0))

        Verdict.no_fault(
          signals,
          Enum.join(texts, "; "),
          "The rest of what the intent asks is there.",
          [
            {places, "setting(s) of the PLT or its cache are worked out",
             "Look whether they keep #{@folder}."}
          ]
        )

      true ->
        Verdict.held(signals, [
          "the PLT is in #{@folder}, git leaves that out, and each job that runs `mix dialyzer` has a cache for it with a key from `mix.lock`"
        ])
    end
  end

  defp place(nil), do: {:doubt, "mix.exs cannot be read", nil}

  defp place(file) do
    file = %{file | path: "mix.exs"}
    entries = MixFile.entries(file, MixFile.value(file, "dialyzer"))

    settings =
      for key <- ~w(plt_file plt_local_path), node = MixFile.value(file, entries, key), do: node

    at = %{
      where: Enum.find_value(~w(plt_file plt_local_path dialyzer), "mix.exs", &key_line(file, &1))
    }

    texts = for node <- settings, %Node{kind: :string, value: text} <- Node.walk(node), do: text

    cond do
      Enum.any?(texts, &String.starts_with?(&1, @folder)) ->
        :found

      settings == [] ->
        {:fault,
         "mix.exs sets no place for the PLT of the project, so Dialyxir puts it in `_build` and not in #{@folder}",
         at}

      texts == [] or Enum.any?(settings, &worked_out?/1) ->
        {:doubt, "mix.exs works out where the PLT is", at}

      true ->
        {:fault,
         "mix.exs puts the PLT of the project in #{inspect(hd(texts))} and not in #{@folder}", at}
    end
  end

  defp worked_out?(node), do: Node.any?(node, &(&1.kind in [:call, :text, :attribute]))

  defp key_line(file, key) do
    where = MixFile.where(file, key)
    if where != file.path, do: where
  end

  defp ignored(gates) do
    if GitIgnore.ignored?(
         gates.repository,
         Repository.in_project(gates.repository, "#{@folder}/project.plt")
       ),
       do: :found,
       else:
         {:fault, "no .gitignore leaves #{@folder} out",
          if(
            File.regular?(
              Path.join([gates.repository.root, gates.repository.project, ".gitignore"])
            ),
            do: %{where: ".gitignore"}
          )}
  end

  defp cached(gates, job, run) do
    caches = Enum.filter(job.uses, &(&1.name =~ ~r/\bcache(?:\/restore)?@/))
    with_folder = Enum.filter(caches, &holds_folder?(gates, &1.inputs["path"] || "", run.folder))
    keys = Enum.map(with_folder, &(&1.inputs["key"] || ""))
    place = &List.first(GateVerdict.places(gates, [%{source: %{path: &1.path, line: &1.line}}]))

    cond do
      with_folder == [] and Enum.any?(caches, &((&1.inputs["path"] || "") =~ "${{")) ->
        {:doubt, "the job #{job.name} works out what it keeps in a cache", place.(hd(caches))}

      with_folder == [] ->
        {:fault,
         "the job #{job.name} in #{job.path} runs `mix dialyzer` and has no cache for #{@folder}",
         place.(%{path: run.source.path, line: run.source.line})}

      Enum.any?(keys, &(&1 =~ ~r/hashFiles\([^)]*mix\.lock/)) ->
        :found

      Enum.any?(keys, &(&1 =~ ~r/\$\{\{\s*(?:steps|needs|env|inputs)\./ or &1 =~ "hashFiles")) ->
        {:doubt, "the job #{job.name} works out the key of its cache", place.(hd(with_folder))}

      true ->
        {:fault, "the key of the cache in #{job.path} does not change with `mix.lock`",
         place.(hd(with_folder))}
    end
  end

  # The paths of a cache start at the root of the repository.
  defp holds_folder?(gates, paths, _folder) do
    wanted = Repository.in_project(gates.repository, @folder)

    paths
    |> String.split(~r/\s+/, trim: true)
    |> Enum.any?(fn path ->
      path = path |> String.trim_leading("./") |> String.replace(~r/\/?\*.*\z|\/\z/, "")

      path != "" and
        (Adherence.Paths.inside?(wanted, path) or String.starts_with?(path, wanted <> "/") or
           path == "**/" <> @folder)
    end)
  end
end
