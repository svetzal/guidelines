"""What the test code of an Elixir workspace does.

The checks on tests look for faults a reader would agree with. So where the facts
leave a doubt, the predicates here answer the way that gives no finding.
"""

import re

from .elixir_facts import DEFINITIONS, TEST_MACROS, clauses

ASSERTION_NAME = re.compile(r"(^|_)(assert|refute)")

# `Enum.fetch!`, and not the operators `!` and `!=`.
RAISES_BY_NAME = re.compile(r"\w!$")

STOPS = {"exit", "flunk", "raise", "reraise", "throw"}

# Each looks at an outcome and raises when it is not the one that is needed. An
# action on an element of a LiveView raises when the page has no such element.
RAISING_HELPERS = re.compile(
    r"^(html_response|json_response|text_response|response|redirected_to|redirected_params"
    r"|follow_redirect|follow_trigger_action|perform_job|catch_(error|exit|throw)"
    r"|render_(async|blur|change|click|focus|hook|keydown|keyup|patch|submit|upload"
    r"|window_blur|window_focus|window_keydown|window_keyup))$"
)

# A name that says its function checks something. It decides only where the function
# cannot be read.
CHECKS_BY_NAME = re.compile(r"^(check|verify|expect|ensure|must|should|validate)(_|$)")

# The packages whose helpers are known here: the ones that can fail a test are above.
KNOWN_PACKAGES = {
    "Agent",
    "Bitwise",
    "Ecto",
    "Ecto.Changeset",
    "Ecto.Query",
    "ExUnit.Assertions",
    "ExUnit.Callbacks",
    "ExUnit.CaptureIO",
    "ExUnit.CaptureLog",
    "ExUnit.Case",
    "ExUnit.CaseTemplate",
    "ExUnitProperties",
    "GenServer",
    "Gettext",
    "Hammox",
    "Mox",
    "Phoenix.ChannelTest",
    "Phoenix.Component",
    "Phoenix.ConnTest",
    "Phoenix.Controller",
    "Phoenix.LiveViewTest",
    "Phoenix.VerifiedRoutes",
    "Plug.Conn",
    "Plug.Test",
    "StreamData",
    "Supervisor",
}

# Helpers of those packages that arrange or read, and never fail a test themselves.
SILENT_NAMES = set(
    # ExUnit and its properties
    "all check gen using "
    # Phoenix.ConnTest and Plug.Conn
    "assign build_conn bypass_through clear_flash conn delete delete_req_cookie dispatch "
    "ensure_recycled fetch_flash get get_flash get_resp_header get_session halt head "
    "init_test_session merge_assigns options patch path_params post put put_flash "
    "put_private put_req_cookie put_req_header put_resp_content_type put_resp_header "
    "put_session put_status recycle send_resp trace "
    # Phoenix.LiveViewTest, Phoenix.Component and Phoenix.VerifiedRoutes
    "assigns_to_attributes element file_input form has_element? live live_children "
    "live_isolated live_redirect open_browser page_title path put_connect_info "
    "put_connect_params put_submitter render render_component rendered_to_string "
    "static_path to_form unverified_path url with_target "
    # Phoenix.ChannelTest
    "broadcast_from broadcast_from! close connect join leave push socket subscribe_and_join "
    # Ecto
    "add_error apply_changes assoc build_assoc cast change delete_change distinct dynamic "
    "except exclude fetch_change fetch_field first force_change from get_change get_field "
    "group_by having join last limit lock offset or_where order_by preload put_assoc "
    "put_change put_embed reverse_order select select_merge subquery traverse_errors update "
    "where windows "
    # Mox
    "allow defmock deny set_mox_from_context set_mox_global set_mox_private stub stub_with "
    # StreamData
    "atom binary bind bind_filter bitstring boolean constant filter fixed_list fixed_map "
    "float frequency integer iodata iolist keyword_of list_of map map_of mapset_of member_of "
    "non_negative_integer nonempty one_of optional_map positive_integer repeatedly resize "
    "scale seeded sized string term tree tuple unshrinkable uniq_list_of".split()
)

