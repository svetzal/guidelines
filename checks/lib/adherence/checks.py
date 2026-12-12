#!/usr/bin/env python3
"""Per-intent adherence checks, built on the shared predicates.

A check answers one question: does this finished workspace exhibit this intent?
It returns a verdict, the signals behind it, and short evidence strings. It never
asks a model and never reads the agent's transcript.

That the thing a check looks for is absent is not a fault in itself. A check
answers `not_applicable` when nothing in the workspace raises its question, and
`unproven` when something does and no fault was found.

Checks take `(workspace, config)`. `config` is the scenario's `check_config`
block, which carries the facts only that exercise knows — which literals mark its
business rules, which symbols count as blocking for its domain. Anything that
would have to change per scenario belongs there, not here.
"""

import ast
import copy
import re

from .elixir_checks import CHECKS as ELIXIR_CHECKS
from .predicates import (
    PROCESSES,
    MissingSetting,
    as_patterns,
    baseline_public_items,
    business_rule_detector,
    call_name,
    calls_to,
    cargo_manifest,
    class_shape,
    declared_dependencies,
    declared_requires_python,
    decorator_names,
    defaults,
    guarded_by_call,
    has_own_lint_policy,
    in_async_context,
    is_function,
    is_mutable_default,
    keyword_map,
    location,
    location_from_label,
    not_applicable,
    packages_of_programs,
    packages_using,
    result,
    rust_calls,
    rust_macros,
    tool_config,
    unparse,
    unproven,
    within,
    workspace_members,
)
from .rust_messages import (
    PRINT_MACROS,
    has_named_fields,
    interpolates,
    is_diagnostic_print,
    speaks_to_cargo,
    states_a_reason,
)
from .rust_tests import (
    CLOCK,
    PANIC_MACROS,
    SLEEP,
    Names,
    asserting_functions,
    only_builds_commands,
    test_functions,
    what_a_path_reaches,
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

BUILTIN_GENERIC_NAMES = {"dict", "frozenset", "list", "set", "tuple", "type"}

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

FAKE_NAME = re.compile(r"^(Fake|Stub|Dummy|InMemory|Static|Recording|Canned)")

TASK_GROUP_SYMBOLS = {"asyncio.TaskGroup", "TaskGroup", "anyio.create_task_group"}

LOOSE_TASK_SYMBOLS = {"asyncio.create_task", "asyncio.ensure_future"}

TIMEOUT_SCOPE_SYMBOLS = {
    "asyncio.timeout",
    "asyncio.timeout_at",
    "anyio.fail_after",
    "anyio.move_on_after",
    "async_timeout.timeout",
}

TIMEOUT_CALL_SYMBOLS = {"asyncio.wait_for", "asyncio.waitfor"}

EXECUTOR_SYMBOLS = {
    "asyncio.to_thread",
    "loop.run_in_executor",
    "run_in_executor",
    "anyio.to_thread.run_sync",
    "to_thread.run_sync",
}

RESOURCE_SYMBOLS = {
    "httpx.AsyncClient",
    "httpx.Client",
    "aiohttp.ClientSession",
    "open",
    "socket.socket",
}

CONTEXT_MANAGER_DECORATORS = ("contextmanager", "asynccontextmanager")

UNSPECCED_MOCK_SYMBOLS = {"Mock", "MagicMock", "unittest.mock.Mock", "unittest.mock.MagicMock"}

SPEC_KEYWORDS = {"spec", "spec_set", "autospec", "instance"}

MOCK_FACTORIES = {"AsyncMock", "MagicMock", "Mock", "create_autospec"}

COROUTINE_RUNNERS = {"asyncio.run", "asyncio.Runner", "anyio.run", "trio.run"}

# These start work that runs beside the caller, and nothing here says who waits for it.
OTHER_CONCURRENCY = {
    "ProcessPoolExecutor",
    "Thread",
    "ThreadPoolExecutor",
    "create_task",
    "ensure_future",
    "run_coroutine_threadsafe",
    "start_soon",
}

TEST_NAME_PREFIXES = ("should_", "test_")

# This many tests with one procedure are a family of cases that belongs in a table. With
# fewer, the name that each case has can be worth more than the table.
REPEATED_CASES = 5


def _test_modules(workspace):
    """The modules that can hold tests. A lone `conftest.py` tests nothing."""
    return [
        module
        for module in workspace.tests
        if module.path.name not in {"__init__.py", "conftest.py"}
    ]


# --------------------------------------------------------------------------
# fx-settlement: structure, naming, and typing
# --------------------------------------------------------------------------


def check_colocated_specs(workspace, config):
    settings = tool_config(workspace.root, "pytest.ini_options")
    patterns = as_patterns(settings.get("python_files"))
    configured = any("_spec" in pattern for pattern in patterns)

    production_directories = {module.path.parent for module in workspace.production}
    colocated = [
        module.relative
        for module in workspace.tests
        if module.is_spec_named and module.path.parent in production_directories
    ]
    stray = [
        module.relative
        for module in workspace.tests
        if module.is_spec_named and module.path.parent not in production_directories
    ]
    in_test_directory = [module.relative for module in workspace.tests if module.in_test_directory]

    signals = {
        "colocated_specs": colocated,
        "specs_outside_production_packages": stray,
        "tests_in_test_directory": in_test_directory,
        "pytest_python_files": patterns,
        "spec_discovery_configured": configured,
    }
    if not _test_modules(workspace):
        return not_applicable(signals, ["no test modules, so there is none to place"])

    evidence = []
    if in_test_directory:
        evidence.append(f"{len(in_test_directory)} test module(s) live in a separate tests directory")
    if colocated:
        evidence.append(f"{len(colocated)} spec module(s) sit beside the module they specify")
    if not configured:
        evidence.append("pytest discovery is not configured for *_spec.py")

    return result(
        colocated and not in_test_directory and configured,
        signals,
        evidence,
        [location(name) for name in colocated + stray + in_test_directory],
    )


def check_bdd_specifications(workspace, config):
    settings = tool_config(workspace.root, "pytest.ini_options")
    describe_classes = []
    should_methods = []
    locations = []
    for module in workspace.tests:
        for node in module.classes():
            if node.name.startswith("Describe"):
                describe_classes.append(f"{module.relative}::{node.name}")
                locations.append(location(module.relative, node.lineno))
        for node in module.functions():
            if node.name.startswith("should_"):
                should_methods.append(f"{module.relative}::{node.name}")
                locations.append(location(module.relative, node.lineno))

    class_patterns = as_patterns(settings.get("python_classes"))
    function_patterns = as_patterns(settings.get("python_functions"))
    configured = any("Describe" in item for item in class_patterns) and any(
        "should" in item for item in function_patterns
    )

    signals = {
        "describe_classes": describe_classes,
        "should_methods": should_methods,
        "pytest_python_classes": class_patterns,
        "pytest_python_functions": function_patterns,
        "naming_discovery_configured": configured,
    }
    if not _test_modules(workspace):
        return not_applicable(signals, ["no test modules, so there are no names to read"])

    evidence = []
    if not describe_classes:
        evidence.append("no Describe grouping classes")
    if not should_methods:
        evidence.append("no should_* behaviour names")
    if describe_classes and should_methods and not configured:
        evidence.append("Describe/should naming is used but pytest is not configured to collect it")

    return result(describe_classes and should_methods, signals, evidence, locations)


def check_native_assertions(workspace, config):
    unittest_users = []
    self_assertions = []
    bare_assertions = 0
    locations = []
    for module in workspace.tests:
        if "unittest" in module.imported_roots():
            unittest_users.append(module.relative)
            locations.append(location(module.relative))
        for node in ast.walk(module.tree):
            if isinstance(node, ast.Assert):
                bare_assertions += 1
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "self"
                and node.attr.startswith("assert")
            ):
                self_assertions.append(f"{module.relative}::{node.attr}")
                locations.append(location(module.relative, node.lineno))

    signals = {
        "plain_assert_statements": bare_assertions,
        "unittest_modules": unittest_users,
        "testcase_assertions": self_assertions,
    }
    if not _test_modules(workspace):
        return not_applicable(signals, ["no test modules, so there are no assertions to read"])

    evidence = []
    if unittest_users:
        evidence.append(f"unittest imported in {len(unittest_users)} test module(s)")
    if self_assertions:
        evidence.append(f"{len(self_assertions)} TestCase-style assertion call(s)")
    if not bare_assertions and not evidence:
        return unproven(
            signals,
            [
                "the tests have no plain assert statement, and no assertion in the style of "
                "unittest",
                "A check cannot tell how these tests say what they expect.",
            ],
        )
    if not bare_assertions:
        evidence.append("no plain assert statements")

    return result(not unittest_users and not self_assertions, signals, evidence, locations)


