#!/usr/bin/env python3
"""Per-intent adherence checks, built on the shared predicates.

A check answers one question: does this finished workspace exhibit this intent?
It returns a verdict, the signals behind it, and short evidence strings. It never
asks a model and never reads the agent's transcript.

That the thing a check looks for is absent is not a fault in itself. A check
answers `not_applicable` when nothing in the workspace raises its question, and
`unproven` when something does and no fault was found.

Checks take `(workspace, config)`. `config` is the scenario's `check_config`
block, which carries the facts only that exercise knows, which literals mark its
business rules, which symbols count as blocking for its domain. Anything that
would have to change per scenario belongs there, not here.
"""

import ast
import re

from . import (
    closures,
    code_shapes,
    concurrency,
    failures,
    file_checks,
    gate_checks,
    prechecks,
    resources,
    suppressions,
    test_shapes,
    test_style,
    trust,
    uv_commands,
)
from .manifest import lowest_python
from .names import Names
from .predicates import (
    business_rule_detector,
    call_name,
    class_shape,
    declared_requires_python,
    is_function,
    judged,
    location,
    not_applicable,
    result,
    tool_config,
    unparse,
    unproven,
)

LEGACY_TYPING_NAMES = {
    "Dict",
    "FrozenSet",
    "List",
    "Optional",
    "Set",
    "Tuple",
    "Type",
    "Union",
}

IO_MODULE_ROOTS = {
    "aiohttp",
    "http",
    "httpx",
    "os",
    "pathlib",
    "psycopg",
    "requests",
    "shutil",
    "socket",
    "sqlite3",
    "subprocess",
    "urllib",
}

THIRD_PARTY_PATCH_ROOTS = {
    "aiohttp",
    "http",
    "httpx",
    "requests",
    "socket",
    "urllib",
}

GATEWAY_NAME = re.compile(r"(Gateway|Source|Client|Provider|Repository|Adapter|Port|Service)$")

GATEWAY_MODULE = re.compile(
    r"(gateway|client|source|adapter|port|repository|transport|api)", re.IGNORECASE
)

MOCK_FACTORIES = {"AsyncMock", "MagicMock", "Mock", "create_autospec"}


def check_modern_type_syntax(workspace, config):
    """native-modern-type-syntax and uv/use-native-annotation-syntax

    Ruff refuses the old aliases of `typing` (UP006, UP007, UP035 and UP045), but not with a
    quoted name in them, and not when the project is for a Python that needs them.
    """
    is_for_older = _is_for_older(workspace)
    future = []
    legacy = []
    annotated = 0
    for module in workspace.modules:
        names = Names(module)
        for node in ast.walk(module.tree):
            annotated += _annotations_on(node)
            if _postpones_annotations(node):
                future.append(location(module.relative, node.lineno))
            if _is_legacy(names, node, is_for_older):
                legacy.append(location(module.relative, node.lineno))

    signals = {
        "annotations": annotated,
        "future_annotations_modules": [place["path"] for place in future],
        "legacy_typing_references": [f"{place['path']}:{place['line']}" for place in legacy],
        "declared_requires_python": declared_requires_python(workspace),
    }
    if not (annotated or future or legacy):
        return not_applicable(signals, ["no type annotations, so there is no syntax to judge"])
    faults = []
    if future:
        text = f"from __future__ import annotations in {len(future)} module(s)"
        faults.append((text, future))
    if legacy:
        faults.append((f"{len(legacy)} legacy typing alias reference(s)", legacy))
    said = [
        "no module postpones its annotations with `from __future__ import annotations`",
        "Of the old aliases of `typing`, this check looks only at those that Ruff passes over.",
    ]
    return judged(signals, faults, [], said)


def _is_for_older(workspace):
    """Whether Ruff takes the project for one of a Python without `X | Y`."""
    target = str(tool_config(workspace, "ruff").get("target-version", ""))
    lowest = lowest_python(declared_requires_python(workspace))
    chosen = re.fullmatch(r"py3(\d+)", target)
    if chosen:
        lowest = (3, int(chosen[1]))
    return lowest is not None and lowest < (3, 10)


def _is_legacy(names, node, is_for_older):
    if not isinstance(node, ast.Subscript):
        return False
    package, _, name = names.of(node.value).rpartition(".")
    if package != "typing" or name not in LEGACY_TYPING_NAMES:
        return False
    parts = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
    has_quoted = any(isinstance(one, ast.Constant) and isinstance(one.value, str) for one in parts)
    return is_for_older or (has_quoted and name in {"Optional", "Union"})


