defmodule Adherence.Commands do
  @moduledoc """
  What the words of a command start, behind the programs that only start another one.

  It is one of these:

    * `{:mix, arguments}`
    * `{:tool, words}`: any other program that only does its own work
    * `{:shell, script}`
    * `{:file, path, arguments}`: a script of the repository
    * `{:package_script, name, folder}`: a script of a `package.json`
    * `{:image, dockerfile, folder}`: `docker build`
    * `:unknown`: something that runs what a check cannot look into
  """

  # Programs that run what their own files say.
  @task_runners ~w(
    act bake bazel dagger earthly earth gradle gradlew grunt gulp invoke just lefthook lerna make
    moon nox nx overcommit parallel pre-commit rake task tox turbo watchexec xargs
  )
  @shells ~w(bash sh zsh dash ash)
  @interpreters ~w(node bun deno tsx ts-node ruby perl php elixir escript)
  @managers ~w(npm pnpm yarn bun)

  # They start what follows `--`, or `-c`.
  @environments ~w(asdf devbox devenv direnv guix mise nix nix-shell rtx)

  @doc "Reads the words of a command, and the environment that they set."
  def read(words, env \\ %{}) do
    {words, env} = without_starters(words, env)
    {program(words), env}
  end

  defp without_starters([first | rest] = words, env) do
    cond do
      first =~ ~r/\A\w+=/ ->
        [name, value] = String.split(first, "=", parts: 2)
        without_starters(rest, Map.put(env, name, value))

      first in ~w(command env exec nice nohup sudo time xvfb-run) ->
        without_starters(Enum.drop_while(rest, &option?/1), env)

      first == "timeout" ->
        without_starters(rest |> Enum.drop_while(&option?/1) |> Enum.drop(1), env)

      first in @environments ->
        case Enum.split_while(rest, &(&1 not in ["--", "-c", "--command", "--run"])) do
          {_own, [_mark | [_ | _] = started]} -> without_starters(started, env)
          {_own, _nothing} -> {words, env}
        end

      true ->
        {words, env}
    end
  end

  defp without_starters([], env), do: {[], env}

  defp option?(word), do: String.starts_with?(word, "-")

  defp program([]), do: {:tool, []}

  defp program([first | rest] = words) do
    name = Path.basename(first)

    cond do
      name == "mix" -> {:mix, rest}
      name in ["elixir", "iex"] and match?(["-S", "mix" | _], rest) -> {:mix, Enum.drop(rest, 2)}
      name in @shells -> of_shell(rest)
      # Such as `/etc/os-release`, which only sets variables.
      first in ["source", "."] and match?(["/" <> _ | _], rest) -> {:tool, words}
      first in ["source", "."] -> {:file, List.first(rest) || "", Enum.drop(rest, 1)}
      first == "eval" or name in @task_runners -> :unknown
      name in ["docker", "podman", "docker-compose"] -> of_docker(rest)
      name in @managers -> of_manager(name, rest)
      name in @interpreters or name =~ ~r/\Apython[\d.]*\z/ -> of_interpreter(words)
      name == "uv" and "run" in rest -> of_uv(rest)
      name == "cargo" and List.first(rest) in ~w(run make xtask) -> :unknown
      first =~ ~r/\A\$(?!\{\{)/ -> :unknown
      installed?(first) -> {:tool, words}
      String.contains?(first, "/") or name =~ ~r/\.(?:sh|bash)\z/ -> {:file, first, rest}
      true -> {:tool, words}
    end
  end

  # A program of the system, or one that a build made.
  defp installed?(word), do: word =~ ~r/\A\// or word =~ ~r/(?:\A|\/)(?:_build|target|\.bin)\//

  defp of_shell(rest) do
    case Enum.split_while(rest, &option?/1) do
      {options, [script | arguments]} ->
        if Enum.any?(options, &(&1 =~ ~r/\A-[a-z]*c\z/)),
          do: {:shell, script},
          else: {:file, script, arguments}

      # What it reads from a pipe. That is how tools are installed.
      {_options, []} ->
        {:tool, ["sh"]}
    end
  end

  defp of_docker(rest) do
    rest = Enum.drop_while(rest, &(&1 in ["buildx", "image"]))

    cond do
      List.first(rest) == "build" -> image(tl(rest))
      List.first(rest) in ~w(run exec compose up) -> :unknown
      true -> {:tool, ["docker" | rest]}
    end
  end

  defp image(rest) do
    file = value(rest, ["-f", "--file"])
    folder = List.last(rest) || "."
    {:image, file || Path.join(folder, "Dockerfile"), folder}
  end

  @doc "The value of an option: `--level=high` or `--level high`, or nil."
  def value(words, names) do
    words
    |> Enum.with_index()
    |> Enum.find_value(fn {word, at} ->
      cond do
        word in names -> Enum.at(words, at + 1) || ""
        name = Enum.find(names, &String.starts_with?(word, &1 <> "=")) -> after_name(word, name)
        true -> nil
      end
    end)
  end

  defp after_name(word, name), do: String.replace_prefix(word, name <> "=", "")

  defp of_manager(name, rest) do
    folder = value(rest, ["--prefix", "--cwd", "-C", "--dir"]) || ""

    case Enum.reject(rest, &option?/1) do
      ["run", script | _] ->
        {:package_script, script, folder}

      [short | _] when short in ["test", "start"] and name != "bun" ->
        {:package_script, short, folder}

      _own ->
        {:tool, [name | rest]}
    end
  end

  # A program that is given a file runs it, and one that is told what to do does not.
  defp of_interpreter([_name | rest] = words) do
    told? =
      Enum.any?(
        rest,
        &(&1 =~ ~r/\A(?:-[mceprv]|--eval|--version|--check|--test|--short-version)\z/)
      )

    # `python3 -` runs the text after it, which can start the gates.
    piped? = rest == [] or "-" in rest

    if told? or (not piped? and Enum.all?(rest, &option?/1)), do: {:tool, words}, else: :unknown
  end

  defp of_uv(rest) do
    started = rest |> Enum.drop_while(&(&1 != "run")) |> tl() |> Enum.drop_while(&option?/1)
    if started == [], do: :unknown, else: started |> read() |> elem(0)
  end
end