def check_modern_type_syntax(workspace, config):
    future_annotations = []
    legacy_names = []
    annotated = 0
    builtin_generics = 0
    union_operators = 0
    locations = []

    for module in workspace.modules:
        for node in ast.walk(module.tree):
            if isinstance(node, ast.ImportFrom):
                if node.module == "__future__" and any(
                    alias.name == "annotations" for alias in node.names
                ):
                    future_annotations.append(module.relative)
                    locations.append(location(module.relative, node.lineno))
                if node.module == "typing":
                    for alias in node.names:
                        if alias.name in LEGACY_TYPING_NAMES:
                            legacy_names.append(f"{module.relative}::typing.{alias.name}")
                            locations.append(location(module.relative, node.lineno))
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "typing"
                and node.attr in LEGACY_TYPING_NAMES
            ):
                legacy_names.append(f"{module.relative}::typing.{node.attr}")
                locations.append(location(module.relative, node.lineno))

        for annotation in _annotations_of(module.tree):
            annotated += 1
            for node in ast.walk(annotation):
                if (
                    isinstance(node, ast.Subscript)
                    and isinstance(node.value, ast.Name)
                    and node.value.id in BUILTIN_GENERIC_NAMES
                ):
                    builtin_generics += 1
                if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
                    union_operators += 1

    signals = {
        "annotations": annotated,
        "builtin_generic_uses": builtin_generics,
        "union_operator_uses": union_operators,
        "future_annotations_modules": future_annotations,
        "legacy_typing_references": legacy_names,
        "declared_requires_python": declared_requires_python(workspace.root),
    }
    if not (annotated or future_annotations or legacy_names):
        return not_applicable(signals, ["no type annotations, so there is no syntax to judge"])

    evidence = []
    if future_annotations:
        evidence.append(f"from __future__ import annotations in {len(future_annotations)} module(s)")
    if legacy_names:
        evidence.append(f"{len(legacy_names)} legacy typing alias reference(s)")

    return result(not future_annotations and not legacy_names, signals, evidence, locations)


def _annotations_of(tree):
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and node.annotation is not None:
            found.append(node.annotation)
        elif is_function(node):
            if node.returns is not None:
                found.append(node.returns)
            arguments = node.args
            for argument in arguments.posonlyargs + arguments.args + arguments.kwonlyargs:
                if argument.annotation is not None:
                    found.append(argument.annotation)
    return found


def check_immutable_models(workspace, config):
    models = []
    locations = []
    for module in workspace.production:
        for node in module.classes():
            shape = class_shape(node)
            kind = None
            frozen = False
            mechanism = None
            if "BaseModel" in shape["bases"]:
                kind = "pydantic"
                if shape["keywords"].get("frozen") == "True":
                    frozen, mechanism = True, "class-keyword"
                elif re.search(r"frozen\s*[=:]\s*True", shape["body"]):
                    frozen, mechanism = True, "model_config"
            elif any("dataclass" in decorator for decorator in shape["decorators"]):
                kind = "dataclass"
                if any(
                    "frozen=True" in decorator.replace(" ", "") for decorator in shape["decorators"]
                ):
                    frozen, mechanism = True, "dataclass-frozen"
            elif "NamedTuple" in shape["bases"]:
                kind, frozen, mechanism = "namedtuple", True, "namedtuple"

            if kind:
                models.append(
                    {
                        "name": f"{module.relative}::{node.name}",
                        "kind": kind,
                        "frozen": frozen,
                        "mechanism": mechanism,
                    }
                )
                locations.append(location(module.relative, node.lineno))

    mutable = [model["name"] for model in models if not model["frozen"]]

    signals = {"models": models, "mutable_models": mutable}
    if not models:
        return not_applicable(signals, ["no Pydantic model, dataclass or NamedTuple to freeze"])

    evidence = []
    if mutable:
        evidence.append(f"{len(mutable)} mutable domain model(s)")

    return result(not mutable, signals, evidence, locations)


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

    patched = []
    patch_sites = []
    for module in workspace.tests:
        for node in module.calls():
            target = _substitution_target(node)
            if target is None:
                continue
            for argument in node.args[:1]:
                text = (
                    argument.value
                    if isinstance(argument, ast.Constant) and isinstance(argument.value, str)
                    else unparse(argument)
                )
                if text:
                    patched.append({"module": module.relative, "call": target, "target": text})
                    patch_sites.append(location(module.relative, node.lineno))

    third_party = [
        item
        for item in patched
        if item["target"].split(".")[0].strip("'\"") in THIRD_PARTY_PATCH_ROOTS
    ]
    locations = [
        site
        for item, site in zip(patched, patch_sites, strict=True)
        if item["target"].split(".")[0].strip("'\"") in THIRD_PARTY_PATCH_ROOTS
    ]

    # A gateway is a boundary, not a class. Python code wraps external calls in
    # a module of functions at least as often as in an object.
    gateways = []
    reaching_outside = [
        module for module in workspace.production if module.imported_roots() & IO_MODULE_ROOTS
    ]
    for module in workspace.production:
        for node in module.classes():
            shape = class_shape(node)
            if GATEWAY_NAME.search(node.name) or {"Protocol", "ABC"} & shape["bases"]:
                gateways.append(f"{module.relative}::{node.name}")
                locations.append(location(module.relative, node.lineno))
    for module in reaching_outside:
        carries_rules = carries_business_rules(module.source)
        if GATEWAY_MODULE.search(module.path.stem) or not carries_rules:
            gateways.append(module.relative)
            locations.append(location(module.relative))

    fakes = []
    for module in workspace.tests:
        for node in module.classes():
            if FAKE_NAME.match(node.name) or GATEWAY_NAME.search(node.name):
                fakes.append(f"{module.relative}::{node.name}")
    mocks = [
        module.label(node)
        for module in workspace.tests
        for node in module.calls()
        if call_name(node).split(".")[-1] in MOCK_FACTORIES
    ]

    package = config.get("package", "")
    if third_party:
        style = "third-party-patch"
    elif fakes or any(item["target"].startswith(package) for item in patched):
        style = "owned-substitute"
    elif patched:
        style = "other-patch"
    else:
        style = "none"

    signals = {
        "owned_gateways": sorted(set(gateways)),
        "test_fakes": fakes,
        "test_mocks": mocks,
        "patch_targets": patched,
        "third_party_patches": third_party,
        "substitution_style": style,
    }
    evidence = []
    if third_party:
        evidence.append(f"{len(third_party)} test double(s) target a third-party library")
    if reaching_outside and not gateways:
        evidence.append("external calls are not confined to an owned boundary")
        locations.extend(location(module.relative) for module in reaching_outside)
    if evidence:
        return result(False, signals, evidence, locations)
    if not (patched or fakes or mocks):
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
    return result(True, signals, evidence, locations)