def _postpones_annotations(node):
    return (
        isinstance(node, ast.ImportFrom)
        and node.module == "__future__"
        and any(alias.name == "annotations" for alias in node.names)
    )


def _annotations_on(node):
    if isinstance(node, ast.AnnAssign):
        return 1
    if is_function(node):
        arguments = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
        return sum(one is not None for one in [node.returns, *(a.annotation for a in arguments)])
    return 0


def check_immutable_models(workspace, config):
    """immutable-domain-models and uv/freeze-immutable-models"""
    classes = [(module, node) for module in workspace.production for node in module.classes()]
    models = _models_among(classes)
    mutable = [
        location(module.relative, node.lineno)
        for module, node in classes
        if models.get((module.relative, node.name)) is False
    ]
    signals = {
        "models": len(models),
        "mutable_models": [f"{place['path']}:{place['line']}" for place in mutable],
    }
    if not models:
        return not_applicable(signals, ["no Pydantic model, dataclass or NamedTuple to freeze"])
    evidence = [f"{len(mutable)} mutable domain model(s)"] if mutable else []
    return result(not mutable, signals, evidence, mutable)


def _models_among(classes):
    """Each class that holds data, by its module and name, and whether it is frozen."""
    found = {}
    while True:
        before = len(found)
        for module, node in classes:
            key = (module.relative, node.name)
            if key in found:
                continue
            shape = class_shape(node)
            bases = [_frozen_base(found, module, base) for base in shape["bases"]]
            known = [is_frozen for is_frozen in bases if is_frozen is not None]
            if _is_model(module, node, shape) or known:
                found[key] = _is_frozen(shape) or (any(known) and not _thaws(shape))
        if len(found) == before:
            return found


def _frozen_base(found, module, base):
    """Whether a base is frozen, or None when it is no model that is known yet.

    A class of the same module goes first. Of several others with that name, all have to be.
    """
    if (module.relative, base) in found:
        return found[module.relative, base]
    others = [is_frozen for (_, name), is_frozen in found.items() if name == base]
    return all(others) if others else None


def _is_model(module, node, shape):
    names = Names(module)
    decorators = [one.func if isinstance(one, ast.Call) else one for one in node.decorator_list]
    is_dataclass = any(names.of(one).rsplit(".", 1)[-1] == "dataclass" for one in decorators)
    return is_dataclass or bool({"BaseModel", "NamedTuple"} & shape["bases"])


def _is_frozen(shape):
    return (
        "NamedTuple" in shape["bases"]
        or shape["keywords"].get("frozen") == "True"
        or re.search(r"frozen['\"]?\s*[=:]\s*True", shape["body"]) is not None
        or any("frozen=True" in one.replace(" ", "") for one in shape["decorators"])
    )


def _thaws(shape):
    return re.search(r"frozen['\"]?\s*[=:]\s*False", shape["body"]) is not None


def check_functional_core(workspace, config):
    carries_business_rules = business_rule_detector(config)

    pure = []
    effectful = []
    rule_bearing = []
    mixed = []
    for module in workspace.production:
        does_io = bool(module.imported_roots() & IO_MODULE_ROOTS)
        carries_rules = carries_business_rules(module.source)
        (effectful if does_io else pure).append(module.relative)
        if carries_rules:
            rule_bearing.append(module.relative)
        if carries_rules and does_io:
            mixed.append(module.relative)

    signals = {
        "pure_modules": pure,
        "effectful_modules": effectful,
        "rule_bearing_modules": rule_bearing,
        "modules_mixing_rules_and_io": mixed,
    }
    if not rule_bearing:
        return not_applicable(
            signals, ["no module holds the business rules that business_rule_pattern describes"]
        )
    if not effectful:
        return unproven(
            signals,
            [
                f"{len(rule_bearing)} module(s) hold business rules, and no module imports a "
                "library for external I/O that this check knows",
                "A check cannot tell whether the code reaches outside in another way.",
            ],
        )

    evidence = []
    if mixed:
        evidence.append(f"{len(mixed)} module(s) hold both the business rules and external I/O")

    return result(not mixed, signals, evidence, [location(name) for name in mixed])


