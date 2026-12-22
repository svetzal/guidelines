defmodule Adherence.Outcomes do
  @moduledoc """
  Can every test fail on an outcome?

  This looks for faults a reader would agree with. So where the code leaves a doubt, a
  test counts as one that can fail.
  """

  @behaviour Adherence.Runner

  import Adherence.Assertion, only: [assertion?: 1]

  alias Adherence.{Names, Node, SourceModule, Tests, Verdict, Workspace}

  @stops ~w(exit flunk raise reraise throw)

  # Each looks at an outcome and raises when it is not the one that is needed. An
  # action on an element of a LiveView raises when the page has no such element.
  @raising_helpers MapSet.new(~w(
    html_response json_response text_response response redirected_to redirected_params
    follow_redirect follow_trigger_action perform_job catch_error catch_exit catch_throw
    render_async render_blur render_change render_click render_focus render_hook
    render_keydown render_keyup render_patch render_submit render_upload
    render_window_blur render_window_focus render_window_keydown render_window_keyup
  ))

  # A name that starts like this says that its function checks something. It decides only
  # where the function cannot be read.
  @checking_words ~w(check verify expect ensure must should validate)

  # The packages whose helpers are known here: the ones that can fail a test are above.
  @known_packages MapSet.new(~w(
    Agent Bitwise Ecto Ecto.Changeset Ecto.Query ExUnit.Assertions ExUnit.Callbacks
    ExUnit.CaptureIO ExUnit.CaptureLog ExUnit.Case ExUnit.CaseTemplate ExUnitProperties
    GenServer Gettext Hammox Mox Phoenix.ChannelTest Phoenix.Component Phoenix.ConnTest
    Phoenix.Controller Phoenix.LiveViewTest Phoenix.VerifiedRoutes Plug.Conn Plug.Test
    StreamData Supervisor
  ))

  # Helpers of those packages that arrange or read, and never fail a test themselves:
  # of ExUnit and its properties, Phoenix.ConnTest and Plug.Conn, Phoenix.LiveViewTest
  # with Phoenix.Component and Phoenix.VerifiedRoutes, Phoenix.ChannelTest, Ecto, Mox and
  # StreamData.
  @silent_names MapSet.new(~w(
    all check gen using

    assign build_conn bypass_through clear_flash conn delete delete_req_cookie dispatch
    ensure_recycled fetch_flash get get_flash get_resp_header get_session halt head
    init_test_session merge_assigns options patch path_params post put put_flash
    put_private put_req_cookie put_req_header put_resp_content_type put_resp_header
    put_session put_status recycle send_resp trace

    assigns_to_attributes element file_input form has_element? live live_children
    live_isolated live_redirect open_browser page_title path put_connect_info
    put_connect_params put_submitter render render_component rendered_to_string
    static_path to_form unverified_path url with_target

    broadcast_from broadcast_from! close connect join leave push socket subscribe_and_join

    add_error apply_changes assoc build_assoc cast change delete_change distinct dynamic
    except exclude fetch_change fetch_field first force_change from get_change get_field
    group_by having join last limit lock offset or_where order_by preload put_assoc
    put_change put_embed reverse_order select select_merge subquery traverse_errors update
    where windows

    allow defmock deny set_mox_from_context set_mox_global set_mox_private stub stub_with

    atom binary bind bind_filter bitstring boolean constant filter fixed_list fixed_map
    float frequency integer iodata iolist keyword_of list_of map map_of mapset_of member_of
    non_negative_integer nonempty one_of optional_map positive_integer repeatedly resize
    scale seeded sized string term tree tuple unshrinkable uniq_list_of
  ))

  @mocks Names.wanted(~w(Hammox.expect Mox.expect))

  @mock_verifiers ~w(verify! verify_on_exit!)

  # Modules that come with Elixir, and whose functions code calls by bare names.
  @library [Kernel, Kernel.SpecialForms, ExUnit.Case, ExUnit.Callbacks] ++
             [ExUnit.CaptureIO, ExUnit.CaptureLog]

  @impl true
  def check(workspace, _config) do
    tests = Tests.all(workspace)

    doctests =
      for module <- Workspace.test_modules(workspace),
          {node, _around} <- module.code,
          Node.call?(node, ["doctest"]),
          do: node

    signals = %{tests: length(tests), doctests: length(doctests)}

    if tests == [] and doctests == [] do
      Verdict.not_applicable(signals, ["no tests, so there is nothing they could assert"])
    else
      judge(signals, silent(tests, workspace))
    end
  end

  defp judge(signals, silent) do
    signals = Map.put(signals, :tests_that_assert_nothing, silent)

    if silent == [] do
      Verdict.no_fault(
        signals,
        "each of the #{signals.tests} test(s) can fail on an outcome",
        "A check cannot tell whether a test asserts the behavior that matters, or only how " <>
          "the code is built."
      )
    else
      evidence = ["#{length(silent)} of #{signals.tests} test(s) assert nothing"]
      Verdict.refuted(signals, evidence, silent)
    end
  end

  # The tests that nothing can fail, as findings.
  defp silent(tests, workspace) do
    context = %{workspace: workspace, library_names: library_names()}
    asserting = asserting_functions(context)

    for %{module: module, place: {node, _around}, name: name} <- tests,
        not fails_by_itself?(node, module, context),
        not Enum.any?(called_from(node, module, workspace), &(&1 in asserting)),
        do: %{where: SourceModule.where(module, node), test: name}
  end

  # The ids of the functions that can fail a test.
  #
  # Code in the project's tests counts when it holds something that can fail, or calls a
  # function that does. Of the project's other code only what makes an assertion of
  # ExUnit counts: that is a test helper which lives outside `test/`.
  defp asserting_functions(%{workspace: workspace} = context) do
    functions =
      for module <- workspace.modules,
          function <- SourceModule.functions_in_order(module),
          do: {module, function.id, elem(function.place, 0)}

    {failing, others} =
      Enum.split_with(functions, fn {module, _id, node} ->
        if module.file.test_code?,
          do: fails_by_itself?(node, module, context),
          else: Node.any?(node, &assertion?/1)
      end)

    waiting =
      for {module, id, node} <- others,
          module.file.test_code?,
          do: {id, called_from(node, module, workspace)}

    failing |> MapSet.new(&elem(&1, 1)) |> with_callers(waiting)
  end

  defp with_callers(asserting, waiting) do
    case Enum.split_with(waiting, fn {_id, called} -> Enum.any?(called, &(&1 in asserting)) end) do
      {[], _waiting} ->
        asserting

      {reached, waiting} ->
        reached |> MapSet.new(&elem(&1, 0)) |> MapSet.union(asserting) |> with_callers(waiting)
    end
  end

  # The ids of the project's functions that this code calls or passes on.
  defp called_from(code, module, workspace) do
    for %Node{kind: kind} = node when kind in [:call, :capture] <- Node.walk(code),
        {_module, function} <- called(node, module, workspace),
        do: function.id
  end

  defp called(node, module, workspace),
    do: Workspace.functions_called(workspace, module, SourceModule.full_name(module, node))

  # Can something in this code make the test fail on an outcome?
  defp fails_by_itself?(code, module, context) do
    Node.any?(code, fn node ->
      assertion?(node) or strict_match?(node) or needs_a_clause?(node) or
        waits_for_a_message?(node) or raises?(node, module, context)
    end)
  end

  # `{:ok, user} = create()`: it raises when the result has another shape.
  defp strict_match?(%Node{kind: :call, value: "=", children: [pattern, value]}),
    do: constrains?(pattern) and makes_a_call?(value)

  defp strict_match?(%Node{}), do: false

  defp constrains?(%Node{kind: :call, value: "=", children: sides}),
    do: Enum.any?(sides, &constrains?/1)

  defp constrains?(%Node{kind: kind}), do: kind != :var

  defp makes_a_call?(code), do: Node.any?(code, &(&1.kind == :call))

  # A `case` on a result with no clause for every other one raises.
  defp needs_a_clause?(%Node{kind: :call, value: "case", children: [subject | _]} = node) do
    with true <- makes_a_call?(subject),
         %Node{} = body <- Node.option(node, "do"),
         [_ | _] = clauses <- Node.clauses(body) do
      not Enum.any?(clauses, fn {patterns, guard, _body} ->
        guard == nil and not Enum.any?(patterns, &constrains?/1)
      end)
    else
      _no_clauses -> false
    end
  end

  defp needs_a_clause?(%Node{}), do: false

  # A `receive` without `after` holds the test until ExUnit fails it.
  defp waits_for_a_message?(node),
    do: Node.call?(node, ["receive"]) and not Node.option?(node, "after")

  defp raises?(%Node{kind: kind} = node, module, context) when kind in [:call, :capture] do
    name = Node.base_name(node)

    cond do
      name in @mock_verifiers -> name == "verify!"
      name in @stops and not String.starts_with?(node.value, ".") -> true
      raises_by_name?(name) or name in @raising_helpers -> true
      name == "expect" and mock?(module, node) -> verifies_mocks?(module, context.workspace)
      called(node, module, context.workspace) != [] -> false
      true -> checks_by_name?(name) or from_unread_package?(node, module, context)
    end
  end

  defp raises?(%Node{}, _module, _context), do: false

  # `fetch!`, and not the operators `!` and `!=`.
  defp raises_by_name?(name), do: name != "!" and String.ends_with?(name, "!")

  defp checks_by_name?(name), do: name |> String.split("_") |> hd() |> Kernel.in(@checking_words)

  defp mock?(module, node), do: SourceModule.find_name(module, node, @mocks) != nil

  # A bare name that only a package can have defined, and so could assert.
  defp from_unread_package?(%Node{value: name}, module, %{workspace: workspace} = context) do
    bare_word?(name) and name not in context.library_names and
      not SourceModule.defines?(module, name) and name not in @silent_names and
      not String.starts_with?(name, "sigil_") and
      Enum.any?(module.imports, fn package ->
        package not in @known_packages and not is_map_key(workspace.by_name, package)
      end)
  end

  defp bare_word?(<<first, _rest::binary>> = name)
       when first in ?a..?z or first in ?A..?Z or first > 127,
       do: not String.contains?(name, ".")

  defp bare_word?(_name), do: false

  # Does the module, or a template it uses, have its mocks verified?
  defp verifies_mocks?(module, workspace) do
    templates = for name <- module.imports, template = workspace.by_name[name], do: template

    Enum.any?([module | templates], fn holder ->
      Enum.any?(holder.code, fn {node, _around} ->
        node.kind in [:atom, :call, :capture] and Node.base_name(node) in @mock_verifiers
      end)
    end)
  end

  defp library_names do
    for module <- @library,
        Code.ensure_loaded?(module),
        kind <- [:functions, :macros],
        {name, _arity} <- module.__info__(kind),
        into: MapSet.new(),
        do: Atom.to_string(name)
  end
end
