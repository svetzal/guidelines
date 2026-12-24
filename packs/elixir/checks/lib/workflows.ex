defmodule Adherence.Workflows do
  @moduledoc """
  What a workflow of GitHub Actions starts, and what becomes of it when that fails.

  A workflow has jobs, and a job has its `steps` in order. A step is `{:run, ..}` with a
  script or `{:uses, ..}` with an action. Everything has the `effect` of its failure on the
  gate, without what starts the workflow, which `started` says.
  """

  alias Adherence.{Effect, Yaml}

  @changes ~w(merge_group pull_request pull_request_target push release)

  @bash %{stops_at_failure?: true, stops_in_pipes?: true}
  @sh %{stops_at_failure?: true, stops_in_pipes?: false}

  @doc """
  `{:ok, %{started: started, jobs: jobs}}` or `:error`.

  `started` is `:stops` when a change starts it, `:schedule` when only the clock or a person
  does, and `{:maybe, why}` or `{:ignored, why}`.
  """
  def read(text) do
    with {:ok, document} <- Yaml.parse(text),
         on when on != nil <- Yaml.at(document, "on"),
         {:map, _line, jobs} <- Yaml.at(document, "jobs") do
      common = common(document)
      {:ok, %{started: started(on), jobs: Enum.flat_map(jobs, &job(&1, common))}}
    else
      _no_workflow -> :error
    end
  end

  @doc "The steps of the `action.yml` of an action, or `:error` when it is a program."
  def read_action(text) do
    with {:ok, document} <- Yaml.parse(text),
         runs = Yaml.at(document, "runs"),
         "composite" <- Yaml.text_at(runs, "using") do
      {:ok, steps(runs, %{common(document) | shell: nil})}
    else
      _no_steps -> :error
    end
  end

  defp common(node) do
    defaults = Yaml.at(Yaml.at(node, "defaults"), "run")

    %{
      folder: Yaml.text_at(defaults, "working-directory"),
      shell: Yaml.text_at(defaults, "shell"),
      env: env(node)
    }
  end

  defp env(node) do
    for {name, {:text, _line, text}} <- Yaml.entries(Yaml.at(node, "env")),
        into: %{},
        do: {name, text}
  end

  defp job({name, node}, common) do
    own = common(node)

    common = %{
      folder: own.folder || common.folder,
      shell: own.shell || common.shell,
      env: Map.merge(common.env, own.env)
    }

    container = Yaml.at(node, "container")

    if off?(node) do
      []
    else
      [
        %{
          name: name,
          line: line(node),
          effect: effect(node),
          uses: Yaml.text_at(node, "uses"),
          container: Yaml.text_at(node, "container") || Yaml.text_at(container, "image"),
          windows?: node |> Yaml.at("runs-on") |> Yaml.texts() |> Enum.any?(&(&1 =~ "windows")),
          matrix: Yaml.at(Yaml.at(node, "strategy"), "matrix"),
          env: common.env,
          steps: steps(node, common)
        }
      ]
    end
  end

  defp steps(node, common) do
    for step <- Yaml.items(Yaml.at(node, "steps")), not off?(step), found = step(step, common) do
      found
    end
  end

  defp step(step, common) do
    case {Yaml.at(step, "run"), Yaml.at(step, "uses")} do
      {{:text, line, text}, _uses} ->
        {:run,
         %{
           text: text,
           line: line,
           folder: Yaml.text_at(step, "working-directory") || common.folder || "",
           shell: shell(Yaml.text_at(step, "shell") || common.shell),
           effect: effect(step),
           env: Map.merge(common.env, env(step))
         }}

      {_run, {:text, line, name}} ->
        inputs =
          for {name, {:text, _, text}} <- Yaml.entries(Yaml.at(step, "with")),
              into: %{},
              do: {name, text}

        {:uses, %{name: name, line: line, inputs: inputs, effect: effect(step)}}

      _neither ->
        nil
    end
  end

  # nil for a shell that a check cannot read, such as `pwsh`.
  defp shell(name) when name in [nil, "sh"], do: @sh
  defp shell("bash"), do: @bash
  defp shell(_name), do: nil

  defp line({_kind, line, _value}), do: line

  defp started(on) do
    events =
      case on do
        {:map, _line, entries} -> Enum.map(entries, &elem(&1, 0))
        other -> Yaml.texts(other)
      end

    cond do
      Enum.any?(events, &(&1 in @changes)) -> :stops
      "schedule" in events -> :schedule
      events == ["workflow_dispatch"] -> {:ignored, "its workflow starts only by hand"}
      true -> {:maybe, "another workflow or event starts it"}
    end
  end

  # What a job or a step says about when it runs, and about its failure.
  defp effect(node) do
    condition = condition(node)

    goes_on =
      case Yaml.text_at(node, "continue-on-error") do
        "true" -> {:ignored, "`continue-on-error` hides its failure"}
        text when text in [nil, "false"] -> :stops
        _condition -> {:maybe, "`continue-on-error` has a condition"}
      end

    always? = condition in [nil, "true", "always()", "success()", "!cancelled()", "! cancelled()"]
    Effect.both(goes_on, if(always?, do: :stops, else: {:maybe, "it runs only if #{condition}"}))
  end

  defp off?(node), do: condition(node) == "false"

  defp condition(node) do
    with text when text != nil <- Yaml.text_at(node, "if"),
         do: text |> String.replace(~r/\A\$\{\{(.*)\}\}\z/s, "\\1") |> String.trim()
  end

  @doc """
  The texts that an input of an action can be, or `:unknown`: the text itself, or what
  `matrix.name` or `env.name` stand for.
  """
  def possible(text, job) do
    case Regex.run(~r/\A\$\{\{\s*(matrix|env)\.([\w.-]+)\s*\}\}\z/, text) do
      nil ->
        if text =~ "${{", do: :unknown, else: [text]

      [_all, "env", name] ->
        if job.env[name], do: possible(job.env[name], %{job | env: %{}}), else: :unknown

      [_all, "matrix", path] ->
        in_matrix(job.matrix, String.split(path, "."))
    end
  end

  # The values of `matrix.<key>.<key>`, from the lists of the matrix and from `include`.
  defp in_matrix(matrix, [key | keys]) do
    lists = Yaml.items(Yaml.at(matrix, key))
    included = for item <- Yaml.items(Yaml.at(matrix, "include")), at = Yaml.at(item, key), do: at

    values =
      for value <- lists ++ included do
        case Enum.reduce(keys, value, &Yaml.at(&2, &1)) do
          {:text, _line, text} -> text
          _other -> nil
        end
      end

    if values == [] or nil in values or Enum.any?(values, &(&1 =~ "${{")),
      do: :unknown,
      else: Enum.uniq(values)
  end
end