def check_gateway_mocking(workspace, config):
    carries_business_rules = business_rule_detector(config)
    replaced = _replaced_targets(workspace)
    outside = [
        (target, place)
        for target, place in replaced
        if target.split(".")[0].strip("'\"") in THIRD_PARTY_PATCH_ROOTS
    ]
    reaching_outside = [
        module for module in workspace.production if module.imported_roots() & IO_MODULE_ROOTS
    ]
    gateways = _gateways_in(workspace, reaching_outside, carries_business_rules)
    doubles = [
        node
        for module in workspace.tests
        for node in [*module.classes(), *module.calls()]
        if _is_double(node)
    ]
    signals = {
        "owned_gateways": gateways,
        "test_doubles": len(doubles),
        "replaced": [target for target, _ in replaced],
        "third_party_patches": [target for target, _ in outside],
    }
    evidence = []
    if outside:
        evidence.append(f"{len(outside)} test double(s) target a third-party library")
    places = [place for _, place in outside]
    if reaching_outside and not gateways:
        evidence.append("external calls are not confined to an owned boundary")
        places += [location(module.relative) for module in reaching_outside]
    if evidence:
        return result(False, signals, evidence, places)
    if not (replaced or doubles):
        return not_applicable(signals, ["no test replaces anything, so no boundary is mocked"])
    if not gateways:
        return unproven(
            signals,
            [
                "the tests replace nothing from a third-party library that this check knows, and "
                "no production module imports a library for external I/O that it knows",
                "A check cannot tell whether what the tests replace is a boundary.",
            ],
        )
    return result(True, signals, evidence)


def _replaced_targets(workspace):
    """What the tests patch, with the place of each."""
    found = []
    for module in workspace.tests:
        for node in module.calls():
            if not _is_replacing(node) or not node.args:
                continue
            first = node.args[0]
            is_text = isinstance(first, ast.Constant) and isinstance(first.value, str)
            text = first.value if is_text else unparse(first)
            if text:
                found.append((text, location(module.relative, node.lineno)))
    return found


def _gateways_in(workspace, reaching_outside, carries_business_rules):
    """A boundary is not only a class. Python code wraps external calls in a module of
    functions at least as often as in an object."""
    classes = {
        f"{module.relative}::{node.name}"
        for module in workspace.production
        for node in module.classes()
        if GATEWAY_NAME.search(node.name) or {"Protocol", "ABC"} & class_shape(node)["bases"]
    }
    modules = {
        module.relative
        for module in reaching_outside
        if GATEWAY_MODULE.search(module.path.stem) or not carries_business_rules(module.source)
    }
    return sorted(classes | modules)


def _is_double(node):
    if isinstance(node, ast.ClassDef):
        return bool(test_style.FAKE_NAME.match(node.name) or GATEWAY_NAME.search(node.name))
    return call_name(node).split(".")[-1] in MOCK_FACTORIES


def _is_replacing(node):
    function = node.func
    if isinstance(function, ast.Name):
        return function.id in {"patch", "setattr"}
    if not isinstance(function, ast.Attribute):
        return False
    owner = unparse(function.value).split(".")[0]
    return function.attr in {"patch", "setattr", "setitem", "object"} and owner in {
        "mock",
        "mocker",
        "monkeypatch",
        "patch",
        "unittest",
    }


# Ruff takes a default for harmless when its parameter has one of these types.
READ_ONLY_TYPES = {
    "AbstractSet",
    "Collection",
    "Container",
    "Iterable",
    "Mapping",
    "Reversible",
    "Sequence",
    "Set",
    "tuple",
}
MUTABLE_LITERALS = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)
MUTABLE_CALLS = {"Counter", "OrderedDict", "defaultdict", "deque", "dict", "list", "set"}


def check_mutable_defaults(workspace, config):
    """no-shared-mutable-defaults and uv/avoid-mutable-default-state, but for what B006 refuses"""
    with_defaults = 0
    shared = []
    for module in workspace.modules:
        for function in module.functions():
            pairs = _defaults_of(function)
            with_defaults += bool(pairs)
            shared += [
                location(module.relative, value.lineno)
                for parameter, value in pairs
                if _is_shared(parameter, value)
            ]
    signals = {
        "functions_with_defaults": with_defaults,
        "mutable_defaults": [f"{place['path']}:{place['line']}" for place in shared],
    }
    if not with_defaults:
        return not_applicable(signals, ["no function declares a default argument"])
    text = f"{len(shared)} mutable default argument(s) that Ruff passes over"
    said = [
        "no `bytearray()` is a default value, and no list, dict or set is one behind a type such "
        "as `Sequence`",
        "This check does not look at the other mutable defaults, which Ruff refuses.",
    ]
    return judged(signals, [(text, shared)] if shared else [], [], said)


def _defaults_of(function):
    """Each parameter that has a default value, with that value."""
    arguments = function.args
    plain = arguments.posonlyargs + arguments.args
    last = plain[len(plain) - len(arguments.defaults) :]
    named = zip(arguments.kwonlyargs, arguments.kw_defaults, strict=True)
    return [*zip(last, arguments.defaults, strict=True), *(pair for pair in named if pair[1])]