MOCKS = {"Hammox.expect", "Mox.expect"}

MOCK_VERIFIERS = {"verify!", "verify_on_exit!"}


class Outcomes:
    """Which code of a workspace can fail a test on an outcome.

    Code in the project's tests counts when it holds something that can fail, or
    calls a function that does. Of the project's other code only what makes an
    assertion of ExUnit counts: that is a test helper which lives outside `test/`.
    """

    def __init__(self, workspace):
        self.workspace = workspace
        self.asserting = set()
        waiting = []
        for module in workspace.modules:
            for function in module.functions:
                if module.file.is_test_code:
                    fails = self.fails_by_itself(function.node, module)
                else:
                    fails = any(map(names_an_assertion, function.node.walk()))
                if fails:
                    self.asserting.add(id(function))
                elif module.file.is_test_code:
                    waiting.append((function, self.called_from(function.node, module)))
        changed = True
        while changed:
            reached = [found for found in waiting if self.any_asserts(found[1])]
            self.asserting |= {id(function) for function, _ in reached}
            waiting = [found for found in waiting if id(found[0]) not in self.asserting]
            changed = bool(reached)

    def can_fail(self, test):
        return self.fails_by_itself(test.node, test.module) or self.any_asserts(
            self.called_from(test.node, test.module)
        )

    def any_asserts(self, functions):
        return any(id(function) in self.asserting for function in functions)

    def called_from(self, node, module):
        """The project's functions that this code calls or passes on."""
        found = []
        for inner in node.walk():
            if inner.kind in {"call", "capture"}:
                found += self.functions_for(inner, module)
        return found

    def functions_for(self, node, module):
        name = module.full_name(node)
        holder, _, last = name.rpartition(".")
        if holder:
            owner = self.workspace.by_name.get(holder)
            return owner.function(last) if owner else []
        own = module.function(name)
        if own:
            return own
        imported = [self.workspace.by_name.get(other) for other in sorted(module.imports)]
        return [function for owner in imported if owner for function in owner.function(name)]

    def fails_by_itself(self, code, module):
        """Can something in this code make the test fail on an outcome?"""
        return any(
            names_an_assertion(node)
            or is_strict_match(node)
            or needs_a_clause(node)
            or waits_for_a_message(node)
            or self.raises(node, module)
            for node in code.walk()
        )

    def raises(self, node, module):
        if node.kind not in {"call", "capture"}:
            return False
        name = node.base_name
        if name in MOCK_VERIFIERS:
            return name == "verify!"
        if name in STOPS and not node.value.startswith("."):
            return True
        if RAISES_BY_NAME.search(name) or RAISING_HELPERS.match(name):
            return True
        if name == "expect" and module.names(node, MOCKS):
            return self.verifies_mocks(module)
        if self.functions_for(node, module):
            return False
        return bool(CHECKS_BY_NAME.match(name)) or self.comes_from_unread_package(node, module)

    def comes_from_unread_package(self, node, module):
        """A bare name that only a package can have defined, and so could assert."""
        if "." in node.value or not node.value[:1].isalpha():
            return False
        if node.value in self.workspace.library_names or node.value in module.function_names:
            return False
        if node.value in SILENT_NAMES or node.value.startswith("sigil_"):
            return False
        known = KNOWN_PACKAGES | self.workspace.by_name.keys()
        return any(name not in known for name in module.imports)

    def verifies_mocks(self, module):
        """Does the module, or a template it uses, have its mocks verified?"""
        holders = [module] + [
            self.workspace.by_name[name]
            for name in sorted(module.imports)
            if name in self.workspace.by_name
        ]
        return any(
            node.kind in {"atom", "call", "capture"} and node.base_name in MOCK_VERIFIERS
            for holder in holders
            for node in holder.walk()
        )


def names_an_assertion(node):
    """`assert x`, `assert_receive`, `MyHelpers.assert_total(x)`, and not `assert true`."""
    if node.kind not in {"call", "capture"} or not ASSERTION_NAME.search(node.base_name):
        return False
    return not (node.value == "assert" and is_truthy_literal(node.children[0]))


