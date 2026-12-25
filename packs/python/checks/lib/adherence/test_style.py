"""The checks on how tests are named, placed and written."""

import ast
import copy
import re

from . import doubles
from .manifest import Manifest
from .predicates import (
    as_patterns,
    call_name,
    decorator_names,
    judged,
    keyword_map,
    location,
    not_applicable,
    question,
    result,
    tool_config,
    unparse,
    unproven,
)
from .test_shapes import tests_in

FAKE_NAME = re.compile(r"^(Fake|Stub|Dummy|InMemory|Static|Recording|Canned)")

SPEC_KEYWORDS = {"spec", "spec_set", "autospec", "instance"}

COROUTINE_RUNNERS = {"asyncio.run", "asyncio.Runner", "anyio.run", "trio.run"}

TEST_NAME_PREFIXES = ("should_", "test_")

# This many tests with one procedure are a family of cases that belongs in a table. With
# fewer, the name that each case has can be worth more than the table.
REPEATED_CASES = 5

PYPROJECT = "pyproject.toml"


def _test_modules(workspace):
    """The modules that can hold tests. A lone `conftest.py` tests nothing."""
    return [
        module
        for module in workspace.tests
        if module.path.name not in {"__init__.py", "conftest.py"}
    ]


def _settings_place(workspace):
    """Where a setting of pytest is missing, when there is a file to put it in."""
    return [location(PYPROJECT)] if workspace.read(PYPROJECT) is not None else []


# --- Places and names ---------------------------------------------------------------------


def check_colocated_specs(workspace, config):
    """colocated-module-specifications and uv/co-locate-specs-with-modules"""
    tests = [module for module in _test_modules(workspace) if tests_in(module)]
    patterns = as_patterns(tool_config(workspace, "pytest.ini_options").get("python_files"))
    is_configured = any("_spec" in pattern for pattern in patterns)
    folders = {module.path.parent for module in workspace.production}
    away = [module.relative for module in tests if module.in_test_directory]
    others = [module.relative for module in tests if not module.is_spec_named]
    beside = [
        module.relative
        for module in tests
        if module.is_spec_named and not module.in_test_directory and module.path.parent in folders
    ]
    alone = [
        module.relative
        for module in tests
        if module.is_spec_named and module.relative not in away + beside
    ]
    signals = {
        "colocated_specs": beside,
        "specs_outside_production_packages": alone,
        "tests_in_test_directory": away,
        "tests_with_another_name": others,
        "pytest_python_files": patterns,
        "spec_discovery_configured": is_configured,
    }
    if not tests:
        return not_applicable(signals, ["no test modules, so there is none to place"])
    faults = [
        (f"{len(paths)} test module(s) {text}", [location(path) for path in paths])
        for paths, text in (
            (away, "live in a separate tests directory"),
            (alone, "are in a folder with no module that they can specify"),
            ([path for path in others if path not in away], "are not named `<module>_spec.py`"),
        )
        if paths
    ]
    if not is_configured:
        faults.append(
            ("pytest discovery is not configured for *_spec.py", _settings_place(workspace))
        )
    said = [
        f"{len(beside)} spec module(s) sit beside a module, and pytest is told to find them",
        "A check cannot tell which modules without a spec need one.",
    ]
    return judged(signals, faults, [], said)


def check_bdd_specifications(workspace, config):
    """readable-bdd-specifications and uv/organize-tests-as-readable-specs"""
    groups = 0
    named = 0
    others = []
    ungrouped = []
    phases = []
    for module in _test_modules(workspace):
        groups += sum(node.name.startswith("Describe") for node in module.classes())
        for test in tests_in(module):
            place = location(module.relative, test.lineno)
            if not test.name.startswith("should_"):
                others.append(place)
                continue
            named += 1
            around = module.parents.get(test)
            if not (isinstance(around, ast.ClassDef) and around.name.startswith("Describe")):
                ungrouped.append(place)
        phases += _phase_comments(module)
    settings = tool_config(workspace, "pytest.ini_options")
    is_configured = any(
        "Describe" in one for one in as_patterns(settings.get("python_classes"))
    ) and any("should" in one for one in as_patterns(settings.get("python_functions")))
    signals = {
        "describe_classes": groups,
        "should_tests": named,
        "tests_with_another_name": len(others),
        "naming_discovery_configured": is_configured,
    }
    if not (named or others):
        return not_applicable(signals, ["no test modules, so there are no names to read"])
    faults = [
        (f"{len(places)} {text}", places)
        for places, text in (
            (others, "test(s) are not named `should_...`"),
            (ungrouped, "`should_...` test(s) are in no Describe class"),
            (phases, "comment(s) name a phase of a test, where a blank line is enough"),
        )
        if places
    ]
    if named and not is_configured:
        text = "pytest is not configured to collect Describe classes and should_ functions"
        faults.append((text, _settings_place(workspace)))
    said = [
        f"{named} test(s) are named `should_...`, in {groups} Describe class(es) that pytest finds",
        "A check cannot tell whether each name says what the test expects.",
    ]
    return judged(signals, faults, [], said)


