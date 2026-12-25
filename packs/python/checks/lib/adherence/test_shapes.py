"""The checks on fixtures, on outcomes and on the tasks of tests."""

import ast
import re

from .names import Names, chain_of, dotted
from .predicates import (
    TASK_STARTERS,
    call_name,
    decorator_names,
    is_function,
    judged,
    location,
    not_applicable,
    question,
    within,
)

TEST_NAME = re.compile(r"(?:it_)?(?:test|should)_")


def _shape_of(module, names: Names, function: ast.AST) -> str:
    """The code of a function without its docstring, and what its names stand for here."""
    has_docstring = ast.get_docstring(function) is not None
    body = function.body[1:] if has_docstring else function.body
    parts = [function.args, *function.decorator_list, *body]
    own = _names_made_by(module)
    used = {
        node.id for part in parts for node in ast.walk(part) if isinstance(node, ast.Name)
    } - _parameters(function)
    # A name that this module makes itself can stand for anything in another one.
    origins = sorted(
        f"{module.relative}:{name}" if name in own else names.imports.get(name, name)
        for name in used
    )
    return "\n".join([type(function).__name__, *(ast.dump(part) for part in parts), *origins])


def _names_made_by(module) -> set[str]:
    """What a module defines at its top."""
    found = set()
    for node in module.tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            found |= {one.id for one in targets if isinstance(one, ast.Name)}
    return found


def _is_fixture(node: ast.AST) -> bool:
    return is_function(node) and any(
        re.fullmatch(r"(?:pytest\.|pytest_asyncio\.)?fixture", name)
        for name in decorator_names(node)
    )


def check_shared_fixtures(workspace, config):
    """reusable-pytest-fixtures and uv/scope-shared-fixtures"""
    fixtures: dict[tuple[str, str], list[tuple[str, dict]]] = {}
    for module in workspace.tests:
        names = Names(module)
        for node in module.functions():
            if _is_fixture(node):
                place = location(module.relative, node.lineno)
                fixtures.setdefault((node.name, _shape_of(module, names, node)), []).append(
                    (module.relative, place)
                )
    copies = {
        name: places
        for (name, _), places in sorted(fixtures.items())
        if len({path for path, _ in places}) > 1
    }
    signals = {
        "fixtures": sum(len(places) for places in fixtures.values()),
        "copied_fixtures": {name: [path for path, _ in found] for name, found in copies.items()},
    }
    if not fixtures:
        return not_applicable(signals, ["no test module has a pytest fixture"])
    faults = [
        (
            f"the fixture `{name}` is the same in {len({path for path, _ in places})} files. A "
            "conftest.py in the folder above them can have it once",
            [place for _, place in places],
        )
        for name, places in copies.items()
    ]
    said = [
        f"none of the {signals['fixtures']} fixture(s) is a copy of one in another file",
        "A check cannot tell whether fixtures that are written differently make the same thing, or "
        "whether a conftest.py is too far up.",
    ]
    return judged(signals, faults, [], said)


# --- Outcomes -----------------------------------------------------------------------------

LOOKS = re.compile(r"_?(?:assert|expect|verify|ensure)(?:_|[A-Z]|s?$)")
PYTEST_LOOKS = {"raises", "warns", "fail", "deprecated_call", "approx", "RaisesGroup"}
SKIPS = {"skip", "xfail", "importorskip"}


def tests_in(module) -> list[ast.AST]:
    """The functions that a runner calls as tests, at the top of a module or in a class."""
    return [
        node
        for node in module.functions()
        if TEST_NAME.match(node.name)
        and isinstance(module.parents.get(node), (ast.Module, ast.ClassDef))
        and not _is_fixture(node)
    ]


def check_outcomes(workspace, config):
    """craftsperson/test-observable-behavior"""
    modules = [module for module in workspace.tests if module.path.name != "conftest.py"]
    tests = [(module, test) for module in modules for test in tests_in(module)]
    if not tests:
        return not_applicable({"tests": 0}, ["no tests, so there is no outcome to assert"])
    helpers = _reaching(workspace.tests, _looks_itself)
    refusing = _reaching(workspace.production, _refuses)
    idle = []
    unsure = []
    for module, test in tests:
        if _is_skipped(test) or _looks(test, helpers) or "benchmark" in _parameters(test):
            continue
        place = location(module.relative, test.lineno)
        can_refuse = bool(_names_used(test) & refusing)
        is_unsure = can_refuse or _hands_on(module, test, workspace)
        (unsure if is_unsure else idle).append((test.name, place))
    signals = {
        "tests": len(tests),
        "tests_that_assert_nothing": [
            f"{place['path']}:{place['line']} {name}" for name, place in idle
        ],
    }
    faults = []
    if idle:
        text = (
            f"{len(idle)} of the {len(tests)} test(s) assert nothing, so only a crash can fail them"
        )
        faults.append((text, [place for _, place in idle]))
    questions = []
    if unsure:
        text = (
            f"{len(unsure)} test(s) assert nothing and call code that can refuse with an "
            "exception. Look whether each shows that something is accepted, and says so."
        )
        questions.append(question(text, [place for _, place in unsure]))
    said = [
        f"each of the {len(tests)} test(s) can fail on an outcome, as far as this check sees",
        "A check cannot tell whether a test asserts the behavior that matters, or only how the "
        "code is built.",
    ]
    return judged(signals, faults, questions, said)


