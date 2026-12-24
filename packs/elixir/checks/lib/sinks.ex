defmodule Adherence.Sinks do
  @moduledoc """
  Calls that must not be given what somebody else wrote, because they run it or keep it,
  by where their argument comes from.

  Each check on such calls says which they are, and has the words for its verdict.
  """

  alias Adherence.{Node, Origins, Place, SourceModule, Verdict, Workspace}
  alias Adherence.Origin.Outside

  @doc """
  The verdict on the calls of one kind.

  `taken` gives the position of the argument that such a call runs or keeps, `:all` when
  that is every one, or nil for any other call. `words` has the `name` of the signals,
  what the calls `do`, the `fault` of one that takes a value from outside, and the
  `doubt` about one that takes a value of unknown origin, with what to `ask` of it. With
  `own?`, a function of where a value came in, those that the project may have written
  itself count as unknown. `questions` are more of them, as for `Adherence.Verdict`.
  """
  def check(workspace, taken, words) do
    calls =
      for module <- workspace.modules,
          not module.file.test_code?,
          {%Node{kind: kind} = node, _around} = place when kind in [:call, :capture] <-
            module.code,
          position = taken.(module, node),
          do: {module, place, position}

    given = if calls == [], do: %{}, else: Origins.arguments(workspace)

    calls
    |> Enum.map(&sort(&1, given))
    |> Enum.map(&own(&1, words[:own?]))
    |> Enum.group_by(&elem(&1, 0), &elem(&1, 1))
    |> judge(words)
  end

  defp own({:outside, %{from: from} = finding}, own?) when own? != nil,
    do: {if(own?.(from), do: :unknown, else: :outside), finding}

  defp own(sorted, _own?), do: sorted

  defp judge(sorted, words) do
    [outside, checked, unknown, compile_time, in_tools] =
      for group <- [:outside, :checked, :unknown, :compile_time, :in_tools],
          do: Map.get(sorted, group, [])

    fixed = sorted |> Map.get(:fixed, []) |> length()

    signals = %{
      "#{words.name}_given_outside_values" => outside,
      "#{words.name}_given_checked_values" => checked,
      "#{words.name}_given_values_of_unknown_origin" => unknown,
      "#{words.name}_given_fixed_values" => fixed,
      "#{words.name}_at_compile_time" => compile_time,
      "#{words.name}_in_tools" => in_tools
    }

    if outside == [] do
      Verdict.no_fault(
        signals,
        looked_at(fixed + length(checked) + length(unknown), words.do),
        "A check cannot see what a package does with the text it is given.",
        [{unknown, words.doubt, words.ask} | Map.get(words, :questions, [])]
      )
    else
      evidence = ["#{length(outside)} call(s) #{words.fault}" | ways_in(outside)]
      Verdict.refuted(signals, evidence, outside)
    end
  end

  defp looked_at(0, what), do: "the running system has no calls that #{what}"

  defp looked_at(total, what),
    do: "#{total} call(s) #{what}, and none visibly takes just any value from outside"

  # Where each value came in, which can be far from where it is used.
  defp ways_in(findings) do
    {shown, more} = Enum.split(findings, 5)
    shown = Enum.map(shown, &"#{&1.where} gets it from #{&1.from}")
    if more == [], do: shown, else: shown ++ ["and #{length(more)} more"]
  end

  # `{group, finding}` for a call:
  #
  #   * `:outside`: the argument visibly comes from outside
  #   * `:checked`: it does, and a function on its way looks it up in what is allowed
  #   * `:unknown`: the code does not show where it comes from
  #   * `:fixed`: it is written in the code
  #   * `:compile_time`: in a module body or a macro, which runs when the project is built,
  #     on what the project itself holds
  #   * `:in_tools`: in a mix task or a script, which a person runs on their own input
  defp sort({module, {node, _around} = place, position}, given) do
    finding = %{where: SourceModule.where(module, node), call: node.value}
    quoted? = Place.inside?(place, ["quote"])

    cond do
      not Workspace.running?(module) -> {:in_tools, finding}
      quoted? -> {:unknown, finding}
      compile_time?(place) -> {:compile_time, finding}
      true -> given |> Map.get(node.id, []) |> argument(position) |> by_origin(finding)
    end
  end

  defp compile_time?(place) do
    case Place.enclosing(place, SourceModule.definitions()) do
      nil -> true
      definition -> definition.value in ["defmacro", "defmacrop"]
    end
  end

  defp argument(origins, :all), do: origins
  defp argument(origins, position), do: Enum.slice(origins, position, 1)

  defp by_origin(origins, finding) do
    from_outside = for %Outside{} = origin <- origins, do: origin

    case Enum.find(from_outside, List.first(from_outside), &(not &1.checked?)) do
      %Outside{checked?: false, source: source} -> {:outside, Map.put(finding, :from, source)}
      %Outside{source: source} -> {:checked, Map.put(finding, :from, source)}
      nil when origins == [] -> {:unknown, finding}
      nil -> {if(:unknown in origins, do: :unknown, else: :fixed), finding}
    end
  end
end