def _phase_comments(module):
    phase = re.compile(r"\s*#\s*(?:arrange|act|assert|given|when|then)\s*[.:-]*\s*$", re.IGNORECASE)
    return [
        location(module.relative, number)
        for number, line in enumerate(module.source.splitlines(), start=1)
        if phase.match(line)
    ]


# --- Assertions and cases -----------------------------------------------------------------


def check_native_assertions(workspace, config):
    """native-pytest-assertions"""
    plain = 0
    cases = []
    calls = []
    for module in workspace.tests:
        for node in ast.walk(module.tree):
            plain += isinstance(node, ast.Assert)
            if isinstance(node, ast.ClassDef) and _is_test_case(node):
                cases.append(location(module.relative, node.lineno))
            elif isinstance(node, ast.Attribute) and re.match(r"self\.assert[A-Z]", unparse(node)):
                calls.append(location(module.relative, node.lineno))
    signals = {
        "plain_assert_statements": plain,
        "testcase_classes": len(cases),
        "testcase_assertions": len(calls),
    }
    if not _test_modules(workspace):
        return not_applicable(signals, ["no test modules, so there are no assertions to read"])
    evidence = []
    if cases:
        evidence.append(f"{len(cases)} test class(es) of unittest")
    if calls:
        evidence.append(f"{len(calls)} TestCase-style assertion call(s)")
    if evidence or plain:
        return result(not evidence, signals, evidence, cases + calls)
    said = [
        "the tests have no plain assert statement, and no assertion in the style of unittest",
        "A check cannot tell how these tests say what they expect.",
    ]
    return unproven(signals, said)


def _is_test_case(node):
    return any(unparse(base).endswith("TestCase") for base in node.bases)


def check_parametrized_cases(workspace, config):
    """parametrized-behavior-cases and uv/parameterize-related-test-cases"""
    tests = [test for module in workspace.tests for test in tests_in(module)]
    tables = sum(any("parametrize" in name for name in decorator_names(test)) for test in tests)
    repeated = [family for module in workspace.tests for family in _repeated_procedures(module)]
    signals = {
        "parametrized_tests": tables,
        "tests": len(tests),
        "repeated_procedures": [family["tests"] for family in repeated],
    }
    if not tests:
        return not_applicable(signals, ["no tests, so there are no cases to put in a table"])
    faults = [
        (
            f"{len(family['tests'])} tests differ only in their literal values: "
            f"{family['tests'][0]} and those like it",
            [family["where"]],
        )
        for family in repeated
    ]
    said = [
        f"{tables} of the {len(tests)} test(s) are parametrized, and there is no group of "
        f"{REPEATED_CASES} or more that differ only in their literal values",
        "A check cannot tell whether tests that are written differently are cases of one rule.",
    ]
    return judged(signals, faults, [], said)


def _repeated_procedures(module):
    """Tests side by side whose code is the same once the literal values are left out."""
    families = {}
    for test in tests_in(module):
        families.setdefault((module.parents.get(test), _procedure(test)), []).append(test)
    return [
        {
            "where": location(module.relative, tests[0].lineno),
            "tests": [test.name for test in tests],
        }
        for tests in families.values()
        if len(tests) >= REPEATED_CASES
    ]


def _procedure(function):
    """The code of a function without its name, its docstring and its literal values."""
    body = function.body[1:] if ast.get_docstring(function) is not None else function.body
    parts = [function.args, *function.decorator_list, *body]
    blank = _WithoutLiterals()
    return (
        type(function).__name__,
        *(ast.dump(blank.visit(copy.deepcopy(part))) for part in parts),
    )


class _WithoutLiterals(ast.NodeTransformer):
    def visit_Constant(self, node):
        return ast.Constant(value=None)


# --- Doubles ------------------------------------------------------------------------------


LOOSE = "loose"