def is_truthy_literal(node):
    return node.kind in {"string", "number"} or (
        node.kind == "atom" and node.value not in {"false", "nil"}
    )


def is_strict_match(node):
    """`{:ok, user} = create()`: it raises when the result has another shape."""
    if not node.is_call("=") or len(node.children) != 2:
        return False
    pattern, value = node.children
    return constrains(pattern) and makes_a_call(value)


def constrains(pattern):
    if pattern.is_call("="):
        return any(map(constrains, pattern.children))
    return pattern.kind != "var"


def makes_a_call(node):
    return any(inner.kind == "call" for inner in node.walk())


def needs_a_clause(node):
    """A `case` on a result with no clause for every other one raises."""
    if not node.is_call("case") or not node.children or not makes_a_call(node.children[0]):
        return False
    found = clauses(node.options().get("do") or node)
    return bool(found) and not any(
        guard is None and not any(map(constrains, patterns)) for patterns, guard, _ in found
    )


def waits_for_a_message(node):
    """A `receive` without `after` holds the test until ExUnit fails it."""
    return node.is_call("receive") and "after" not in node.options()


# --------------------------------------------------------------------------
# Failures that a test accepts without saying which
# --------------------------------------------------------------------------

# Each has one way to fail that matters: the file is not there, nothing listens, the
# text is not in the format. An error from one of these is then the whole outcome.
ONE_FAILURE = re.compile(
    r"^(File\..*|:file\..*|:gen_(tcp|udp)\.\w+|:ssl\.connect"
    r"|(Jason|JSON|Poison|Toml|TOML|YamlElixir)\.\w+|Code\.string_to_quoted"
    r"|(Date|DateTime|NaiveDateTime|Time|Version|URI)\.\w+)$"
)

# `raise "text"` and every error of Erlang without a type of its own end up here.
CATCH_ALL_ERRORS = {"ErlangError", "RuntimeError"}

CATCHES = {"catch_error", "catch_exit", "catch_throw"}

ERROR_WORD = re.compile(r"error", re.IGNORECASE)


def vague_failures(workspace):
    """`(faults, argument errors)`: assertions that a failure of any kind satisfies.

    An `ArgumentError` without its message is in the second list. It says that the
    code refused what it was given, which can be all there is to say.
    """
    vague, refusals = [], []
    for module, holder, node in assertions(workspace):
        claim = vague_claim(module, holder, node)
        if claim:
            vague.append({"where": module.where(node), "claim": claim})
        elif raised_type(node) == "ArgumentError":
            refusals.append({"where": module.where(node), "claim": "assert_raise ArgumentError"})
    return vague, refusals


def assertions(workspace):
    """`(module, test or function that holds it, node)` for each candidate in test code."""
    kept = {id(test.node) for test in workspace.tests()}
    for module in workspace.test_modules:
        for node in module.walk():
            if node.kind != "call":
                continue
            holder = holder_of(node)
            if holder is None:
                continue
            if holder.is_call(*TEST_MACROS) and id(holder) not in kept:
                continue
            yield module, holder, node


def holder_of(node):
    """The test or the function that a node is in."""
    for ancestor, _ in node.ancestors():
        if ancestor.is_call(*TEST_MACROS, *DEFINITIONS, "setup", "setup_all"):
            return ancestor
    return None


def vague_claim(module, holder, node):
    """What the assertion at this node says, when any failure would satisfy it."""
    if is_in_read_capture(node):
        return None
    if node.value == "assert" and node.children:
        return vague_match(holder, node.children[0]) or invalid_without_why(holder, node)
    if node.value == "refute" and node.children:
        return vague_refusal(holder, node.children[0]) or invalid_without_why(holder, node)
    if node.value == "=" and holder.is_call(*TEST_MACROS) and is_statement(node):
        return vague_match(holder, node)
    if node.value in CATCHES and is_not_looked_at(node):
        return node.value
    if raised_type(node) in CATCH_ALL_ERRORS and not raises_by_itself(holder):
        return f"assert_raise {raised_type(node)}"
    return None


