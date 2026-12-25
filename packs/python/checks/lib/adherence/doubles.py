"""What an `AsyncMock` without an interface stands for: one function, or an object.

An object has a class that the double can name, and one function has none.
"""

import ast
import re
from collections.abc import Iterator
from typing import NamedTuple

from .names import chain_of, scope_of, values_of
from .predicates import call_name, decorator_names, is_function, keyword_map, unparse

OBJECT = "object"
FUNCTION = "function"
SPECCED = "specced"
UNSURE = "unsure"

# What a mock has of its own. Any other attribute is one of what it stands for.
OWN = re.compile(
    r"assert_\w+|await_(?:args|args_list|count)|awaited|call_(?:args|args_list|count)|called"
    r"|return_value|side_effect|mock_calls|method_calls|reset_mock|configure_mock|attach_mock"
    r"|mock_add_spec|_mock_\w+|__\w+__"
)
# That one of these is set or read shows that the mock itself is called.
SHOWS_A_CALL = re.compile(r"assert_\w+|await_\w+|awaited|call_\w+|called|return_value|side_effect")
OPTIONS = {"name", "return_value", "side_effect", "unsafe", "wraps"}


class _Use(NamedTuple):
    #: The attribute, or an empty text for a use of the mock itself.
    attribute: str
    is_called: bool


def role_of(module, tests: list, call: ast.Call) -> str:
    """The role of an `AsyncMock` that is made without a `spec`. `tests` are all test modules."""
    keywords = set(keyword_map(call))
    if any(name and name not in OPTIONS for name in keywords):
        return OBJECT
    key = _key_of(module, call)
    uses = list(_uses_of(module, tests, call, key))
    attributes = {use.attribute for use in uses if use.attribute}
    if "mock_add_spec" in attributes:
        return SPECCED
    if any(OWN.fullmatch(name) is None for name in attributes):
        return OBJECT
    if {"configure_mock"} & attributes or any(name.startswith("__") for name in attributes):
        return UNSURE
    is_method = "." in re.sub(r"^(?:self|cls)\.", "", key)
    is_function_like = (
        is_method
        or bool({"return_value", "side_effect", "wraps"} & keywords)
        or any(use.is_called for use in uses)
        or any(SHOWS_A_CALL.fullmatch(name) for name in attributes)
    )
    return FUNCTION if is_function_like else UNSURE


def _key_of(module, call: ast.Call) -> str:
    """What the mock is assigned to, such as `client` or `gateway.fetch`."""
    parent = module.parents.get(call)
    if isinstance(parent, ast.Assign) and len(parent.targets) == 1:
        target = parent.targets[0]
        return unparse(target) if isinstance(target, (ast.Name, ast.Attribute)) else ""
    is_named = isinstance(parent, (ast.AnnAssign, ast.NamedExpr))
    return unparse(parent.target) if is_named else ""


def _uses_of(module, tests: list, call: ast.Call, key: str) -> Iterator[_Use]:
    scope = scope_of(module, call)
    direct = module.parents.get(call)
    if isinstance(direct, ast.Attribute):
        yield _use(module, call)
    if key:
        yield from _uses_in(module, _reach_of(module, call, scope, key), key)
    if is_function(scope) and _is_fixture(scope) and _gives(scope, call, key):
        yield from _uses_as_fixture(module, tests, scope)


def _reach_of(module, call: ast.Call, scope: ast.AST, key: str) -> ast.AST | None:
    """Where the key means this mock, or None when it can mean something else too."""
    if key.startswith("self."):
        classes = (one for one in chain_of(module, call) if isinstance(one, ast.ClassDef))
        whole = next(classes, scope)
        return whole if _times_assigned(whole, key) == 1 else scope
    if "." not in key and len(values_of(scope, key)) > 1:
        return None
    return scope


def _times_assigned(scope: ast.AST, key: str) -> int:
    return sum(
        isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store) and unparse(node) == key
        for node in ast.walk(scope)
    )


def _uses_in(module, scope: ast.AST | None, key: str) -> Iterator[_Use]:
    if scope is None:
        return
    first = key.split(".")[0]
    waiting: list[ast.AST] = [scope]
    while waiting:
        node = waiting.pop()
        if node is not scope and is_function(node) and _binds(node, first):
            continue
        waiting.extend(ast.iter_child_nodes(node))
        is_key = isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load)
        if is_key and unparse(node) == key:
            yield _use(module, node)


def _use(module, node: ast.AST) -> _Use:
    parent = module.parents.get(node)
    if isinstance(parent, ast.Attribute):
        return _Use(parent.attr, False)
    return _Use("", isinstance(parent, ast.Call) and parent.func is node)


def _binds(function: ast.AST, name: str) -> bool:
    if name in {"self", "cls"}:
        return False
    return name in _parameters(function) or bool(values_of(function, name))


def _parameters(function: ast.AST) -> set[str]:
    arguments = function.args
    return {one.arg for one in arguments.posonlyargs + arguments.args + arguments.kwonlyargs}


# --- Fixtures -----------------------------------------------------------------------------


def _is_fixture(function: ast.AST) -> bool:
    return any(name.split("(")[0].endswith("fixture") for name in decorator_names(function))


def _fixture_name(function: ast.AST) -> str:
    """`@pytest.fixture(name="client")` gives another name than that of the function."""
    for decorator in function.decorator_list:
        if isinstance(decorator, ast.Call) and call_name(decorator).endswith("fixture"):
            name = keyword_map(decorator).get("name")
            if name:
                return name.strip("'\"")
    return function.name


def _gives(function: ast.AST, call: ast.Call, key: str) -> bool:
    return any(
        isinstance(node, (ast.Return, ast.Yield))
        and node.value is not None
        and (node.value is call or (bool(key) and unparse(node.value) == key))
        for node in ast.walk(function)
    )


def _uses_as_fixture(module, tests: list, fixture: ast.AST) -> Iterator[_Use]:
    """The uses in each function that asks for this fixture by its name."""
    name = _fixture_name(fixture)
    for other in tests:
        if other is not module and not _is_conftest_for(module, other):
            continue
        for function in other.functions():
            asks = function is not fixture and name in _parameters(function)
            if asks and _fixture_for(tests, other, function, name) is fixture:
                yield from _uses_in(other, function, name)


def _is_conftest_for(module, other) -> bool:
    return module.path.name == "conftest.py" and other.path.is_relative_to(module.path.parent)


def _fixture_for(tests: list, module, function: ast.AST, name: str) -> ast.AST | None:
    """The nearest fixture with this name: in the classes around, the module, or a conftest."""
    for around in chain_of(module, function):
        if isinstance(around, (ast.ClassDef, ast.Module)):
            found = _fixture_in(around.body, name, function)
            if found is not None:
                return found
    above = [one for one in tests if one is not module and _is_conftest_for(one, module)]
    for one in sorted(above, key=lambda one: len(one.path.parts), reverse=True):
        found = _fixture_in(one.tree.body, name, function)
        if found is not None:
            return found
    return None


def _fixture_in(body: list[ast.stmt], name: str, asking: ast.AST) -> ast.AST | None:
    """A fixture that asks for its own name gets the one further out."""
    for node in body:
        is_one = is_function(node) and node is not asking and _is_fixture(node)
        if is_one and _fixture_name(node) == name:
            return node
    return None