def _doubles_in(workspace):
    """The places of the mocks, by their role."""
    roles = (doubles.SPECCED, doubles.OBJECT, doubles.FUNCTION, doubles.UNSURE, LOOSE)
    found = {role: [] for role in roles}
    for module in workspace.tests:
        for node in module.calls():
            tail = call_name(node).split(".")[-1]
            if tail not in {"AsyncMock", "MagicMock", "Mock", "create_autospec"}:
                continue
            if tail == "create_autospec" or SPEC_KEYWORDS & set(keyword_map(node)) or node.args:
                role = doubles.SPECCED
            else:
                is_async = tail == "AsyncMock"
                role = doubles.role_of(module, workspace.tests, node) if is_async else LOOSE
            found[role].append(location(module.relative, node.lineno))
    return found


def check_interface_checked_mocks(workspace, config):
    """interface-checked-mocks and uv/constrain-test-doubles-to-interfaces"""
    found = _doubles_in(workspace)
    fakes = sum(
        FAKE_NAME.match(node.name) is not None
        for module in workspace.tests
        for node in module.classes()
    )
    specced, objects, functions, unsure, loose = found.values()
    signals = {
        "specced_mocks": len(specced),
        "unspecced_mocks": len(loose),
        "async_mocks_of_objects": len(objects),
        "async_mocks_of_functions": len(functions),
        "async_mocks_of_something": len(unsure),
        "hand_written_fakes": fakes,
    }
    # Conditional intent. It binds a suite that substitutes something; a suite
    # that drives everything against the real collaborator has no doubles to
    # spec and is not in breach of anything.
    if not (fakes or any(found.values())):
        said = "no test doubles of any kind; nothing to check an interface against"
        return not_applicable(signals, [said])
    faults = []
    if loose:
        faults.append((f"{len(loose)} Mock construction(s) with no interface spec", loose))
    if objects:
        text = f"{len(objects)} AsyncMock(s) stand for an object and name no interface"
        faults.append((text, objects))
    if specced and not (faults or unsure):
        return result(True, signals, [])
    questions = []
    if unsure:
        text = (
            f"{len(unsure)} AsyncMock(s) name no interface. Look whether each stands for one "
            "function, or for an object that has a class."
        )
        questions.append(question(text, unsure))
    said = [
        f"{fakes} hand-written fake(s), {len(functions)} AsyncMock(s) of one function, and no mock "
        "of an object without an interface that this check can tell",
        "A check cannot tell whether these doubles follow the interface they stand for.",
    ]
    return judged(signals, faults, questions, said)


# --- Tests of coroutines ------------------------------------------------------------------


def check_isolated_async_tests(workspace, config):
    """isolated-async-tests and uv/test-async-behavior-with-async-tools"""
    marks = 0
    places = []
    by_hand = []
    for module in workspace.tests:
        for node in module.functions():
            names = decorator_names(node)
            is_marked = any("asyncio" in name or "anyio" in name for name in names)
            marks += is_marked
            # An async helper, such as a fake's method, is not a test.
            is_test = is_marked or node.name.startswith(TEST_NAME_PREFIXES)
            if isinstance(node, ast.AsyncFunctionDef) and is_test:
                places.append(location(module.relative, node.lineno))
        by_hand.extend(module.label(node) for node in module.calls() if _runs_a_coroutine(node))
    settings = tool_config(workspace, "pytest.ini_options")
    has_runner = bool(
        {"pytest-asyncio", "anyio", "pytest-anyio", "trio"} & Manifest(workspace).names
    )
    is_strict = any("error" in one for one in as_patterns(settings.get("filterwarnings")))
    signals = {
        "async_tests": len(places),
        "async_markers": marks,
        "asyncio_mode": settings.get("asyncio_mode"),
        "async_runner_declared": has_runner,
        "warnings_as_errors": is_strict,
        "coroutines_run_by_hand": by_hand,
    }
    if not (places or by_hand):
        return not_applicable(signals, ["no test runs a coroutine"])
    faults = []
    if places and not (settings.get("asyncio_mode") or marks):
        faults.append(("no asyncio_mode setting and no asyncio/anyio marker", places))
    if places and not has_runner:
        faults.append(("no async test runner declared as a dependency", _settings_place(workspace)))
    limit = "A check cannot tell whether these tests leave a task behind."
    if not is_strict:
        limit += " Warnings are not treated as errors, so a leaked task stays quiet."
    said = (
        f"{len(places)} async test(s) run through a runner that the project declares"
        if places
        else f"no test is an async function, and the tests run coroutines themselves in "
        f"{len(by_hand)} place(s)"
    )
    return judged(signals, faults, [], [said, limit])


def _runs_a_coroutine(node):
    name = call_name(node)
    return name in COROUTINE_RUNNERS or name.endswith(".run_until_complete")