def _parameters(function: ast.AST) -> set[str]:
    return {one.arg for one in function.args.args + function.args.kwonlyargs}


def _is_skipped(test: ast.AST) -> bool:
    names = " ".join(decorator_names(test))
    calls = {dotted(node.func) for node in ast.walk(test) if isinstance(node, ast.Call)}
    is_only_skipped = len(test.body) == 1 and bool({f"pytest.{one}" for one in SKIPS} & calls)
    return "mark.skip" in names or is_only_skipped


def _looks_itself(node: ast.AST) -> bool:
    """Whether something in it can fail on an outcome."""
    for one in ast.walk(node):
        if isinstance(one, ast.Assert):
            return True
        if isinstance(one, ast.Raise) and one.exc is not None:
            return True
        if isinstance(one, ast.Call):
            name = dotted(one.func) or getattr(one.func, "attr", "")
            last = name.rsplit(".", 1)[-1]
            if LOOKS.match(last) or (last in PYTEST_LOOKS and last != "approx"):
                return True
    return False


def _names_used(function: ast.AST) -> set[str]:
    """What it calls, and the fixtures that it is given."""
    called = {
        (dotted(node.func) or getattr(node.func, "attr", "")).rsplit(".", 1)[-1]
        for node in ast.walk(function)
        if isinstance(node, ast.Call)
    }
    return called | _parameters(function)


def _refuses(node: ast.AST) -> bool:
    return any(isinstance(one, (ast.Raise, ast.Assert)) for one in ast.walk(node))


def _reaching(modules, does_it) -> set[str]:
    """The names of functions that do something, themselves or through each other."""
    functions = [
        node for module in modules for node in module.functions() if not TEST_NAME.match(node.name)
    ]
    uses = [(node.name, _names_used(node)) for node in functions]
    found = {node.name for node in functions if does_it(node)}
    while True:
        more = {name for name, used in uses if used & found} - found
        if not more:
            return found
        found |= more


def _looks(test: ast.AST, helpers: set[str]) -> bool:
    uses = _names_used(test) | {
        name for decorator in decorator_names(test) for name in re.findall(r"\w+", decorator)
    }
    return _looks_itself(test) or bool(uses & helpers)


def _hands_on(module, test: ast.AST, workspace) -> bool:
    """Whether it calls a helper from a module for tests that is not in the project."""
    known = {node.name for one in workspace.modules for node in one.functions()}
    imported = module.imported_names()
    for node in ast.walk(test):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            origin = imported.get(node.func.id, "")
            if node.func.id not in known and re.search(r"test|spec|check", origin):
                return True
    return False


# --- Tasks --------------------------------------------------------------------------------


def check_test_tasks(workspace, config):
    """uv/clean-up-test-tasks"""
    left = []
    started = 0
    for module in workspace.tests:
        for node in module.calls():
            if call_name(node) not in TASK_STARTERS:
                continue
            started += 1
            if is_left_behind(module, node):
                left.append(location(module.relative, node.lineno))
    signals = {"tasks_started": started, "tasks_left": len(left)}
    if not started:
        return not_applicable(signals, ["no test starts a task of asyncio"])
    text = f"{len(left)} task(s) that a test starts are never awaited, so they can outlive it"
    said = [
        f"each of the {started} task(s) that the tests start is awaited, or handed on",
        "A check cannot tell whether the wait is reached when an assertion fails first.",
    ]
    return judged(signals, [(text, left)] if left else [], [], said)


def is_left_behind(module, call: ast.Call) -> bool:
    """Dropped, or in a name that nothing awaits and that goes to no other code."""
    parent = module.parents.get(call)
    while isinstance(parent, (ast.IfExp, ast.BoolOp)):
        parent = module.parents.get(parent)
    if isinstance(parent, ast.Expr):
        return True
    if not isinstance(parent, ast.Assign) or not isinstance(parent.targets[0], ast.Name):
        return False
    name = parent.targets[0].id
    function = next((node for node in chain_of(module, call) if is_function(node)), module.tree)
    for node in ast.walk(function):
        is_read = isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load)
        if is_read and _waits_or_hands_on(module, node):
            return False
    return True


def _waits_or_hands_on(module, node: ast.Name) -> bool:
    parent = module.parents.get(node)
    if isinstance(parent, ast.Attribute):
        return parent.attr == "add_done_callback"
    if isinstance(parent, ast.Await) or within(module, node, (ast.Await,)):
        return True
    return isinstance(
        parent,
        (ast.Call, ast.List, ast.Tuple, ast.Set, ast.Return, ast.Starred, ast.Yield, ast.Assign),
    )
