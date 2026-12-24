defmodule Adherence.Shell do
  @moduledoc """
  Takes the script of a gate apart into commands, and says for each whether the script
  fails when the command does.

  It knows what gates are written in, and not all of a shell. A script that it cannot take
  apart is an error, so that a check can say it cannot tell.
  """

  alias Adherence.{Effect, Paths}

  # `stops_at_failure?` is as after `set -e`, and `stops_in_pipes?` as after
  # `set -o pipefail`.
  @plain %{stops_at_failure?: false, stops_in_pipes?: false}

  @doc "`sh -c`, which hone and Mix use."
  def plain, do: @plain

  @doc """
  `{:ok, commands}` or `:error`.

  A command has its `words`, its `line` in the script from 0, the `folder` it runs in or
  nil when the script works that out, its `effect`, and the `env` that the script has set
  before it, as far as that is a text.
  """
  def commands(script, folder, shell) do
    {list, rest} = script |> tokens() |> list(fn _token -> false end)
    if rest != [], do: throw(:unreadable)
    state = %{script: script, folder: folder, shell: shell, env: %{}, outer: :stops, found: []}
    {:ok, Enum.reverse(walk(list, state).found)}
  catch
    :unreadable -> :error
  end

  # ---- Words and marks -------------------------------------------------------
  #
  # `{:word, text, line, scripts}`, with the scripts in its `$( )`, or `{:mark, text}`. The
  # end of a line is the mark `;` too.

  defp tokens(script), do: tokens(script, 0, nil, [], [])

  # `redirect` is the `>` that waits for its file, and `endings` are those of the texts
  # that commands read, which start on the next line.
  defp tokens("", _line, nil, [], found), do: Enum.reverse(found)
  defp tokens("", _line, _redirect, _endings, _found), do: throw(:unreadable)

  defp tokens("\n" <> rest, line, redirect, endings, found) do
    {rest, line} = Enum.reduce(Enum.reverse(endings), {rest, line + 1}, &skip_text/2)
    tokens(rest, line, redirect, [], [{:mark, ";"} | found])
  end

  defp tokens(text, line, redirect, endings, found) do
    space = match(text, ~r/\A(?:(?:[ \t\r]|\\\r?\n)+|#[^\n]*)/)
    arrow = match(text, ~r/\A(?:&>>?|\d*(?:<<<|<<-?|<>|>>|>\||[<>]&?))/)
    mark = match(text, ~r/\A(?:&&|\|\||;;&?|;&|\|&|[;&|()])/)
    to_process? = String.starts_with?(after_part(text, arrow), "(")

    cond do
      space != "" ->
        tokens(after_part(text, space), line + newlines(space), redirect, endings, found)

      arrow != "" and not to_process? ->
        tokens(after_part(text, arrow), line, arrow, endings, found)

      arrow == "" and mark != "" ->
        tokens(after_part(text, mark), line, redirect, endings, [{:mark, mark} | found])

      true ->
        {raw, word, scripts} = word(after_part(text, arrow))
        rest = text |> after_part(arrow) |> after_part(raw)
        ending? = redirect in ["<<", "<<-"]
        endings = if ending?, do: [word | endings], else: endings
        kept? = redirect == nil or scripts != []
        token = {:word, word, line, scripts}
        found = if kept?, do: [token | found], else: found
        tokens(rest, line + newlines(raw), nil, endings, found)
    end
  end

  defp match(text, pattern) do
    case Regex.run(pattern, text) do
      [part | _] -> part
      nil -> ""
    end
  end

  defp after_part(text, part),
    do: binary_part(text, byte_size(part), byte_size(text) - byte_size(part))

  defp newlines(text), do: length(:binary.matches(text, "\n"))

  defp skip_text(ending, {text, line}) do
    lines = String.split(text, "\n")

    case Enum.find_index(lines, &(String.trim(&1) == ending)) do
      nil -> throw(:unreadable)
      at -> {"\n" <> (lines |> Enum.drop(at + 1) |> Enum.join("\n")), line + at}
    end
  end

  # One word: `{as it is written, without its quotes, the scripts in it}`.
  defp word(text), do: word(text, false, "", "", [])

  defp word(text, quoted?, raw, plain, scripts) do
    add = fn part, meant ->
      word(after_part(text, part), quoted?, raw <> part, plain <> meant, scripts)
    end

    list? = not quoted? and String.starts_with?(text, "(") and (raw == "" or ends_in_equals?(raw))

    cond do
      text == "" and quoted? ->
        throw(:unreadable)

      text == "" ->
        {raw, plain, Enum.reverse(scripts)}

      String.starts_with?(text, "\"") ->
        word(after_part(text, "\""), not quoted?, raw <> "\"", plain, scripts)

      String.starts_with?(text, ["`", "$("]) or list? ->
        inner = inner(text)
        sum? = String.starts_with?(inner, "$((")
        script = String.replace(inner, ~r/\A(?:\$?\(|`)|[)`]\z/, "")
        scripts = if sum? or (list? and raw != ""), do: scripts, else: [script | scripts]
        word(after_part(text, inner), quoted?, raw <> inner, plain <> inner, scripts)

      quoted? ->
        case match(text, ~r/\A(?:\$\{\{.*?\}\}|\\.|[^"\\`$]+|\$)/s) do
          "" -> throw(:unreadable)
          part -> add.(part, String.replace(part, ~r/\A\\(["\\$`\n])\z/, "\\1"))
        end

      true ->
        pattern =
          ~r/\A(?:\$\{\{.*?\}\}|\$\{[^}]*\}|\\.|'[^']*'|\$'(?:[^'\\]|\\.)*'|[^\s\\'"`$;&|()<>]+|\$(?![({]))/s

        case match(text, pattern) do
          "" when raw == "" -> throw(:unreadable)
          "" -> {raw, plain, Enum.reverse(scripts)}
          "'" <> _ = part -> add.(part, String.slice(part, 1..-2//1))
          "\\" <> char = part -> add.(part, String.replace(char, "\n", ""))
          part -> add.(part, part)
        end
    end
  end

  defp ends_in_equals?(raw), do: String.ends_with?(raw, "=")

  # `$( )` or a pair of backticks, with the pairs of brackets inside it.
  defp inner("`" <> rest) do
    case String.split(rest, "`", parts: 2) do
      [script, _rest] -> "`" <> script <> "`"
      [_open] -> throw(:unreadable)
    end
  end

  defp inner(text), do: inner(text, 0, "")

  defp inner(text, depth, taken) do
    case match(text, ~r/\A(?:'[^']*'|"(?:[^"\\]|\\.)*"|\\.|[()]|[^'"\\()]+)/s) do
      "" -> throw(:unreadable)
      ")" when depth == 1 -> taken <> ")"
      part -> inner(after_part(text, part), depth + step(part), taken <> part)
    end
  end

  defp step("("), do: 1
  defp step(")"), do: -1
  defp step(_part), do: 0

  # ---- Commands and lists ----------------------------------------------------
  #
  # A list has chains, `{pipes, marks, in the background?}`: pipes with `&&` or `||`
  # between them. A pipe has parts, and a part is one of these:
  #
  #   * `{:simple, words, scripts in them, line}`
  #   * `{:group, in a shell of its own?, list}`
  #   * `{:block, why, lists}`: whether it runs, or what its failure means, depends on
  #     something

  defp list(tokens, end?), do: list(tokens, end?, [])

  defp list([], _end?, chains), do: {Enum.reverse(chains), []}

  defp list([token | rest] = tokens, end?, chains) do
    cond do
      end?.(token) ->
        {Enum.reverse(chains), tokens}

      token == {:mark, ";"} ->
        list(rest, end?, chains)

      true ->
        {chain, rest} = chain(tokens)
        list(rest, end?, [chain | chains])
    end
  end

  defp chain(tokens) do
    {pipe, rest} = pipe(tokens)
    chain(rest, [pipe], [])
  end

  defp chain([{:mark, mark} | rest], pipes, marks) when mark in ["&&", "||"] do
    {pipe, rest} = rest |> skip_lines() |> pipe()
    chain(rest, [pipe | pipes], [mark | marks])
  end

  defp chain([{:mark, "&"} | rest], pipes, marks),
    do: {{Enum.reverse(pipes), Enum.reverse(marks), true}, rest}

  defp chain(rest, pipes, marks), do: {{Enum.reverse(pipes), Enum.reverse(marks), false}, rest}

  defp pipe(tokens) do
    case part(tokens) do
      {part, [{:mark, mark} | rest]} when mark in ["|", "|&"] ->
        {parts, rest} = rest |> skip_lines() |> pipe()
        {[part | parts], rest}

      {part, rest} ->
        {[part], rest}
    end
  end

  defp skip_lines(tokens), do: Enum.drop_while(tokens, &(&1 == {:mark, ";"}))

  defp only(part), do: [{[[part]], [], false}]

  defp part([{:mark, "("} | rest]) do
    {list, rest} = list(rest, &(&1 == {:mark, ")"}))
    {{:group, true, list}, expect(rest, &(&1 == {:mark, ")"}))}
  end

  defp part([{:word, "{", _, _} | rest]) do
    {list, rest} = list(rest, &word?(&1, ["}"]))
    {{:group, false, list}, expect(rest, &word?(&1, ["}"]))}
  end

  defp part([{:word, "!", _, _} | rest]) do
    {part, rest} = part(rest)
    {{:block, "it runs after `!`", [only(part)]}, rest}
  end

  defp part([{:word, "function", _, _}, {:word, _, _, _} | rest]), do: function(rest)
  defp part([{:word, _, _, _}, {:mark, "("}, {:mark, ")"} | rest]), do: function(rest)
  defp part([{:word, "if", _, _} | _] = tokens), do: branches(tokens, [])

  defp part([{:word, word, _, _} | rest]) when word in ["for", "select"] do
    rest = Enum.drop_while(rest, &(not word?(&1, ["do"])))
    loop(rest, [])
  end

  defp part([{:word, word, _, _} | rest]) when word in ["while", "until"] do
    {head, rest} = list(rest, &word?(&1, ["do"]))
    loop(rest, [head])
  end

  defp part([{:word, "case", _, _} | rest]) do
    rest = Enum.drop_while(rest, &(not word?(&1, ["in"])))
    cases(rest |> expect(&word?(&1, ["in"])) |> skip_lines(), [])
  end

  defp part([{:word, word, line, _} | _] = tokens) do
    if word in ~w(then do else elif fi done esac }), do: throw(:unreadable)
    simple(tokens, line, word == "[[", [], [])
  end

  defp part(_tokens), do: throw(:unreadable)

  defp word?({:word, text, _line, _scripts}, texts), do: text in texts
  defp word?(_token, _texts), do: false

  defp expect([token | rest], wanted?),
    do: if(wanted?.(token), do: rest, else: throw(:unreadable))

  defp expect([], _wanted?), do: throw(:unreadable)

  defp function(tokens) do
    marks = [{:mark, "("}, {:mark, ")"}, {:mark, ";"}]
    {part, rest} = tokens |> Enum.drop_while(&(&1 in marks)) |> part()
    {{:block, "it runs inside a function", [only(part)]}, rest}
  end

  defp branches([{:word, "fi", _, _} | rest], lists),
    do: {{:block, "it runs inside `if`", Enum.reverse(lists)}, rest}

  defp branches(tokens, lists) do
    rest = expect(tokens, &word?(&1, ~w(if then elif else)))
    {list, rest} = list(rest, &word?(&1, ~w(then elif else fi)))
    branches(rest, [list | lists])
  end

  defp loop(tokens, lists) do
    {body, rest} = tokens |> expect(&word?(&1, ["do"])) |> list(&word?(&1, ["done"]))
    {{:block, "it runs inside a loop", lists ++ [body]}, expect(rest, &word?(&1, ["done"]))}
  end

  defp cases([{:word, "esac", _, _} | rest], lists),
    do: {{:block, "it runs inside `case`", Enum.reverse(lists)}, rest}

  defp cases(tokens, lists) do
    rest = tokens |> Enum.drop_while(&(&1 != {:mark, ")"})) |> expect(&(&1 == {:mark, ")"}))
    ends = [{:mark, ";;"}, {:mark, ";&"}, {:mark, ";;&"}]
    {list, rest} = list(rest, &(&1 in ends or word?(&1, ["esac"])))
    rest = if word?(List.first(rest), ["esac"]), do: rest, else: Enum.drop(rest, 1)
    cases(skip_lines(rest), [list | lists])
  end

  # `[[ a && b ]]` has marks that are no marks.
  defp simple([{:word, "]]", _, _} | rest], line, true, words, scripts),
    do: simple(rest, line, false, ["]]" | words], scripts)

  defp simple([{:word, text, _, inner} | rest], line, open?, words, scripts),
    do: simple(rest, line, open?, [text | words], scripts ++ inner)

  defp simple([{:mark, text} | rest], line, true, words, scripts),
    do: simple(rest, line, true, [text | words], scripts)

  defp simple([], _line, true, _words, _scripts), do: throw(:unreadable)

  defp simple(rest, line, false, words, scripts),
    do: {{:simple, Enum.reverse(words), scripts, line}, rest}

  # ---- What becomes of a failure ---------------------------------------------

  defp walk(list, state) do
    last = length(list) - 1

    list
    |> Enum.with_index()
    |> Enum.reduce(state, fn {{pipes, _marks, _background?} = chain, index}, state ->
      pipes
      |> Enum.with_index()
      |> Enum.reduce(state, fn {pipe, place}, state ->
        in_chain = Effect.both(state.outer, in_chain(chain, place, index == last, state))
        walk_pipe(pipe, in_chain, state)
      end)
    end)
  end

  defp walk_pipe(pipe, effect, state) do
    last = length(pipe) - 1

    pipe
    |> Enum.with_index()
    |> Enum.reduce(state, fn {part, index}, state ->
      hidden? = index < last and not state.shell.stops_in_pipes?
      in_pipe = if hidden?, do: {:ignored, "the last command of the pipe decides"}, else: :stops
      walk_part(part, Effect.both(effect, in_pipe), state, last > 0)
    end)
  end

  defp in_chain({pipes, marks, background?}, place, last?, state) do
    rest = Enum.drop(pipes, place + 1)
    other = marks |> Enum.drop(place) |> Enum.zip(rest) |> List.keyfind("||", 0)

    cond do
      background? and state.script =~ ~r/(?:^|[\s;])wait\b/ ->
        {:maybe, "it runs in the background"}

      background? ->
        {:ignored, "it runs in the background"}

      other != nil ->
        other |> elem(1) |> before_other()

      last? or (state.shell.stops_at_failure? and rest == []) ->
        :stops

      state.script =~ ~r/\$\?|\$\{?PIPESTATUS/ ->
        {:maybe, "the script looks at `$?`"}

      true ->
        {:ignored, "another command after it decides whether the script passes"}
    end
  end

  # What follows `||` decides.
  defp before_other(pipe) do
    case ending(pipe) do
      :fails -> :stops
      :passes -> {:ignored, "what follows `||` hides its failure"}
      :unknown -> {:maybe, "another command follows `||`"}
    end
  end

  defp ending(pipe) do
    case List.last(pipe) do
      {:group, _own_shell?, [_ | _] = list} ->
        {pipes, _marks, _background?} = List.last(list)
        pipes |> List.last() |> ending()

      {:simple, [name | arguments], _scripts, _line} ->
        ending(name, List.first(arguments))

      _other ->
        :unknown
    end
  end

  defp ending("false", _argument), do: :fails
  defp ending(name, "0") when name in ["exit", "return"], do: :passes

  defp ending(name, argument) when name in ["exit", "return"],
    do: if(argument != nil and argument =~ ~r/\A[1-9]\d*\z/, do: :fails, else: :unknown)

  defp ending(name, _argument) when name in ["true", ":", "echo", "printf"], do: :passes
  defp ending(_name, _argument), do: :unknown

  defp walk_part({:simple, words, scripts, line}, effect, state, _piped?),
    do: walk_simple(words, scripts, line, effect, state)

  defp walk_part({:group, own_shell?, list}, effect, state, piped?) do
    inside = walk(list, %{state | outer: effect})

    if own_shell? or piped?,
      do: %{state | found: inside.found},
      else: %{inside | outer: state.outer}
  end

  defp walk_part({:block, why, lists}, _effect, state, _piped?) do
    Enum.reduce(lists, state, fn list, state ->
      inside = walk(list, %{state | outer: Effect.both(state.outer, {:maybe, why})})
      folder = if inside.folder == state.folder, do: state.folder
      %{state | found: inside.found, folder: folder}
    end)
  end

  defp walk_simple(words, scripts, line, effect, state) do
    inner =
      for script <- scripts, command <- inner_commands(script, state) do
        effect =
          Effect.both(effect, Effect.both({:maybe, "it runs inside `$( )`"}, command.effect))

        folder = if state.folder != nil, do: command.folder
        %{command | line: line + command.line, folder: folder, effect: effect}
      end

    {assignments, rest} = Enum.split_while(words, &(&1 =~ ~r/\A\w+=/))
    own = %{words: words, line: line, folder: state.folder, effect: effect, env: state.env}
    state = %{state | found: [own | Enum.reverse(inner)] ++ state.found}

    case rest do
      [] -> %{state | env: set(state.env, assignments)}
      ["export" | given] -> %{state | env: set(state.env, given)}
      [name | given] when name in ["cd", "pushd"] -> %{state | folder: folder(state, given)}
      ["popd" | _] -> %{state | folder: nil}
      ["set" | given] -> %{state | shell: shell_after(state.shell, Enum.join(given, " "))}
      _other -> state
    end
  end

  defp inner_commands(script, state) do
    case commands(script, state.folder, state.shell) do
      {:ok, commands} -> commands
      :error -> throw(:unreadable)
    end
  end

  defp set(env, assignments) do
    for assignment <- assignments,
        [name, value] <- [String.split(assignment, "=", parts: 2)],
        reduce: env,
        do: (env -> Map.put(env, name, value))
  end

  defp folder(state, given),
    do: Paths.join(state.folder, Enum.find(given, &(not String.starts_with?(&1, "-"))))

  defp shell_after(shell, options) do
    on? = fn letter, before ->
      cond do
        options =~ ~r/(?:\A|\s)-[a-z]*#{letter}/ -> true
        options =~ ~r/(?:\A|\s)\+[a-z]*#{letter}/ -> false
        true -> before
      end
    end

    in_pipes? =
      if options =~ "pipefail",
        do: not (options =~ "+o pipefail"),
        else: shell.stops_in_pipes?

    %{
      stops_at_failure?: on?.("e", shell.stops_at_failure?) or options =~ "-o errexit",
      stops_in_pipes?: in_pipes?
    }
  end
end
