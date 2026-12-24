defmodule Adherence.Gates do
  @moduledoc """
  What the gates of a project run: the commands in `.hone-gates.json` and in the workflows
  of GitHub, and what those start. That can be an alias in `mix.exs`, a shell script, an
  action or a workflow of the same repository, a script of a `package.json`, or a
  `Dockerfile`. What a check cannot follow is listed too, because nobody can tell from here
  what is in it.
  """

  alias __MODULE__
  alias Adherence.{Commands, Effect, Json, MixFile, Paths, Repository, Shell, Workflows}

  defmodule Run do
    @moduledoc """
    A command that a gate runs.

    `task` is the name of a Mix task, or nil for another program, and `arguments` are its
    arguments. `folder` is from the root of the repository, or nil when a script works it
    out. `effect` says what becomes of its failure, and `started` what starts the gate.
    `shown` is the command as the gate has it, and what that comes down to. `job` is the
    job of a workflow, or nil.
    """
    @enforce_keys ~w(task arguments env folder effect started source shown job)a
    defstruct @enforce_keys
  end

  # `runs`, and `obstacles`: `%{source: source, what: text, folder: folder}`. `jobs` are the
  # jobs of the workflows with the actions that they use.
  @enforce_keys [:repository, :mix_file, :tasks]
  defstruct @enforce_keys ++ [runs: [], obstacles: [], jobs: []]

  # An action with one of these words in its name can be what an intent asks for.
  @may_check ~w(
    audit check checks codecov coverage coveralls credo dependency-review dialyzer format lint
    linter osv osv-scanner quality scan scanner security snyk sobelow test tests trivy
  )

  # The most scripts, aliases and actions that start each other.
  @deepest 12

  @doc "Reads the gates of a workspace."
  def read(workspace) do
    repository = Repository.find(workspace.root)
    path = Repository.in_project(repository, "mix.exs")
    text = Repository.read(repository, path)

    gates = %Gates{
      repository: repository,
      mix_file: text && MixFile.read(text, path),
      tasks: own_tasks(workspace)
    }

    others = for path <- repository.other_gate_files, do: obstacle(path, nil, path, nil)
    gates = Enum.reduce(repository.gate_files, gates, &read_file/2)
    about? = &(&1.folder == nil or about?(repository, &1.folder))

    %{
      gates
      | runs: Enum.reverse(gates.runs),
        jobs: Enum.reverse(gates.jobs),
        obstacles: others ++ (gates.obstacles |> Enum.reverse() |> Enum.filter(about?))
    }
  end

  # The names of the Mix tasks that the project itself has.
  defp own_tasks(workspace) do
    for %{name: "Mix.Tasks." <> name} <- workspace.modules, into: MapSet.new() do
      name |> String.split(".") |> Enum.map_join(".", &Macro.underscore/1)
    end
  end

  # Can a command in this folder be about the project? It is in it, or above it.
  defp about?(%Repository{project: project}, folder),
    do: Paths.inside?(folder, project) or Paths.inside?(project, folder)

  defp obstacle(path, line, what, folder),
    do: %{source: %{path: path, line: line}, what: what, folder: folder, job: nil}

  defp block(gates, context, what) do
    found = %{
      source: context.source,
      what: what,
      folder: context.folder,
      job: context.job
    }

    %{gates | obstacles: [found | gates.obstacles]}
  end

  # ---- The files with gates --------------------------------------------------

  defp read_file(path, gates) do
    text = Repository.read(gates.repository, path) || ""
    context = context(path)

    if Repository.hone?(path) do
      case Json.decode(text) do
        {:ok, %{"gates" => commands}} when is_list(commands) ->
          hone(commands, text, context, gates)

        _unreadable ->
          block(gates, context, path)
      end
    else
      case Workflows.read(text) do
        {:ok, workflow} -> workflow(workflow, context, gates)
        :error -> block(gates, context, path)
      end
    end
  end

  # `trail` has the command of the gate, and what is between it and what runs. `seen` are
  # the scripts and aliases that started this one.
  defp context(path) do
    %{
      source: %{path: path, line: nil},
      folder: Paths.folder(path),
      effect: :stops,
      started: :stops,
      shell: Shell.plain(),
      env: %{},
      job: nil,
      trail: [],
      seen: []
    }
  end

  defp hone(commands, text, context, gates) do
    commands
    |> Enum.filter(&(is_map(&1) and is_binary(&1["command"])))
    |> Enum.reduce({gates, 0}, fn gate, {gates, from} ->
      {line, from} = line_of(text, gate["command"], from)
      optional? = gate["required"] == false
      effect = if optional?, do: {:ignored, "the gate is not required"}, else: :stops
      context = %{context | effect: effect, source: %{context.source | line: line}}
      {script(gate["command"], context, gates), from}
    end)
    |> elem(0)
  end

  defp line_of(text, command, from) do
    written = command |> Json.encode() |> IO.iodata_to_binary()

    case :binary.match(text, written, scope: {from, byte_size(text) - from}) do
      {at, length} -> {newlines(binary_part(text, 0, at)) + 1, at + length}
      :nomatch -> {nil, from}
    end
  end

  defp newlines(text), do: length(:binary.matches(text, "\n"))

  # A workflow runs in the folder that has `.github`.
  defp workflow(workflow, context, gates) do
    root =
      context.source.path |> Paths.folder() |> Path.join("../..") |> then(&Paths.join("", &1))

    context = %{context | folder: root, started: workflow.started}
    Enum.reduce(workflow.jobs, gates, &job(&1, context, &2))
  end

  defp job(job, context, gates) do
    path = context.source.path
    effect = Effect.both(context.effect, job.effect)
    id = "#{path} #{job.name}"
    context = %{context | effect: effect, source: %{path: path, line: job.line}}
    gates = if job.uses, do: called_workflow(job.uses, context, gates), else: gates

    own =
      job
      |> Map.take([:name, :line, :container, :matrix, :env])
      |> Map.merge(%{id: id, path: path, uses: [], started: context.started, effect: effect})

    # Code that is checked out in a folder of its own is somewhere else.
    elsewhere? =
      Enum.any?(job.steps, fn
        {:uses, %{name: "actions/checkout@" <> _, inputs: %{"path" => _} = inputs}} ->
          not is_map_key(inputs, "repository")

        _other ->
          false
      end)

    folder = if elsewhere?, do: nil, else: context.folder
    context = Map.merge(context, %{folder: folder, job: id, windows?: job.windows?})
    Enum.reduce(job.steps, %{gates | jobs: [own | gates.jobs]}, &step(&1, context, &2))
  end

  defp called_workflow(name, context, gates) do
    with "./" <> path <- name,
         false <- path in context.seen,
         text when text != nil <- Repository.read(gates.repository, path),
         {:ok, workflow} <- Workflows.read(text) do
      inside = %{context | source: %{path: path, line: nil}, seen: [path | context.seen]}
      Enum.reduce(workflow.jobs, gates, &job(&1, %{inside | folder: context.folder}, &2))
    else
      _elsewhere -> block(gates, %{context | folder: nil}, "the workflow #{name}")
    end
  end

  defp step({:run, step}, context, gates) do
    # The shell of Windows goes on after a command that fails.
    windows = if context.windows?, do: {:maybe, "on Windows it runs in PowerShell"}, else: :stops
    effect = Effect.both(Effect.both(context.effect, step.effect), windows)

    context = %{
      context
      | source: %{context.source | line: step.line},
        folder: Paths.join(context.folder, step.folder),
        effect: effect,
        env: Map.merge(context.env, step.env)
    }

    if step.shell,
      do: script(step.text, %{context | shell: step.shell}, gates),
      else: block(gates, context, "a script for another shell")
  end

  defp step({:uses, step}, context, gates) do
    effect = Effect.both(context.effect, step.effect)
    context = %{context | source: %{context.source | line: step.line}, effect: effect}
    used = Map.merge(step, %{effect: effect, path: context.source.path})

    gates =
      update_in(gates.jobs, fn [job | jobs] -> [%{job | uses: job.uses ++ [used]} | jobs] end)

    cond do
      String.starts_with?(step.name, "./") -> action(step.name, context, gates)
      step.name =~ ~r/\Adocker\/build-push-action@/ -> image(step.inputs, context, gates)
      may_check?(step.name) -> block(gates, %{context | folder: nil}, "the action #{step.name}")
      true -> gates
    end
  end

  defp may_check?(name) do
    name = name |> String.replace(~r/@.*\z/, "") |> String.replace("_", "-")
    Enum.any?(@may_check, &(name =~ ~r/\b#{&1}\b/))
  end

  defp action(name, context, gates) do
    path = Paths.join("", name)
    names = for file <- ["action.yml", "action.yaml"], path, do: Path.join(path, file)
    text = Enum.find_value(names, &Repository.read(gates.repository, &1))

    with false <- path in context.seen or text == nil,
         {:ok, steps} <- Workflows.read_action(text) do
      context = %{context | seen: [path | context.seen]}
      # A reader looks at the step that uses the action first.
      Enum.reduce(steps, gates, &step(at_line(&1, context), context, &2))
    else
      _program -> block(gates, context, "the action #{name}")
    end
  end

  defp at_line({kind, step}, context), do: {kind, %{step | line: context.source.line}}

  defp image(inputs, context, gates) do
    folder = if inputs["context"] in [nil, "."], do: "", else: inputs["context"]
    dockerfile(inputs["file"] || Path.join(folder, "Dockerfile"), folder, context, gates)
  end

  # ---- Commands --------------------------------------------------------------

  defp script(text, context, gates) do
    case Shell.commands(text, context.folder, context.shell) do
      {:ok, commands} -> Enum.reduce(commands, gates, &command(&1, context, &2))
      :error -> block(gates, context, shown(context, first_line(text)))
    end
  end

  defp first_line(text), do: text |> String.split("\n") |> hd()

  defp command(command, context, gates) do
    text = Enum.join(command.words, " ")
    at_gate? = context.trail == []
    line = context.source.line
    line = if at_gate? and line, do: line + command.line, else: line

    context = %{
      context
      | source: %{context.source | line: line},
        folder: context.folder && command.folder,
        effect: Effect.both(context.effect, command.effect),
        env: Map.merge(context.env, command.env),
        trail:
          if(same_command?(context.trail, text), do: context.trail, else: context.trail ++ [text])
    }

    {program, env} = Commands.read(command.words, context.env)

    if length(context.trail) > @deepest,
      do: block(gates, context, shown(context)),
      else: start(program, command.words, %{context | env: env}, gates)
  end

  defp start({:mix, arguments}, _words, context, gates), do: mix(arguments, context, gates)
  defp start({:tool, words}, _words, context, gates), do: run(nil, words, context, gates)

  defp start({:shell, text}, _words, context, gates),
    do: script(text, %{context | shell: Shell.plain()}, gates)

  defp start({:file, path, arguments}, words, context, gates) do
    path = Paths.join(context.folder, path)
    text = path && Repository.read(gates.repository, path)

    if text != nil and path not in context.seen and shell_script?(path, text) do
      inside = %{context | shell: Shell.plain(), seen: [path | context.seen]}

      text =
        String.replace(text, ~r/"?\$\{?@\}?"?/, fn _ ->
          Enum.map_join(arguments, " ", &quoted/1)
        end)

      script(text, inside, gates)
    else
      unknown(words, context, gates)
    end
  end

  defp start({:package_script, name, folder}, words, context, gates) do
    path = context.folder |> Paths.join(folder) |> Paths.join("package.json")

    with text when text != nil <- path && Repository.read(gates.repository, path),
         {:ok, %{"scripts" => %{^name => script}}} when is_binary(script) <- Json.decode(text),
         false <- {path, name} in context.seen do
      inside = %{context | folder: Paths.folder(path), seen: [{path, name} | context.seen]}
      script(script, %{inside | shell: Shell.plain()}, gates)
    else
      _no_script -> unknown(words, context, gates)
    end
  end

  defp start({:image, file, folder}, _words, context, gates),
    do: dockerfile(file, folder, context, gates)

  defp start(:unknown, words, context, gates), do: unknown(words, context, gates)

  # Another program starts what follows, so nobody can tell from here how that ends.
  defp unknown(words, context, gates) do
    gates = block(gates, context, shown(context))

    case Enum.drop_while(words, &(Path.basename(&1) != "mix")) do
      ["mix" | [_ | _] = arguments] ->
        why = {:maybe, "`#{hd(words)}` starts it, which a check cannot look into"}
        mix(arguments, %{context | effect: Effect.both(context.effect, why)}, gates)

      _no_mix ->
        gates
    end
  end

  defp shell_script?(path, text) do
    text =~ ~r/\A#!.*\b(?:ba|da|z)?sh\b/ or
      (path =~ ~r/\.(?:sh|bash)\z/ and not String.starts_with?(text, "#!"))
  end

  defp quoted(word), do: "'" <> String.replace(word, "'", "'\\''") <> "'"

  defp dockerfile(file, folder, context, gates) do
    path = Paths.join(context.folder, file)
    text = path && Repository.read(gates.repository, path)
    folder = Paths.join(context.folder, folder)

    if text == nil do
      block(gates, context, shown(context, "the image of #{file}"))
    else
      trail = if context.trail == [], do: ["the image of #{path}"], else: context.trail
      # An image has a toolchain of its own, and not that of the job.
      inside = %{context | folder: folder, trail: trail, shell: Shell.plain(), job: nil}

      text
      |> String.replace(~r/^\s*#.*\n/m, "")
      |> String.replace(~r/\\\r?\n/, " ")
      |> String.split("\n")
      |> Enum.reduce({gates, inside}, &instruction/2)
      |> elem(0)
    end
  end

  defp instruction(line, {gates, context}) do
    case Regex.run(~r/\A\s*(RUN|ENV)\s+(.*)\z/i, line, capture: :all_but_first) do
      [kind, text] when kind in ["RUN", "run"] ->
        {script(String.replace(text, ~r/\A(?:--\w+=\S+\s+)+/, ""), context, gates), context}

      [_env, text] ->
        pairs = Regex.scan(~r/(\w+)[= ]"?([^"\s]*)"?/, text, capture: :all_but_first)
        env = for [name, value] <- pairs, into: context.env, do: {name, value}
        {gates, %{context | env: env}}

      nil ->
        {gates, context}
    end
  end

  # ---- Mix -------------------------------------------------------------------

  defp mix(["do" | arguments], context, gates) do
    arguments
    |> Enum.flat_map(fn word ->
      if String.ends_with?(word, ","), do: [String.trim_trailing(word, ","), "+"], else: [word]
    end)
    |> Enum.chunk_by(&(&1 == "+"))
    |> Enum.reject(&(&1 == ["+"]))
    |> Enum.reduce(gates, &mix(&1, context, &2))
  end

  defp mix([], _context, gates), do: gates

  defp mix(["cmd" | arguments], context, gates) do
    folder = Commands.value(arguments, ["--cd"])

    context =
      if folder, do: %{context | folder: Paths.join(context.folder, folder)}, else: context

    case without_options(arguments, ["--app", "--cd"]) do
      [] ->
        gates

      # One word is a whole command, and more words are the command and its arguments.
      [text] ->
        script(text, %{context | shell: Shell.plain()}, gates)

      started ->
        {program, env} = Commands.read(started, context.env)
        start(program, started, %{context | env: env}, gates)
    end
  end

  defp mix(["run" | arguments], context, gates) do
    evaluates? = Enum.any?(arguments, &(&1 in ["-e", "--eval"]))
    file? = without_options(arguments, ["-r", "--require", "-e", "--eval"]) != []
    if file? and not evaluates?, do: block(gates, context, shown(context)), else: gates
  end

  defp mix([task | arguments], context, gates) do
    file = mix_file(context.folder, gates)
    # What a task that others start runs in was settled when the first one started.
    set = file && (context.env["MIX_ENV"] || file.envs[task])
    env = if set, do: Map.put(context.env, "MIX_ENV", set), else: context.env
    context = %{context | env: env}
    alias = {file && file.path, task}

    case if(file && alias not in context.seen, do: MixFile.alias_steps(file, task)) do
      nil ->
        if task in gates.tasks or task in ["check", "ci"],
          do: block(gates, context, shown(context)),
          else: run(task, arguments, context, gates)

      steps ->
        context = %{
          context
          | env: Map.put_new(env, "MIX_ENV", own_env(task)),
            seen: [alias | context.seen]
        }

        last = length(steps) - 1

        steps
        |> Enum.with_index()
        |> Enum.reduce(gates, fn {step, at}, gates ->
          follow_step(step, if(at == last, do: arguments, else: []), context, gates)
        end)
    end
  end

  defp follow_step(:unknown, _arguments, context, gates),
    do: block(gates, context, "a function in #{shown(context)}")

  defp follow_step(step, arguments, context, gates) do
    words = OptionParser.split(step) ++ arguments
    text = Enum.join(["mix" | words], " ")
    same? = same_command?(context.trail, text)
    context = if same?, do: context, else: %{context | trail: context.trail ++ [text]}
    mix(words, context, gates)
  end

  @doc "The environment that a task runs in when nothing says so."
  def own_env(task), do: if(task in ["test", "test.coverage"], do: "test", else: "dev")

  defp mix_file(nil, gates), do: gates.mix_file

  defp mix_file(folder, %Gates{repository: repository} = gates) do
    path = Paths.join(folder, "mix.exs")

    cond do
      folder == repository.project -> gates.mix_file
      text = path && Repository.read(repository, path) -> MixFile.read(text, path)
      true -> nil
    end
  end

  @doc "The arguments that are no options, and no value of one of these options."
  def without_options([], _with_value), do: []

  def without_options([word | rest], with_value) do
    cond do
      word in with_value -> without_options(Enum.drop(rest, 1), with_value)
      String.starts_with?(word, "-") -> without_options(rest, with_value)
      true -> [word | without_options(rest, with_value)]
    end
  end

  defp run(task, arguments, context, gates) do
    run = %Run{
      task: task,
      arguments: arguments,
      env: context.env,
      folder: context.folder,
      effect: context.effect,
      started: context.started,
      source: context.source,
      shown: shown(context),
      job: context.job
    }

    %{gates | runs: [run | gates.runs]}
  end

  # `mix test --cover` adds nothing to `MIX_ENV=test mix test --cover`.
  defp same_command?([], _text), do: false
  defp same_command?(trail, text), do: trail |> List.last() |> String.ends_with?(text)

  # The command of the gate, and what that comes down to.
  defp shown(%{trail: [first | rest]}) do
    case List.last(rest) do
      nil -> "`#{first}`"
      ^first -> "`#{first}`"
      last -> "`#{first}`, which runs `#{last}`"
    end
  end

  defp shown(%{trail: []}, text), do: "`#{text}`"
  defp shown(context, _text), do: shown(context)
end