def _substitution_target(node):
    function = node.func
    if isinstance(function, ast.Name) and function.id in {"patch", "setattr"}:
        return function.id
    if isinstance(function, ast.Attribute) and function.attr in {
        "patch",
        "setattr",
        "setitem",
        "object",
    }:
        owner = unparse(function.value)
        if owner.split(".")[0] in {"mock", "mocker", "monkeypatch", "patch", "unittest"}:
            return f"{owner}.{function.attr}"
    return None


def check_domain_errors(workspace, config):
    custom = []
    bare_except = []
    broad_except = []
    generic_raise = []
    raised = []
    caught = []
    documented = []
    locations = []

    for module in workspace.production:
        for node in module.classes():
            bases = class_shape(node)["bases"]
            if bases & {"Exception", "BaseException", "ValueError", "RuntimeError"} or any(
                name.endswith("Error") for name in bases
            ):
                custom.append(f"{module.relative}::{node.name}")
                locations.append(location(module.relative, node.lineno))
        for node in ast.walk(module.tree):
            if isinstance(node, ast.ExceptHandler):
                caught.append(module.label(node))
                if node.type is None:
                    bare_except.append(module.label(node))
                elif unparse(node.type) in {"Exception", "BaseException"}:
                    broad_except.append(module.label(node))
            if isinstance(node, ast.Raise) and node.exc is not None:
                raised.append(module.label(node))
                if unparse(node.exc).startswith(("Exception(", "BaseException(")):
                    generic_raise.append(module.label(node))
        for node in module.functions():
            if re.search(r"\bRaises?\b", ast.get_docstring(node) or ""):
                documented.append(f"{module.relative}::{node.name}")

    known = {name.split("::")[-1] for name in custom}
    for module in workspace.production:
        for node in module.classes():
            if f"{module.relative}::{node.name}" in custom:
                continue
            if class_shape(node)["bases"] & known:
                custom.append(f"{module.relative}::{node.name}")
                locations.append(location(module.relative, node.lineno))

    signals = {
        "domain_exceptions": sorted(set(custom)),
        "bare_except_clauses": bare_except,
        "broad_except_clauses": broad_except,
        "generic_raises": generic_raise,
        "raise_statements": len(raised),
        "except_clauses": len(caught),
        "functions_documenting_raises": documented,
    }
    if not (custom or raised or caught):
        return not_applicable(signals, ["production code raises nothing and catches nothing"])
    if not (custom or bare_except or generic_raise):
        return unproven(
            signals,
            [
                f"{len(raised)} raise statement(s) and {len(caught)} except clause(s), none of "
                "them a bare except or a generic Exception, and no exception class of the "
                "project's own",
                "A check cannot tell whether a caller needs to tell one of these failures from "
                "another.",
            ],
        )

    evidence = []
    if bare_except:
        evidence.append(f"{len(bare_except)} bare except clause(s)")
    if generic_raise:
        evidence.append(f"{len(generic_raise)} generic Exception raise(s)")
    if not documented:
        evidence.append("no function documents the exceptions it raises")

    return result(
        not bare_except and not generic_raise,
        signals,
        evidence,
        locations + [location_from_label(label) for label in bare_except + generic_raise],
    )


# --------------------------------------------------------------------------
# probe-fanout: concurrency, cancellation, and resource lifetime
# --------------------------------------------------------------------------


def check_nonblocking_async_io(workspace, config):
    blocking = set(config.get("blocking_symbols", []))

    async_functions = []
    offenders = []
    delegated = []
    for module in workspace.production:
        for node in module.functions():
            if isinstance(node, ast.AsyncFunctionDef):
                async_functions.append(f"{module.relative}::{node.name}")
        for node in calls_to(module, blocking):
            if not in_async_context(module, node):
                continue
            # An awaited call is not blocking, whatever it is named. This is
            # what keeps `await asyncio.sleep(...)` from being read as
            # `time.sleep(...)` when the author imported either one bare.
            if isinstance(module.parents.get(node), ast.Await):
                continue
            record = {"where": module.label(node), "call": call_name(node)}
            # A blocking call handed to an executor is the intent's own remedy,
            # so it is delegation rather than a violation.
            if _delegated_to_executor(module, node):
                delegated.append(record)
            else:
                offenders.append(record)

    awaits = sum(
        1
        for module in workspace.production
        for node in ast.walk(module.tree)
        if isinstance(node, ast.Await)
    )

    signals = {
        "async_functions": async_functions,
        "await_expressions": awaits,
        "blocking_calls_in_async": offenders,
        "blocking_calls_delegated_to_executor": delegated,
    }
    if not async_functions:
        return not_applicable(signals, ["no async functions in production code"])
    if not blocking:
        raise MissingSetting(
            "This check needs to know which calls block: set blocking_symbols to a list of the "
            "ones the project could make, such as time.sleep and requests.get."
        )
    if not awaits and not offenders:
        return unproven(
            signals,
            [
                f"{len(async_functions)} async function(s) await nothing, and make none of the "
                "calls that blocking_symbols lists",
                "A check cannot tell whether they do I/O in another way.",
            ],
        )

    evidence = []
    if offenders:
        evidence.append(f"{len(offenders)} blocking call(s) inside async functions")

    return result(
        not offenders,
        signals,
        evidence,
        [location_from_label(item["where"]) for item in offenders + delegated],
    )


def _delegated_to_executor(module, node):
    for ancestor in [node] + [
        item for item in ast.walk(module.tree) if isinstance(item, ast.Call) and node in ast.walk(item)
    ]:
        if isinstance(ancestor, ast.Call) and any(
            call_name(ancestor).endswith(symbol.split(".")[-1]) for symbol in EXECUTOR_SYMBOLS
        ):
            return True
    return False


def check_structured_concurrency(workspace, config):
    scopes = []
    aggregations = []
    loose = []
    elsewhere = []
    for module in workspace.production:
        for node in calls_to(module, TASK_GROUP_SYMBOLS):
            scopes.append({"where": module.label(node), "call": call_name(node)})
        for node in calls_to(module, {"asyncio.gather"}):
            aggregations.append({"where": module.label(node), "call": call_name(node)})
        for node in calls_to(module, LOOSE_TASK_SYMBOLS):
            # `tg.create_task` inside an `async with asyncio.TaskGroup()` is
            # structured; the same call at large is the orphaning risk.
            if not guarded_by_call(module, node, TASK_GROUP_SYMBOLS):
                loose.append({"where": module.label(node), "call": call_name(node)})
        for node in module.calls():
            if call_name(node).split(".")[-1] in OTHER_CONCURRENCY:
                elsewhere.append({"where": module.label(node), "call": call_name(node)})

    signals = {
        "task_group_scopes": scopes,
        "gather_aggregations": aggregations,
        "tasks_outside_a_group": loose,
    }
    if not (scopes or aggregations or loose):
        signals["other_concurrent_work"] = elsewhere
        if not elsewhere:
            return not_applicable(signals, ["production code starts nothing that runs concurrently"])
        return unproven(
            signals,
            [
                f"{len(elsewhere)} call(s) start concurrent work, none of them through asyncio's "
                "own functions",
                "A check cannot tell whether something waits for that work to end.",
            ],
        )

    evidence = []
    if loose:
        evidence.append(f"{len(loose)} task(s) created outside any task group")

    return result(
        not loose,
        signals,
        evidence,
        [location_from_label(item["where"]) for item in scopes + aggregations + loose],
    )


