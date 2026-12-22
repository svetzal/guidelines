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

from .predicates import (
    MissingSetting,
    as_patterns,
    business_rule_detector,
    call_name,
    calls_to,
    class_shape,
    declared_dependencies,
    declared_requires_python,
    decorator_names,
    defaults,
    guarded_by_call,
    in_async_context,
    is_function,
    is_mutable_default,
    keyword_map,
    location,
    location_from_label,
    not_applicable,
    result,
    tool_config,
    unparse,
    unproven,
    within,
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


# `{intent: check}`.
CHECKS = {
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
