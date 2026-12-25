"""The checks on the shape of code: annotations, containers of data and comprehensions."""

import ast
import re
from collections.abc import Iterator

from .gate_checks import type_checker_runs
from .gate_verdict import project_of
from .names import Names, is_public
from .predicates import (
    decorator_names,
    is_function,
    judged,
    location,
    not_applicable,
    question,
)

# --- Annotations --------------------------------------------------------------------------


def _public_functions(module) -> Iterator[ast.AST]:
    """The functions of a module, and the methods of its classes, that others can call."""
    waiting = list(module.tree.body)
    while waiting:
        node = waiting.pop(0)
        if isinstance(node, ast.ClassDef) and is_public(node.name):
            waiting[:0] = node.body
        elif is_function(node) and (is_public(node.name) or node.name == "__init__"):
            yield node


def _lacks_annotation(module, function: ast.AST) -> list[str]:
    """The parameters without a type, and `return`."""
    arguments = function.args
    plain = arguments.posonlyargs + arguments.args
    is_method = isinstance(module.parents.get(function), ast.ClassDef)
    if is_method and "staticmethod" not in decorator_names(function):
        plain = plain[1:]
    stars = [one for one in (arguments.vararg, arguments.kwarg) if one is not None]
    found = [
        one.arg
        for one in plain + arguments.kwonlyargs + stars
        if one.annotation is None and not one.arg.startswith("_")
    ]
    if function.returns is None and function.name != "__init__":
        found.append("return")
    return found


def _has_any(names: Names, function: ast.AST) -> bool:
    """Inside another type, such as `dict[str, Any]`. Ruff refuses `Any` alone (ANN401)."""
    annotations = [one.annotation for one in ast.walk(function.args) if isinstance(one, ast.arg)]
    return any(
        isinstance(node, (ast.Name, ast.Attribute)) and names.of(node) == "typing.Any"
        for annotation in [*annotations, function.returns]
        if annotation is not None
        for node in ast.walk(annotation)
        if node is not annotation
    )


def check_typed_contracts(workspace, config):
    """typed-public-contracts and uv/type-public-api-contracts"""
    total = 0
    bare: list[dict] = []
    vague: list[dict] = []
    for module in workspace.production:
        names = Names(module)
        for function in _public_functions(module):
            total += 1
            place = location(module.relative, function.lineno)
            if _lacks_annotation(module, function):
                bare.append(place)
            elif _has_any(names, function):
                vague.append(place)
    checked, _ = type_checker_runs(project_of(workspace))
    signals = {
        "public_functions": total,
        "without_annotations": [f"{one['path']}:{one['line']}" for one in bare],
        "with_any": [f"{one['path']}:{one['line']}" for one in vague],
        "type_checker_in_a_gate": [str(run) for run in checked],
    }
    if not total:
        return not_applicable(signals, ["production code has no public function"])
    faults = []
    if bare:
        text = (
            f"{len(bare)} of the {total} public function(s) lack the type of a parameter or result"
        )
        faults.append((text, bare))
    questions = []
    if vague:
        text = (
            f"{len(vague)} public function(s) have `Any` inside a type. Look for one that "
            "says more."
        )
        questions.append(question(text, vague))
    said = [
        f"each of the {total} public function(s) has a type for its parameters and its result",
        f"A gate runs {checked[0].name} on them."
        if checked
        else "No gate that this check can follow runs a type checker, so nothing shows that the "
        "types are right.",
    ]
    return judged(signals, faults, questions, said)


# --- Containers of data -------------------------------------------------------------------

DATACLASS = {"dataclasses.dataclass"}
ATTRS = {"attr.attrs", "attr.define", "attr.frozen", "attr.s", "attrs.define", "attrs.frozen"}


