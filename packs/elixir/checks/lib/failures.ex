defmodule Adherence.Failures do
  @moduledoc """
  Does a test of a failure say which failure it expects?

  This looks for faults a reader would agree with, and reports nothing where the code
  leaves a doubt.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Names, Node, Place, SourceModule, Tests, Verdict, Workspace}

  # Each has one way to fail that matters: the file is not there, nothing listens, the
  # text is not in the format. An error from one of these is then the whole outcome.
  @one_failure_modules ~w(
    :gen_tcp :gen_udp Jason JSON Poison Toml TOML YamlElixir Date DateTime NaiveDateTime Time
    Version URI
  )

  # `raise "text"` and every error of Erlang without a type of its own end up here.
  @catch_all_errors ~w(ErlangError RuntimeError)

  @catches ~w(catch_error catch_exit catch_throw)

  @captures ~w(capture_io capture_log with_io with_log)

  @impl true
  def check(workspace, _config) do
    case length(Tests.all(workspace)) do
      0 -> Verdict.not_applicable(%{tests: 0}, ["no tests, so no failure is tested either way"])
      tests -> judge(tests, vague_failures(workspace))
    end
  end

  defp judge(tests, sorted) do
    [vague, refused_texts, refusals] =
      for group <- [:any_failure, :parser_refusal, :argument_error],
          do: Map.get(sorted, group, [])

    signals = %{
      tests: tests,
      failures_not_named: vague,
      parser_refusals_without_reason: refused_texts,
      argument_errors_without_message: refusals
    }

    if vague == [] do
      Verdict.no_fault(
        signals,
        looked_at(tests, refused_texts),
        "A check cannot tell which edge cases and failures matter here, or whether a test " <>
          "covers them.",
        [
          {refused_texts, "assertion(s) expect a parser to refuse a text and do not say why",
           "Whether the parser can refuse the text for more than one reason is for a reader " <>
             "to judge. If it can, the test should say which one."},
          {refusals, "assertion(s) expect an ArgumentError and do not say what its message is",
           "Whether another mistake could raise one too is for a reader to judge."}
        ]
      )
    else
      evidence =
        "#{length(vague)} assertion(s) accept any failure: the test does not say which " <>
          "failure it expects"

      Verdict.refuted(signals, [evidence], vague)
    end
  end

  defp looked_at(tests, []), do: "none of the #{tests} test(s) accepts just any failure"

  defp looked_at(tests, _refused_texts),
    do: "apart from what parsers refuse, " <> looked_at(tests, [])

  # Assertions that a failure of any kind satisfies, by what a reader has to do with them:
  #
  #   * `:any_failure`: a fault
  #   * `:parser_refusal`: a parser refused its text. That is often the whole outcome.
  #   * `:argument_error`: an `ArgumentError` without its message. It says that the code
  #     refused what it was given, which can be all there is to say.
  defp vague_failures(workspace) do
    found =
      for {module, holder, {node, _around} = place} <- candidates(workspace),
          {group, claim} <- List.wrap(vague_claim(holder, place) || refusal(place)),
          do: {group, %{where: SourceModule.where(module, node), claim: claim}}

    Enum.group_by(found, &elem(&1, 0), &elem(&1, 1))
  end

  # `{module, test or function that holds it, place}` for each call in test code.
  defp candidates(workspace) do
    kept = workspace |> Tests.all() |> MapSet.new(fn %{place: {node, _around}} -> node.id end)
    holders = Tests.macros() ++ SourceModule.definitions() ++ ~w(setup setup_all)

    for module <- Workspace.test_modules(workspace),
        {%Node{kind: :call}, _around} = place <- module.code,
        holder = Place.enclosing(place, holders),
        not test?(holder) or holder.id in kept,
        do: {module, holder, place}
  end

  defp test?(holder), do: Node.call?(holder, Tests.macros())

  defp refusal(place) do
    if raised_type(place) == "ArgumentError",
      do: {:argument_error, "assert_raise ArgumentError"}
  end

  # `{group, what the assertion at this place says}`, when any failure would satisfy it.
  defp vague_claim(holder, {node, _around} = place),
    do: if(in_read_capture?(place), do: nil, else: claim(node, holder, place))

  defp claim(%Node{value: "assert", children: [claim | _]}, holder, _place),
    do: vague_match(holder, claim) || invalid_without_why(holder, false_claim(claim))

  defp claim(%Node{value: "refute", children: [claim | _]}, holder, _place),
    do: vague_refusal(holder, claim) || invalid_without_why(holder, claim)

  defp claim(%Node{value: "="} = node, holder, place) do
    if test?(holder) and Place.statement?(place), do: vague_match(holder, node)
  end

  defp claim(%Node{value: value}, _holder, place) when value in @catches,
    do: if(not_looked_at?(place), do: {:any_failure, value})

  defp claim(%Node{}, holder, place) do
    type = raised_type(place)

    # A test that raises the error itself does so to see that it comes through.
    if type in @catch_all_errors and not Node.any?(holder, &Node.call?(&1, ["raise"])),
      do: {:any_failure, "assert_raise #{type}"}
  end

  # `assert capture_log(fn -> assert {:error, _} = run() end) =~ "refused"`: the log says
  # which failure it was.
  defp in_read_capture?(place) do
    place
    |> Place.ancestors()
    |> Enum.any?(fn {node, _around} = ancestor ->
      node.kind == :call and Node.base_name(node) in @captures and
        not Place.statement?(ancestor)
    end)
  end

  # `{:error, _} = f()` or `match?({:error, _}, f())`, when nothing looks at the error.
  defp vague_match(holder, %Node{kind: :call, value: value, children: [pattern, result]})
       when value in ["=", "match?"] do
    if accepts_any?(pattern, "error", holder) and not says_enough?(result, holder),
      do: {group(result, holder), "{:error, _}"}
  end

  defp vague_match(_holder, %Node{}), do: nil

  # `refute match?({:ok, _}, f())`
  defp vague_refusal(holder, %Node{kind: :call, value: "match?", children: [pattern, result]}) do
    if accepts_any?(pattern, "ok", holder) and not says_enough?(result, holder),
      do: {group(result, holder), "refute match?({:ok, _}, ..)"}
  end

  defp vague_refusal(_holder, %Node{}), do: nil

  defp group(result, holder) do
    if result |> origin(holder) |> parser_call?(), do: :parser_refusal, else: :any_failure
  end

  # The call behind `result = Quantity.parse(text)`, when the test binds the variable once.
  defp origin(%Node{kind: :var, value: name} = variable, holder) do
    bound =
      for %Node{kind: :call, value: "=", children: [%Node{kind: :var, value: ^name}, value]} <-
            Node.walk(holder),
          do: value

    case bound do
      [value] -> value
      _none_or_more -> variable
    end
  end

  defp origin(%Node{} = result, _holder), do: result

  # `Quantity.parse(text)` or `parse_quantity(text)`. By its name only: a function such as
  # `validate`, `cast` or `delete` can refuse for reasons that a test has to tell apart.
  # `order.parse_result` reads a field, and has nothing but the value before the dot.
  defp parser_call?(%Node{kind: :call, value: "." <> _name, children: [_holder]}), do: false

  defp parser_call?(%Node{kind: :call} = node) do
    name = Node.base_name(node)
    name == "parse" or String.starts_with?(name, "parse_")
  end

  defp parser_call?(%Node{}), do: false

  # Is this `{:error, _}`, with nothing said or used of what comes with the tag?
  defp accepts_any?(%Node{kind: :tuple, children: [first | [_ | _] = rest]}, tag, holder),
    do: Node.atom?(first, [tag]) and Enum.all?(rest, &unused_variable?(&1, holder))

  defp accepts_any?(%Node{}, _tag, _holder), do: false

  defp unused_variable?(%Node{kind: :var, value: name}, holder),
    do: String.starts_with?(name, "_") or Node.count_variable(holder, name) < 2

  defp unused_variable?(%Node{}, _holder), do: false

  # Does the test look at the result elsewhere, or can it fail in one way only?
  defp says_enough?(%Node{kind: :var, value: name}, holder) do
    {holder, []}
    |> Place.walk()
    |> Enum.any?(fn
      # One side of a match, or an argument of `match?`, is no look at it.
      {%Node{kind: :var, value: ^name}, [parent | _]} -> not Node.call?(parent, ["=", "match?"])
      _other -> false
    end)
  end

  defp says_enough?(%Node{kind: :call, value: name}, _holder), do: one_failure?(name)
  defp says_enough?(%Node{}, _holder), do: false

  defp one_failure?(name) when name in ~w(:ssl.connect Code.string_to_quoted), do: true
  defp one_failure?("File." <> _function), do: true
  defp one_failure?(":file." <> _function), do: true

  defp one_failure?(name) do
    {module, function} = Names.split(name)
    module in @one_failure_modules and Names.word?(function)
  end

  # `assert changeset.valid? == false` says the same as `refute changeset.valid?`.
  defp false_claim(%Node{kind: :call, value: "==", children: [claim, answer]}),
    do: if(Node.atom?(answer, ["false"]), do: claim)

  defp false_claim(%Node{}), do: nil

  # `refute changeset.valid?`, in a test that names nothing about the errors.
  defp invalid_without_why(holder, %Node{kind: :call, value: ".valid?", children: [_changeset]}) do
    if not Node.any?(holder, &names_an_error?/1), do: {:any_failure, "refute changeset.valid?"}
  end

  defp invalid_without_why(_holder, _claim), do: nil

  defp names_an_error?(%Node{kind: kind, value: value})
       when kind in [:atom, :call, :capture, :var],
       do: value |> String.downcase() |> String.contains?("error")

  defp names_an_error?(%Node{}), do: false

  # The exception of an `assert_raise` that says no more, and whose result is not used.
  defp raised_type({%Node{value: "assert_raise", children: [type, _function]}, _} = place),
    do: if(not_looked_at?(place), do: type.value)

  defp raised_type(_place), do: nil

  # Is the value dropped, only asserted to be there, or bound to `_`?
  defp not_looked_at?({node, [%Node{kind: :call, value: "=", children: [pattern, value]} | _]}),
    do: value.id == node.id and pattern.kind == :var and String.starts_with?(pattern.value, "_")

  defp not_looked_at?({_node, [parent | _]} = place) do
    # The parent is an `fn` or a clause when this is all that it does.
    Place.statement?(place) or Node.call?(parent, ["assert"]) or parent.kind in [:clause, :fn]
  end
end