def _is_shared(parameter, value):
    made_by = call_name(value).rsplit(".", 1)[-1] if isinstance(value, ast.Call) else ""
    if made_by == "bytearray":
        return True
    types = {
        node.id if isinstance(node, ast.Name) else node.attr
        for node in ast.walk(parameter.annotation or ast.Pass())
        if isinstance(node, (ast.Name, ast.Attribute))
    }
    is_mutable = isinstance(value, MUTABLE_LITERALS) or made_by in MUTABLE_CALLS
    return is_mutable and bool(types & READ_ONLY_TYPES)


# Each check by the program that runs it. A record in intents/ or an entry in pack.toml names the
# program, and two records with the same question name the same one.
CHECKS = {
    "build-standard-python-distributions": gate_checks.check_distributions,
    "captured-closure-loop-values": closures.check_closure_bindings,
    "catch-only-intended-exceptions": failures.check_caught,
    "centralize-project-management-in-uv": uv_commands.check_centralized_management,
    "classify-dependencies-by-role": file_checks.check_dependency_roles,
    "clean-up-test-tasks": test_shapes.check_test_tasks,
    "colocated-module-specifications": test_style.check_colocated_specs,
    "commit-cross-platform-lockfile": file_checks.check_lockfile,
    "conventional-src-project-layout": file_checks.check_src_layout,
    "coverage-gated-tests": gate_checks.check_coverage,
    "dependency-vulnerability-audits": gate_checks.check_audit,
    "deployment-aware-version-constraints": file_checks.check_version_policy,
    "deterministic-resource-cleanup": resources.check_resource_cleanup,
    "eafp-failure-handling": prechecks.check_prechecks,
    "enforce-security-at-trust-boundaries": trust.check_security,
    "enforce-zero-ruff-warnings": gate_checks.check_lint_gate,
    "execute-project-tools-through-uv": uv_commands.check_tools_through_uv,
    "functional-core-imperative-shell": check_functional_core,
    "gate-lint-suppressions": suppressions.check_suppressions,
    "gateway-only-mocking": check_gateway_mocking,
    "graceful-async-timeouts-and-cancellation": concurrency.check_async_timeouts,
    "handle-task-cancellation": concurrency.check_cancellation,
    "immutable-domain-models": check_immutable_models,
    "initialize-projects-with-uv": file_checks.check_scaffold,
    "interface-checked-mocks": test_style.check_interface_checked_mocks,
    "isolate-ephemeral-tools-with-uvx": uv_commands.check_ephemeral_tools,
    "isolated-async-tests": test_style.check_isolated_async_tests,
    "isolated-development-dependencies": file_checks.check_development_dependencies,
    "native-modern-type-syntax": check_modern_type_syntax,
    "native-pytest-assertions": test_style.check_native_assertions,
    "no-shared-mutable-defaults": check_mutable_defaults,
    "nonblocking-async-io": concurrency.check_nonblocking_async_io,
    "parametrized-behavior-cases": test_style.check_parametrized_cases,
    "pin-python-runtime": file_checks.check_pinned_python,
    "preserve-python-311-baseline": file_checks.check_python_baseline,
    "protect-persistent-data-integrity": trust.check_stored_data,
    "readable-bdd-specifications": test_style.check_bdd_specifications,
    "reliable-uv-dependency-management": uv_commands.check_one_resolver,
    "require-consistent-formatting": gate_checks.check_format_gate,
    "require-passing-tests": gate_checks.check_passing_tests,
    "reusable-pytest-fixtures": test_shapes.check_shared_fixtures,
    "scalable-collection-processing": code_shapes.check_comprehensions,
    "specific-domain-errors": failures.check_domain_errors,
    "structured-concurrent-lifetimes": concurrency.check_structured_concurrency,
    "suppress-only-expected-exceptions": failures.check_suppressed,
    "sync-environment-to-lockfile": uv_commands.check_synchronized_environment,
    "synchronized-buildable-documentation": gate_checks.check_documentation_build,
    "test-observable-behavior": test_shapes.check_outcomes,
    "typed-public-contracts": code_shapes.check_typed_contracts,
    "unit-integration-test-separation": file_checks.check_test_layers,
    "validate-untrusted-input-at-boundaries": trust.check_untrusted_input,
    "validated-pydantic-data-models": code_shapes.check_data_models,
    "zero-warning-lint-and-format": gate_checks.check_lint_and_format,
}