def check_data_models(workspace, config):
    """validated-pydantic-data-models and uv/standardize-data-containers-on-pydantic2"""
    models = 0
    plain: list[tuple[str, dict]] = []
    with_methods: list[dict] = []
    old: list[dict] = []
    for module in workspace.production:
        names = Names(module)
        old += _imports_of_old_pydantic(module)
        for node in module.classes():
            models += any(names.of(base) == "pydantic.BaseModel" for base in node.bases)
            if not _is_plain_container(names, node):
                continue
            place = location(module.relative, node.lineno)
            if _has_behavior(node):
                with_methods.append(place)
            else:
                plain.append((node.name, place))
    signals = {
        "pydantic_models": models,
        "plain_containers": [f"{one['path']}:{one['line']}" for _, one in plain],
        "dataclasses_with_methods": [f"{one['path']}:{one['line']}" for one in with_methods],
    }
    if not (models or plain or with_methods or old):
        return not_applicable(signals, ["production code has no model and no dataclass"])
    faults = []
    if plain:
        text = f"{len(plain)} container(s) of data are a dataclass or a class of attrs"
        faults.append((text, [place for _, place in plain]))
    if old:
        faults.append((f"{len(old)} import(s) are of version 1 of Pydantic", old))
    questions = []
    if with_methods:
        text = (
            f"{len(with_methods)} dataclass(es) have methods of their own. Look whether each is a "
            "container of data, or an object that works with others."
        )
        questions.append(question(text, with_methods))
    said = [
        f"{models} Pydantic model(s), and no dataclass that only holds data",
        "A check cannot tell whether data also goes around in dicts and tuples.",
    ]
    return judged(signals, faults, questions, said)


def _is_plain_container(names: Names, node: ast.ClassDef) -> bool:
    decorators = [
        names.of(one.func if isinstance(one, ast.Call) else one) for one in node.decorator_list
    ]
    return bool((DATACLASS | ATTRS) & set(decorators)) and any(
        isinstance(statement, ast.AnnAssign) for statement in node.body
    )


def _has_behavior(node: ast.ClassDef) -> bool:
    """A method that is more than a property, a constructor or one that Python calls."""
    return any(
        is_function(one)
        and not re.fullmatch(r"__\w+__", one.name)
        and not {"property", "classmethod", "staticmethod", "cached_property"}
        & {name.rsplit(".", 1)[-1] for name in decorator_names(one)}
        for one in node.body
    )


def _imports_of_old_pydantic(module) -> list[dict]:
    return [
        location(module.relative, node.lineno)
        for node in ast.walk(module.tree)
        if (isinstance(node, ast.ImportFrom) and (node.module or "").startswith("pydantic.v1"))
        or (
            isinstance(node, ast.Import)
            and any(alias.name.startswith("pydantic.v1") for alias in node.names)
        )
    ]


# --- Comprehensions -----------------------------------------------------------------------

COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
MOST_LEVELS = 2


def check_comprehensions(workspace, config):
    """scalable-collection-processing and uv/keep-comprehensions-readable"""
    total = 0
    deep: list[dict] = []
    for module in workspace.modules:
        for node in ast.walk(module.tree):
            if isinstance(node, COMPREHENSIONS):
                total += 1
                is_outermost = not _is_in_comprehension(module, node)
                if is_outermost and _levels(node) > MOST_LEVELS:
                    deep.append(location(module.relative, node.lineno))
    signals = {
        "comprehensions": total,
        "more_than_two_levels": [f"{one['path']}:{one['line']}" for one in deep],
    }
    if not total:
        return not_applicable(signals, ["no code has a comprehension"])
    text = f"{len(deep)} comprehension(s) have more than {MOST_LEVELS} levels of `for`"
    said = [
        f"none of the {total} comprehension(s) has more than {MOST_LEVELS} levels of `for`",
        "A check cannot tell how much data there is, or whether a simple one is easy to read.",
    ]
    return judged(signals, [(text, deep)] if deep else [], [], said)


def _is_in_comprehension(module, node: ast.AST) -> bool:
    current = module.parents.get(node)
    while isinstance(current, (ast.expr, ast.comprehension, ast.keyword)):
        if isinstance(current, COMPREHENSIONS):
            return True
        current = module.parents.get(current)
    return False


def _levels(node: ast.AST) -> int:
    """How many `for` a reader has open at once at the deepest place."""
    if not isinstance(node, COMPREHENSIONS):
        return max(map(_levels, ast.iter_child_nodes(node)), default=0)
    results = [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
    conditions = [test for part in node.generators for test in part.ifs]
    sources = [part.iter for part in node.generators]
    inner = max(map(_levels, results + conditions))
    return max(len(node.generators) + inner, *map(_levels, sources))