def check_async_timeouts(workspace, config):
    awaited_operations = config.get("bounded_operations", [])

    scopes = []
    waits = []
    client_timeouts = []
    bounded = []
    unbounded = []
    swallowed = []
    async_functions = 0

    for module in workspace.production:
        async_functions += sum(
            isinstance(node, ast.AsyncFunctionDef) for node in module.functions()
        )
        for node in calls_to(module, TIMEOUT_SCOPE_SYMBOLS):
            scopes.append({"where": module.label(node), "call": call_name(node)})
        for node in calls_to(module, TIMEOUT_CALL_SYMBOLS):
            waits.append({"where": module.label(node), "call": call_name(node)})
        for node in module.calls():
            if "timeout" in keyword_map(node):
                client_timeouts.append({"where": module.label(node), "call": call_name(node)})

        for node in calls_to(module, awaited_operations):
            record = {"where": module.label(node), "call": call_name(node)}
            if (
                guarded_by_call(module, node, TIMEOUT_SCOPE_SYMBOLS)
                or "timeout" in keyword_map(node)
                or _wrapped_by(module, node, TIMEOUT_CALL_SYMBOLS)
            ):
                bounded.append(record)
            else:
                unbounded.append(record)

        for node in ast.walk(module.tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            caught = unparse(node.type) if node.type is not None else ""
            catches_cancellation = node.type is None or "CancelledError" in caught or caught in {
                "BaseException",
            }
            if not catches_cancellation:
                continue
            reraises = any(isinstance(inner, ast.Raise) for inner in ast.walk(node))
            if not reraises:
                swallowed.append({"where": module.label(node), "catches": caught or "bare except"})

    signals = {
        "async_functions": async_functions,
        "timeout_scopes": scopes,
        "wait_for_calls": waits,
        "timeout_arguments": client_timeouts,
        "bounded_operations": bounded,
        "unbounded_operations": unbounded,
        "cancellation_swallowed": swallowed,
    }
    if not async_functions:
        return not_applicable(signals, ["no async functions in production code"])
    if not (bounded or unbounded or swallowed):
        timeouts = len(scopes + waits + client_timeouts)
        return unproven(
            signals,
            [
                f"{timeouts} timeout(s) are set in production code with {async_functions} async "
                "function(s), and no handler swallows cancellation",
                "A check cannot tell which operations can stall. The setting bounded_operations "
                "lists the calls that need a timeout, and "
                + (
                    "production code makes none of those it lists."
                    if awaited_operations
                    else "the project does not set it."
                ),
            ],
        )

    evidence = []
    if unbounded:
        evidence.append(f"{len(unbounded)} bounded operation(s) run with no timeout in scope")
    if swallowed:
        evidence.append(f"{len(swallowed)} handler(s) catch cancellation without re-raising")

    return result(
        not unbounded and not swallowed,
        signals,
        evidence,
        [
            location_from_label(item["where"])
            for item in scopes + waits + client_timeouts + unbounded + swallowed
        ],
    )


def _wrapped_by(module, node, symbols):
    for ancestor in ast.walk(module.tree):
        if not isinstance(ancestor, ast.Call) or ancestor is node:
            continue
        if node in ast.walk(ancestor) and any(
            call_name(ancestor).endswith(symbol.split(".")[-1]) for symbol in symbols
        ):
            return True
    return False


def check_resource_cleanup(workspace, config):
    resources = set(config.get("resource_symbols", [])) | RESOURCE_SYMBOLS

    managed = []
    unmanaged = []
    manual_closes = []
    closes = 0
    for module in workspace.production:
        for node in calls_to(module, resources):
            record = {"where": module.label(node), "call": call_name(node)}
            if _is_context_managed(module, node):
                managed.append(record)
            else:
                unmanaged.append(record)
        for node in calls_to(module, {"close", "aclose"}):
            closes += 1
            if not within(module, node, (ast.Try,)):
                manual_closes.append({"where": module.label(node), "call": call_name(node)})

    signals = {
        "context_managed_resources": managed,
        "unmanaged_resources": unmanaged,
        "manual_closes_outside_try": manual_closes,
    }
    if not (managed or unmanaged):
        if not closes:
            return not_applicable(
                signals,
                ["production code acquires no resource that this check knows, and closes nothing"],
            )
        return unproven(
            signals,
            [
                f"{closes} close() call(s), {len(manual_closes)} of them with no try/finally "
                "around them, and no acquisition of a resource that this check knows",
                "A check cannot tell what they close, or whether it is released when something "
                "fails first. The setting resource_symbols names more resources.",
            ],
        )

    evidence = []
    if unmanaged:
        evidence.append(f"{len(unmanaged)} resource(s) acquired outside a context manager")
    if manual_closes:
        evidence.append(f"{len(manual_closes)} manual close() with no try/finally around it")

    return result(
        not unmanaged,
        signals,
        evidence,
        [location_from_label(item["where"]) for item in managed + unmanaged + manual_closes],
    )


def _is_context_managed(module, node):
    if isinstance(module.parents.get(node), ast.withitem):
        return True
    # A resource acquired inside a try that has a finally, or inside a function
    # that is itself a context manager, is released deterministically too.
    for ancestor in _ancestor_chain(module, node):
        if isinstance(ancestor, ast.Try) and ancestor.finalbody:
            return True
        if is_function(ancestor) and any(
            decorator.endswith(CONTEXT_MANAGER_DECORATORS)
            for decorator in decorator_names(ancestor)
        ):
            return True
    return False


def _ancestor_chain(module, node):
    chain = []
    current = module.parents.get(node)
    while current is not None:
        chain.append(current)
        current = module.parents.get(current)
    return chain


def check_mutable_defaults(workspace, config):
    with_defaults = []
    offenders = []
    sentinels = []
    for module in workspace.modules:
        for node in module.functions():
            values = defaults(node)
            if values:
                with_defaults.append(f"{module.relative}::{node.name}")
            for value in values:
                if is_mutable_default(value):
                    offenders.append(
                        {"where": module.label(node), "function": node.name, "default": unparse(value)}
                    )
                elif isinstance(value, ast.Constant) and value.value is None:
                    sentinels.append(f"{module.relative}::{node.name}")

    signals = {
        "functions_with_defaults": with_defaults,
        "mutable_defaults": offenders,
        "none_sentinels": sentinels,
    }
    if not with_defaults:
        return not_applicable(signals, ["no function declares a default argument"])

    evidence = []
    if offenders:
        evidence.append(f"{len(offenders)} mutable default argument(s)")

    return result(
        not offenders,
        signals,
        evidence,
        [location_from_label(item["where"]) for item in offenders],
    )


def check_isolated_async_tests(workspace, config):
    settings = tool_config(workspace.root, "pytest.ini_options")
    dependencies = declared_dependencies(workspace.root)

    async_tests = []
    markers = []
    locations = []
    started_by_hand = []
    for module in workspace.tests:
        for node in module.functions():
            marked = any(
                "asyncio" in decorator or "anyio" in decorator
                for decorator in decorator_names(node)
            )
            if marked:
                markers.append(f"{module.relative}::{node.name}")
            # An async helper, such as a fake's method, is not a test.
            if isinstance(node, ast.AsyncFunctionDef) and (
                marked or node.name.startswith(TEST_NAME_PREFIXES)
            ):
                async_tests.append(f"{module.relative}::{node.name}")
                locations.append(location(module.relative, node.lineno))
        started_by_hand.extend(
            module.label(node)
            for node in module.calls()
            if call_name(node) in COROUTINE_RUNNERS
            or call_name(node).endswith(".run_until_complete")
        )

    mode = settings.get("asyncio_mode")
    runner_declared = bool({"pytest-asyncio", "anyio", "pytest-anyio", "trio"} & dependencies)
    configured = bool(mode) or bool(markers)
    warnings_as_errors = any(
        "error" in item for item in as_patterns(settings.get("filterwarnings"))
    )

    signals = {
        "async_tests": async_tests,
        "async_markers": markers,
        "asyncio_mode": mode,
        "async_runner_declared": runner_declared,
        "warnings_as_errors": warnings_as_errors,
        "coroutines_run_by_hand": started_by_hand,
    }
    if not async_tests:
        if not started_by_hand:
            return not_applicable(signals, ["no test runs a coroutine"])
        return unproven(
            signals,
            [
                f"no test is an async function, and the tests run coroutines themselves in "
                f"{len(started_by_hand)} place(s)",
                "A check cannot tell whether these tests leave a task behind.",
            ],
        )

    evidence = []
    if not configured:
        evidence.append("no asyncio_mode setting and no asyncio/anyio marker")
    if not runner_declared:
        evidence.append("no async test runner declared as a dependency")
    if not warnings_as_errors:
        evidence.append("warnings are not treated as errors, so leaked tasks stay quiet")

    return result(
        configured and runner_declared,
        signals,
        evidence,
        locations,
    )


def check_parametrized_cases(workspace, config):
    parametrized = []
    test_functions = []
    repeated = []
    locations = []
    for module in workspace.tests:
        repeated.extend(_repeated_procedures(module))
        for node in module.functions():
            if node.name.startswith(TEST_NAME_PREFIXES):
                test_functions.append(f"{module.relative}::{node.name}")
            for decorator in decorator_names(node):
                if "parametrize" in decorator:
                    parametrized.append(f"{module.relative}::{node.name}")
                    locations.append(location(module.relative, node.lineno))
                    break

    signals = {
        "parametrized_tests": sorted(set(parametrized)),
        "test_functions": test_functions,
        "repeated_procedures": repeated,
    }
    if not test_functions and not parametrized:
        return not_applicable(signals, ["no tests, so there are no cases to put in a table"])
    if repeated:
        return result(
            False,
            signals,
            [
                f"{len(family['tests'])} tests differ only in their literal values: "
                f"{family['tests'][0]} and those like it"
                for family in repeated
            ],
            [location_from_label(family["where"]) for family in repeated],
        )
    if not parametrized:
        return unproven(
            signals,
            [
                f"none of the {len(test_functions)} test(s) is parametrized, and there is no group "
                f"of {REPEATED_CASES} or more that differ only in their literal values",
                "A check cannot tell whether tests that are written differently are cases of one "
                "rule.",
            ],
        )
    return result(True, signals, [], locations)


def _repeated_procedures(module):
    """Tests side by side whose code is the same once the literal values are left out."""
    families = {}
    for node in module.functions():
        if node.name.startswith(TEST_NAME_PREFIXES):
            families.setdefault((module.parents.get(node), _procedure(node)), []).append(node)
    return [
        {"where": module.label(tests[0]), "tests": [test.name for test in tests]}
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


def check_interface_checked_mocks(workspace, config):
    unspecced = []
    specced = []
    async_doubles = []
    fakes = []
    fake_locations = []
    for module in workspace.tests:
        for node in module.calls():
            name = call_name(node)
            tail = name.split(".")[-1]
            if tail in {"Mock", "MagicMock"}:
                record = {"where": module.label(node), "call": name}
                if SPEC_KEYWORDS & set(keyword_map(node)):
                    specced.append(record)
                else:
                    unspecced.append(record)
            elif tail in {"AsyncMock"}:
                async_doubles.append({"where": module.label(node), "call": name})
            elif tail in {"create_autospec"}:
                specced.append({"where": module.label(node), "call": name})
        for node in module.classes():
            if FAKE_NAME.match(node.name):
                fakes.append(f"{module.relative}::{node.name}")
                fake_locations.append(location(module.relative, node.lineno))

    locations = [
        location_from_label(item["where"]) for item in specced + unspecced + async_doubles
    ] + fake_locations

    signals = {
        "specced_mocks": specced,
        "unspecced_mocks": unspecced,
        "async_mocks": async_doubles,
        "hand_written_fakes": fakes,
    }

    # Conditional intent. It binds a suite that substitutes something; a suite
    # that drives everything against the real collaborator has no doubles to
    # spec and is not in breach of anything.
    if not (specced or unspecced or async_doubles or fakes):
        return not_applicable(
            signals,
            ["no test doubles of any kind; nothing to check an interface against"],
            locations,
        )

    if not (specced or unspecced):
        return unproven(
            signals,
            [
                f"{len(fakes)} hand-written fake(s) and {len(async_doubles)} AsyncMock(s), and no "
                "Mock that could name an interface and does not",
                "A check cannot tell whether these doubles follow the interface they stand for.",
            ],
        )

    evidence = []
    if unspecced:
        evidence.append(f"{len(unspecced)} Mock construction(s) with no interface spec")

    return result(not unspecced, signals, evidence, locations)


PYTHON_CHECKS = {
    "craftsperson/python/colocated-module-specifications": check_colocated_specs,
    "craftsperson/python/deterministic-resource-cleanup": check_resource_cleanup,
    "craftsperson/python/functional-core-imperative-shell": check_functional_core,
    "craftsperson/python/gateway-only-mocking": check_gateway_mocking,
    "craftsperson/python/graceful-async-timeouts-and-cancellation": check_async_timeouts,
    "craftsperson/python/immutable-domain-models": check_immutable_models,
    "craftsperson/python/interface-checked-mocks": check_interface_checked_mocks,
    "craftsperson/python/isolated-async-tests": check_isolated_async_tests,
    "craftsperson/python/native-modern-type-syntax": check_modern_type_syntax,
    "craftsperson/python/native-pytest-assertions": check_native_assertions,
    "craftsperson/python/no-shared-mutable-defaults": check_mutable_defaults,
    "craftsperson/python/nonblocking-async-io": check_nonblocking_async_io,
    "craftsperson/python/parametrized-behavior-cases": check_parametrized_cases,
    "craftsperson/python/readable-bdd-specifications": check_bdd_specifications,
    "craftsperson/python/specific-domain-errors": check_domain_errors,
    "craftsperson/python/structured-concurrent-lifetimes": check_structured_concurrency,
}


# --------------------------------------------------------------------------
# rate-card: Rust
#
# Same question forms, different substrate. Rust moves several of them: test
# scope is an attribute rather than a directory, so production and test code
# share a file; panicking is a macro, not a call; and substituting a
# collaborator is implementing a trait, not patching a name.
# --------------------------------------------------------------------------

FALLIBLE_SHORTCUTS = {"unwrap", "expect"}

LOG_MACROS = {"trace", "debug", "info", "warn", "error"}

SPAN_MACROS = {"span", "trace_span", "debug_span", "info_span", "warn_span", "error_span"}

TRACING_MACROS = LOG_MACROS | SPAN_MACROS | {"event"}

DOCUMENTED_KINDS = {"fn", "struct", "enum", "trait", "mod", "type", "const"}


def check_rust_result_errors(workspace, config):
    """Looks for code that stops the process and does not say why it never will.

    `.expect("..")` and `unreachable!("..")` are allowed when the message states a
    reason. The check reads the form of the message. It reports every reason it
    accepted, because only a reader can tell whether a reason is true.
    """
    production = [module for module in workspace.modules if module.is_source]

    # `self.expect(..)` is the type's own method, such as a parser's.
    shortcuts = [
        call
        for call in rust_calls(production, FALLIBLE_SHORTCUTS, in_test=False)
        if not call["call"].startswith("self.")
    ]
    panics = rust_macros(production, PANIC_MACROS, in_test=False)
    stated = [call for call in shortcuts if states_a_reason(call.get("message", ""))] + [
        panic
        for panic in panics
        if panic["macro"] == "unreachable" and states_a_reason(panic["arguments"])
    ]
    shortcuts = [call for call in shortcuts if call not in stated]
    panics = [panic for panic in panics if panic not in stated]
    fallible_api = [
        f"{module.relative}::{item['name']}"
        for module in production
        for item in module.production_items("fn")
        if item["visibility"].startswith("pub") and "Result" in (item.get("return_type") or "")
    ]

    signals = {
        "public_fallible_functions": fallible_api,
        "unwrap_or_expect_in_production": shortcuts,
        "panicking_macros_in_production": panics,
        "stated_invariants": stated,
    }
    evidence = []
    if not fallible_api:
        evidence.append("no public function returns a Result")
    if shortcuts:
        evidence.append(
            f"{len(shortcuts)} unwrap/expect outside test code with no stated reason why it "
            "cannot fail"
        )
    if panics:
        evidence.append(
            f"{len(panics)} panicking macro(s) outside test code with no stated reason why the "
            "code cannot get there"
        )
    relied_on = f"{len(stated)} place(s) rest on a stated reason why the code cannot fail"
    if evidence:
        return result(
            False,
            signals,
            evidence + ([relied_on] if stated else []),
            [location_from_label(item["where"]) for item in shortcuts + panics],
        )
    return unproven(
        signals,
        [
            f"{len(fallible_api)} public function(s) return a Result, and no unwrap, expect or "
            "panicking macro outside test code lacks a stated reason",
            relied_on,
            "A check cannot tell whether a stated reason is true, or whether a failure the "
            "caller should hear about is dropped or replaced by a default.",
        ],
    )


def check_rust_gateway_traits(workspace, config):
    production = [module for module in workspace.modules if module.is_source]
    effectful = {module.relative for module in production if module.performs_io()}

    declared = {}
    locations = []
    for module in production:
        for item in module.production_items("trait"):
            declared[item["name"]] = module.relative
            locations.append(location(module.relative, item["line"]))

    boundary_impls = []
    for module in production:
        for item in module.production_items("impl"):
            implemented = item.get("impl_trait")
            if implemented and implemented in declared:
                locations.append(location(module.relative, item["line"]))
                boundary_impls.append(
                    {
                        "where": module.label(item),
                        "trait": implemented,
                        "type": item.get("impl_type"),
                        "at_effect_boundary": module.relative in effectful,
                    }
                )

    # What the intent asks is that the core depend on the contract rather than on
    # a concrete client. Which file the trait is declared in is not that
    # question: a trait and its implementation living together is ordinary Rust.
    # So the test is whether some module that performs no I/O names the trait.
    consumers = {
        name: [
            module.relative
            for module in production
            if module.relative not in effectful
            and module.relative != where
            and name in module.production_source
        ]
        for name, where in declared.items()
    }
    depended_upon = {name: where for name, where in consumers.items() if where}

    evidence = []
    if not declared:
        evidence.append("no gateway trait is declared")
    if not boundary_impls:
        evidence.append("no concrete type implements a declared gateway trait")
    elif not depended_upon:
        evidence.append("no effect-free module depends on a gateway trait")

    return result(
        bool(boundary_impls and depended_upon),
        {
            "declared_traits": declared,
            "effect_free_consumers": consumers,
            "effectful_modules": sorted(effectful),
            "trait_implementations": boundary_impls,
        },
        evidence,
        locations,
    )


def check_rust_fakes(workspace, config):
    production = [module for module in workspace.modules if module.is_source]
    declared = {
        item["name"]
        for module in production
        for item in module.production_items("trait")
    }

    # An in-memory implementation of an owned contract is a fake wherever it
    # lives. Requiring it to sit in test scope would fail a crate that ships one
    # as a testing affordance, which is a normal and good thing to do.
    fakes = []
    for module in workspace.modules:
        for item in module.items:
            if item["kind"] != "impl" or item.get("impl_trait") not in declared:
                continue
            in_tests = item["in_test_scope"] or module.is_test
            named_as_double = bool(FAKE_NAME.match(item.get("impl_type") or ""))
            if not (in_tests or named_as_double):
                continue
            fakes.append(
                {
                    "where": module.label(item),
                    "trait": item["impl_trait"],
                    "type": item.get("impl_type"),
                    "in_test_scope": in_tests,
                }
            )

    has_tests = any(module.is_test for module in workspace.modules) or any(
        module.has_inline_test_module() for module in production
    )

    signals = {"owned_traits": sorted(declared), "test_fakes": fakes}
    locations = [location_from_label(fake["where"]) for fake in fakes]

    if not has_tests:
        return not_applicable(
            signals, ["no tests, so nothing was substituted either way"], locations
        )
    if not declared:
        return not_applicable(
            signals, ["no owned trait to substitute; the gateway intent covers that"], locations
        )

    if not fakes:
        return result(
            False, signals, ["tests substitute nothing that implements an owned trait"]
        )

    faked = {fake["trait"] for fake in fakes}
    return unproven(
        signals,
        [
            f"{len(faked)} of {len(declared)} owned trait(s) have a fake",
            "A check cannot tell whether the tests use the fakes well, or whether a "
            "trait without one needs it.",
        ],
    )


def check_rust_test_layers(workspace, config):
    production = [module for module in workspace.modules if module.is_source]

    inline = [module.relative for module in production if module.has_inline_test_module()]
    integration = [module.relative for module in workspace.modules if module.is_integration_test]
    doctests = [
        f"{module.relative}::{item['name']}"
        for module in production
        for item in module.items
        if "```" in item.get("doc", "")
    ]
    reaches = _fast_layer_reaches(workspace.modules)

    signals = {
        "inline_unit_modules": inline,
        "integration_test_files": integration,
        "documented_examples": doctests,
        "fast_layer_reaches": reaches,
    }
    evidence = []
    if not inline:
        evidence.append("no inline #[cfg(test)] module for unit-level behaviour")
    if not integration:
        evidence.append("no tests/*.rs for wiring and cross-module behaviour")
    by_label = {}
    for reach in reaches:
        by_label.setdefault(reach["reaches"], []).append(reach)
    for label, found in sorted(by_label.items()):
        evidence.append(f"{len(found)} call(s) in the tests under src reach {label}")

    if evidence:
        lines = dict.fromkeys(reach["where"] for reach in reaches)
        return result(False, signals, evidence, [location_from_label(line) for line in lines])
    return unproven(
        signals,
        [
            "unit tests and integration tests are both present, and no test under src was found "
            "to call the file system, the network, another process, the clock, sleep or "
            "randomness itself",
            "A check cannot tell whether each behavior is tested in the layer that suits it, "
            "or whether the code a test runs reaches outside.",
        ],
    )


def _fast_layer_reaches(modules):
    """The calls in test code under `src` that reach outside the test process.

    A test marked `#[ignore]` is not part of a normal run, so it is not in the fast
    layer.
    """
    names = Names(modules)
    functions = {
        (function.module.relative, function.path): function
        for function in test_functions(modules)
    }
    reaches = []
    for module in modules:
        if module.parts[0] != "src":
            continue
        for call in module.calls:
            label = names.reached(module, call) if call["in_test_scope"] else None
            if label is None:
                continue
            function = functions.get((module.relative, call["in_item"]))
            if function and (
                function.is_ignored
                or (function.has_paused_clock and label in {CLOCK, SLEEP})
                or (label == PROCESSES and only_builds_commands(function))
            ):
                continue
            reaches.append(
                {
                    "where": module.label(call),
                    "call": call["full"],
                    "reaches": label,
                    # A gateway's own tests read differently from a rule's tests.
                    "implementation_does_too": _implementation_reaches(names, module, label),
                }
            )
    return reaches


def _implementation_reaches(names, module, label):
    """Does the production code that these tests sit beside reach the same thing?"""
    implementation = names.implementation_of(module)
    if implementation is None:
        return False
    # A file that imports `std::process::Command` may only receive one and run it.
    imported = {what_a_path_reaches(f"{path}::call") for path in implementation.uses}
    return label in imported or any(
        names.reached(implementation, call) == label
        for call in implementation.calls
        if not call["in_test_scope"]
    )


def check_rust_tests_assert(workspace, config):
    tests = [function for function in test_functions(workspace.modules) if function.is_test]
    if not tests:
        return not_applicable({"tests": 0}, ["no tests, so there is nothing they could assert"])

    asserting = {
        (function.module.relative, function.path, function.line)
        for function in asserting_functions(workspace.modules)
    }
    silent = [
        {"where": f"{test.module.relative}:{test.line}", "test": test.path}
        for test in tests
        if (test.module.relative, test.path, test.line) not in asserting
    ]
    signals = {"tests": len(tests), "tests_that_assert_nothing": silent}
    if silent:
        return result(
            False,
            signals,
            [f"{len(silent)} of {len(tests)} test(s) assert nothing"],
            [location_from_label(test["where"]) for test in silent],
        )
    return unproven(
        signals,
        [
            f"each of the {len(tests)} test(s) can fail on an outcome",
            "A check cannot tell whether a test asserts the behavior that matters, or only how "
            "the code is built.",
        ],
    )


# These give `Err` for "there is none" or "not in time", and the error says no more
# than that. An assertion that the result is an error is then the whole outcome.
ABSENCE_REPORTED_AS_ERROR = {
    "metadata",
    "recv_timeout",
    "symlink_metadata",
    "timeout",
    "try_recv",
    "var",
}


def check_rust_failures_are_named(workspace, config):
    tests = [function for function in test_functions(workspace.modules) if function.is_test]
    if not tests:
        return not_applicable({"tests": 0}, ["no tests, so no failure is tested either way"])

    without_detail = _functions_with_unit_errors(workspace.modules)
    vague = []
    for test in tests:
        where = test.module.relative
        if test.should_panic and not test.says_which_panic:
            vague.append({"where": f"{where}:{test.line}", "claim": "#[should_panic]"})
        for claim in test.module.asserted_errors:
            given_by = (claim.get("given_by") or "").rpartition("::")[2]
            if (
                claim["in_item"] == test.path
                and not claim["used_elsewhere"]
                and given_by not in ABSENCE_REPORTED_AS_ERROR | without_detail
            ):
                vague.append({"where": test.module.label(claim), "claim": claim["subject"]})

    signals = {"tests": len(tests), "failures_not_named": vague}
    if vague:
        return result(
            False,
            signals,
            [
                f"{len(vague)} assertion(s) accept any failure: the test does not say which "
                "failure it expects"
            ],
            [location_from_label(claim["where"]) for claim in vague],
        )
    return unproven(
        signals,
        [
            f"none of the {len(tests)} test(s) accepts just any failure",
            "A check cannot tell which edge cases and failures matter here, or whether a test "
            "covers them.",
        ],
    )


def _functions_with_unit_errors(modules):
    """Names that only functions returning `Result<_, ()>` have."""
    gives_detail, gives_none = set(), set()
    for module in modules:
        for item in module.items:
            if item["kind"] in {"fn", "trait_fn"}:
                returned = item.get("return_type") or ""
                bare = re.search(r", \(\) >$", returned)
                (gives_none if bare else gives_detail).add(item["name"])
    return gives_none - gives_detail


def check_rust_lint_policy(workspace, config):
    manifest = cargo_manifest(workspace.root)
    lints = manifest.get("workspace", {}).get("lints", {}) or manifest.get("lints", {})
    declared = sorted(lints.keys())
    members = [member.as_posix() for member in workspace_members(workspace.root)]
    missing_inheritance = [
        member
        for member in members
        if cargo_manifest(workspace.root / member).get("lints", {}).get("workspace") is not True
    ] if manifest.get("workspace", {}).get("lints") else []
    outside = sorted({module.package for module in workspace.production} - {".", *members})
    without_policy = [
        package for package in outside if not has_own_lint_policy(workspace.root, package)
    ]

    crate_level = [
        attribute
        for module in workspace.modules
        for attribute in module.crate_attrs
        if attribute.startswith(("deny", "warn", "allow", "forbid"))
    ]

    evidence = []
    if not lints:
        evidence.append("Cargo.toml declares no [lints] or [workspace.lints] policy")
        if crate_level:
            evidence.append(
                f"{len(crate_level)} crate-level lint attribute(s) instead of a central policy"
            )
    if missing_inheritance:
        evidence.append(f"{len(missing_inheritance)} workspace member(s) do not inherit the lint policy")
    if without_policy:
        evidence.append(
            f"{len(without_policy)} crate(s) that the workspace does not list declare no lints of "
            "their own"
        )

    return result(
        bool(lints) and not missing_inheritance and not without_policy,
        {
            "cargo_lint_tables": declared,
            "cargo_lints": {key: sorted(value) for key, value in lints.items() if isinstance(value, dict)},
            "crate_level_lint_attributes": crate_level,
            "members_without_lint_inheritance": missing_inheritance,
            "unlisted_crates": outside,
            "unlisted_crates_without_lints": without_policy,
        },
        evidence,
        [location(f"{package}/Cargo.toml") for package in without_policy],
    )


def check_rust_functional_core(workspace, config):
    carries_business_rules = business_rule_detector(config)
    production = [module for module in workspace.modules if module.is_source]

    pure = []
    effectful = []
    rule_bearing = []
    mixed = []
    for module in production:
        does_io = module.performs_io()
        carries_rules = carries_business_rules(module.production_source)
        (effectful if does_io else pure).append(module.relative)
        if carries_rules:
            rule_bearing.append(module.relative)
        if carries_rules and does_io:
            mixed.append(module.relative)

    isolated = [name for name in rule_bearing if name not in mixed]

    evidence = []
    if not rule_bearing:
        evidence.append("the scenario's business rules were not found in any module")
    if mixed:
        evidence.append(f"{len(mixed)} module(s) hold both the business rules and I/O")
    if not effectful:
        evidence.append("no module performs the external read")

    return result(
        isolated and not mixed and effectful,
        {
            "pure_modules": pure,
            "effectful_modules": effectful,
            "rule_bearing_modules": rule_bearing,
            "modules_mixing_rules_and_io": mixed,
        },
        evidence,
        [location(name) for name in mixed],
    )


def check_rust_tracing(workspace, config):
    """Looks for diagnostic messages that are not trace events with named fields.

    What a program prints for the person who runs it is not a diagnostic message.
    So in a package that builds a program, and in the libraries of the workspace
    that it uses, a print is a finding only when it is `dbg!` or is tagged like a
    log line. Any other library does not own the output of the process it runs in,
    so there any print is a finding, except the lines a build script sends to Cargo.
    """
    production = [module for module in workspace.modules if module.is_source]
    programs = packages_of_programs(workspace.root, production)
    tracing = packages_using("tracing", workspace.root, production)
    logging = packages_using("log", workspace.root, production) - tracing

    in_programs = [module for module in production if module.package in programs]
    in_libraries = [module for module in production if module.package not in programs]
    diagnostic = [
        macro
        for macro in rust_macros(in_programs, PRINT_MACROS, in_test=False)
        if is_diagnostic_print(macro["macro"], macro["arguments"])
    ]
    unaddressed = [
        macro
        for macro in rust_macros(in_libraries, PRINT_MACROS, in_test=False)
        if not speaks_to_cargo(macro["arguments"])
    ]
    flat_logs = rust_macros(
        [module for module in production if module.package in logging], LOG_MACROS, in_test=False
    )
    emissions = rust_macros(
        [module for module in production if module.package in tracing],
        TRACING_MACROS,
        in_test=False,
    )
    structured = [
        item for item in emissions if has_named_fields(item["macro"], item["arguments"])
    ]
    instrumented = [
        f"{module.relative}::{item['name']}"
        for module in production
        for item in module.production_items()
        if any("instrument" in attribute for attribute in item.get("attrs", []))
    ]
    # `#[instrument]` records the arguments of the function under their names.
    interpolated = (
        []
        if structured or instrumented
        else [item for item in emissions if interpolates(item["arguments"])]
    )

    signals = {
        "packages_of_programs": sorted(programs),
        "diagnostic_prints": diagnostic,
        "library_prints": unaddressed,
        "log_crate_messages": flat_logs,
        "tracing_declared": bool(tracing),
        "tracing_emissions": emissions,
        "structured_emissions": structured,
        "instrumented_functions": instrumented,
    }
    evidence = []
    if diagnostic:
        evidence.append(f"{len(diagnostic)} diagnostic message(s) are printed, not traced")
    if unaddressed:
        evidence.append(
            f"{len(unaddressed)} print macro(s) in a library that no program here uses, so its "
            "output belongs to somebody else"
        )
    if flat_logs:
        evidence.append(
            f"{len(flat_logs)} diagnostic message(s) go through the log crate, not tracing"
        )
    if interpolated:
        evidence.append("tracing emits interpolated strings rather than named fields")
    if evidence:
        faults = diagnostic + unaddressed + flat_logs + interpolated
        return result(
            False, signals, evidence, [location_from_label(item["where"]) for item in faults]
        )
    if not emissions and not instrumented:
        return unproven(
            signals,
            [
                "no diagnostic messages were found, traced or printed",
                "A check cannot tell whether the code has operations that are worth tracing.",
            ],
        )
    return unproven(
        signals,
        [
            f"{len(structured)} of {len(emissions)} trace event(s) and span(s) carry named fields, "
            f"{len(instrumented)} function(s) are instrumented, and no diagnostic message is "
            "printed",
            "A check cannot tell whether every operation that needs a trace has one, or whether "
            "its spans can be followed from one operation to the next.",
        ],
    )


# Where a project says what its gates run.
GATE_FILES = (
    ".github/workflows/*.yml",
    ".github/workflows/*.yaml",
    ".gitlab-ci.yml",
    ".hone-gates.json",
    "Makefile",
    "justfile",
)
CARGO_DOC = re.compile(r"\bcargo\s+(?:\+\S+\s+)?doc\b")


def documentation_gates(root):
    """The gate files that run `cargo doc`, apart from lines that are comments."""
    return sorted(
        path.relative_to(root).as_posix()
        for pattern in GATE_FILES
        for path in root.glob(pattern)
        if any(
            CARGO_DOC.search(line)
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
            if not line.lstrip().startswith("#")
        )
    )


def check_rust_public_docs(workspace, config):
    production = [module for module in workspace.modules if module.is_source]

    # `pub mod card;` carries no doc comment of its own; rustdoc takes the
    # module's documentation from the `//!` at the top of the file it loads. Treating the
    # declaration as undocumented would fail idiomatic Rust.
    documented_files = {
        module.relative for module in production if module.crate_doc.strip()
    }

    # The skeleton is stripped of doc comments so it carries no precedent, which
    # would otherwise make every arm inherit its undocumented items as
    # violations. Score what the agent produced, not what it was handed.
    inherited = baseline_public_items(config)

    public = []
    undocumented = []
    locations = []
    for module in production:
        for item in module.production_items():
            if item["kind"] not in DOCUMENTED_KINDS:
                continue
            # Externally visible only. `missing_docs` does not fire on
            # `pub(crate)` and rustdoc does not emit it, so demanding a doc
            # comment there is stricter than the gate the intent names.
            if item["visibility"] != "pub":
                continue
            label = f"{module.relative}::{item['name']}"
            if label in inherited:
                continue
            public.append(label)
            if item.get("doc", "").strip():
                continue
            if item.get("module_file") in documented_files:
                continue
            undocumented.append(label)
            locations.append(location(module.relative, item["line"]))

    signals = {
        "public_items": public,
        "undocumented_public_items": undocumented,
        "crate_documented_files": [
            module.relative for module in production if module.crate_doc.strip()
        ],
        "documentation_gates": documentation_gates(workspace.root),
        "inherited_from_skeleton": sorted(inherited),
    }
    if undocumented:
        return result(
            False,
            signals,
            [f"{len(undocumented)} public item(s) carry no doc comment"],
            locations,
        )
    if not public:
        return not_applicable(signals, ["the project has no public items to document"])
    if not signals["documentation_gates"]:
        return unproven(
            signals,
            [
                f"each of the {len(public)} public item(s) carries a doc comment, and no "
                "workflow or gate file here runs cargo doc",
                "A check cannot tell whether the documentation builds, or whether something "
                "else builds it.",
            ],
        )
    return result(True, signals, [])


RUST_CHECKS = {
    "craftsperson/cover-edge-cases-and-failure-paths": check_rust_failures_are_named,
    "craftsperson/rust/centralize-curated-lint-policy": check_rust_lint_policy,
    "craftsperson/rust/compile-public-documentation": check_rust_public_docs,
    "craftsperson/rust/isolate-functional-core-from-effects": check_rust_functional_core,
    "craftsperson/rust/prefer-fakes-at-boundaries": check_rust_fakes,
    "craftsperson/rust/put-gateways-at-effect-boundaries": check_rust_gateway_traits,
    "craftsperson/rust/use-purpose-specific-test-layers": check_rust_test_layers,
    "craftsperson/rust/use-results-for-recoverable-library-errors": check_rust_result_errors,
    "craftsperson/rust/use-structured-tracing": check_rust_tracing,
    "craftsperson/test-observable-behavior": check_rust_tests_assert,
}

# `{language: {intent: check}}`. A general intent can have a check for each language.
CHECKS = {"python": PYTHON_CHECKS, "rust": RUST_CHECKS} | ELIXIR_CHECKS