def is_in_read_capture(node):
    """`assert capture_log(fn -> assert {:error, _} = run() end) =~ "refused"`: the log
    says which failure it was."""
    return any(
        ancestor.kind == "call"
        and ancestor.base_name in {"capture_io", "capture_log", "with_io", "with_log"}
        and not is_statement(ancestor)
        for ancestor, _ in node.ancestors()
    )


def vague_match(holder, claim):
    """`{:error, _} = f()` or `match?({:error, _}, f())`, when nothing looks at the error."""
    if not claim.is_call("=", "match?") or len(claim.children) != 2:
        return None
    pattern, value = claim.children
    if accepts_any(pattern, "error", holder) and not says_enough(value, holder):
        return "{:error, _}"
    return None


def vague_refusal(holder, claim):
    """`refute match?({:ok, _}, f())`"""
    if not claim.is_call("match?") or len(claim.children) != 2:
        return None
    pattern, value = claim.children
    if accepts_any(pattern, "ok", holder) and not says_enough(value, holder):
        return "refute match?({:ok, _}, ..)"
    return None


def accepts_any(pattern, tag, holder):
    """Is this `{:error, _}`, with nothing said or used of what comes with the tag?"""
    if pattern.kind != "tuple" or len(pattern.children) < 2:
        return False
    first, *rest = pattern.children
    return first.is_atom(tag) and all(
        part.kind == "var" and (part.value.startswith("_") or uses(holder, part.value) < 2)
        for part in rest
    )


def says_enough(value, holder):
    """Does the test look at the result elsewhere, or can it fail in one way only?"""
    if value.kind == "var":
        read = [
            node
            for node in holder.walk()
            if node.kind == "var" and node.value == value.value and not is_bound_or_matched(node)
        ]
        return bool(read)
    return value.kind == "call" and bool(ONE_FAILURE.match(value.value))


def is_bound_or_matched(node):
    """Is this variable one side of a match or an argument of `match?`?"""
    return node.parent.is_call("=", "match?")


def uses(holder, name):
    return sum(node.kind == "var" and node.value == name for node in holder.walk())


def invalid_without_why(holder, node):
    """`refute changeset.valid?`, in a test that names nothing about the errors."""
    claim = node.children[0]
    if node.value == "assert":
        if not claim.is_call("==") or not claim.children[1].is_atom("false"):
            return None
        claim = claim.children[0]
    if not claim.is_call(".valid?") or len(claim.children) != 1:
        return None
    named = any(
        node.value and ERROR_WORD.search(node.value)
        for node in holder.walk()
        if node.kind in {"atom", "call", "capture", "var"}
    )
    return None if named else "refute changeset.valid?"


def raised_type(node):
    """The exception of an `assert_raise` that says no more, and whose result is not used."""
    if node.value != "assert_raise" or len(node.children) != 2 or not is_not_looked_at(node):
        return None
    return node.children[0].value


def raises_by_itself(holder):
    """Does the test raise the error, to see that it comes through?"""
    return any(node.is_call("raise") for node in holder.walk())


def is_statement(node):
    """Is it an expression of a body, so that nothing takes its value?"""
    holder = node.parent
    if holder.kind == "block":
        return True
    # `do: expression` is a pair in the options of the call.
    return (
        holder.kind == "tuple" and holder.children[0].is_atom("do") and holder.children[1] is node
    )


def is_not_looked_at(node):
    """Is the value dropped, only asserted to be there, or bound to `_`?"""
    holder = node.parent
    if holder.is_call("="):
        pattern = holder.children[0]
        return holder.children[1] is node and pattern.kind == "var" and pattern.value[0] == "_"
    return is_statement(node) or holder.is_call("assert") or is_whole_body(node)


def is_whole_body(node):
    """Is it all that an `fn` or a clause does?"""
    return node.parent.kind in {"clause", "fn"}
