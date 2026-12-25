#!/usr/bin/env python3
"""What several checks ask about code, and how a check gives its answer.

- `matches_symbol`, `references`: is a symbol used at all
- `ancestors`, `within`, `guarded_by_call`: is it used there
- `decorator_names`, `keyword_map`, `class_shape`: what shape does this construct have
- `tool_config`, `ini_section`, `pyproject`: what did the project declare, and where
- `judged`, `unproven`, `not_applicable`, `question`: the verdict

What only one check asks stays with that check.
"""

import ast
import configparser
import pathlib
import re
import tomllib

TEST_DIRECTORY_NAMES = {"test", "tests"}


def unparse(node):
    """Source text for a node, or an empty string when it cannot be rendered."""
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover - defensive on exotic trees
        return ""


TASK_STARTERS = {
    "asyncio.create_task",
    "asyncio.ensure_future",
    "create_task",
    "ensure_future",
    "loop.create_task",
}


class Module:
    """One parsed Python file plus the classification the checks need."""

    def __init__(self, relative, source):
        self.path = pathlib.PurePosixPath(relative)
        self.parts = self.path.parts
        self.relative = relative
        self.source = source
        self.parse_error = None
        self._parents = None
        try:
            self.tree = ast.parse(self.source)
        except SyntaxError as error:
            self.tree = ast.Module(body=[], type_ignores=[])
            self.parse_error = f"{self.relative}: {error}"

    @property
    def is_spec_named(self):
        return self.path.name.endswith("_spec.py")

    @property
    def in_test_directory(self):
        # The parts are those from the workspace on. An absolute path can pick up a
        # "tests" component from wherever the run directory happens to be.
        return any(part in TEST_DIRECTORY_NAMES for part in self.parts)

    @property
    def is_test(self):
        name = self.path.name
        return (
            self.is_spec_named
            or name.startswith("test_")
            or name.endswith("_test.py")
            or name == "conftest.py"
            or self.in_test_directory
        )

    @property
    def parents(self):
        """Child-to-parent map, built once, enabling every containment question."""
        if self._parents is None:
            self._parents = {}
            for parent in ast.walk(self.tree):
                for child in ast.iter_child_nodes(parent):
                    self._parents[child] = parent
        return self._parents

    def imported_roots(self):
        roots = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                roots.add(node.module.split(".")[0])
        return roots

    def imported_names(self):
        """Bare names introduced by `from x import y`, mapped to their origin."""
        names = {}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    names[alias.asname or alias.name] = f"{node.module}.{alias.name}"
        return names

    def classes(self):
        return [node for node in ast.walk(self.tree) if isinstance(node, ast.ClassDef)]

    def functions(self):
        return [node for node in ast.walk(self.tree) if is_function(node)]

    def calls(self):
        return [node for node in ast.walk(self.tree) if isinstance(node, ast.Call)]

    def label(self, node):
        """A stable, readable identifier for a finding."""
        line = getattr(node, "lineno", 0)
        return f"{self.relative}:{line}"


def is_function(node):
    return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))


def call_name(node):
    """The dotted callee of a Call, e.g. `asyncio.wait_for` or `AsyncMock`."""
    if not isinstance(node, ast.Call):
        return ""
    return unparse(node.func)


def matches_symbol(dotted, wanted):
    """True when a dotted reference names one of `wanted`.

    Two rules, and the second one is why this is not a substring test. A tail
    match handles the ordinary `asyncio.timeout`. A bare name matching the
    target's last segment handles `from asyncio import timeout`, which is the
    author's business and not the intent's.

    What it must never do is match any `.get` against `client.get`: a
    dictionary lookup is not an HTTP request. So the last-segment rule applies
    only when the reference is a bare name with nothing qualifying it.
    """
    segments = dotted.split(".")
    for candidate in wanted:
        target = candidate.split(".")
        if len(segments) >= len(target) and segments[-len(target) :] == target:
            return True
        if len(segments) == 1 and segments[0] == target[-1]:
            return True
    return False


def references(module, wanted):
    """Every name or attribute reference tail-matching one of `wanted`."""
    found = []
    for node in ast.walk(module.tree):
        is_name = isinstance(node, (ast.Name, ast.Attribute))
        if is_name and matches_symbol(unparse(node), wanted):
            found.append(node)
    return found


def ancestors(module, node):
    """Every enclosing node, innermost first."""
    chain = []
    parents = module.parents
    current = parents.get(node)
    while current is not None:
        chain.append(current)
        current = parents.get(current)
    return chain


def within(module, node, types):
    """Is this node lexically inside one of these node types?"""
    return any(isinstance(item, types) for item in ancestors(module, node))


def guarded_by_call(module, node, wanted):
    """Is this node inside a `with`/`async with` whose context manager is `wanted`?

    This is the containment question that timeout scopes and resource cleanup
    both reduce to: the construct exists, but it only counts where it encloses
    the operation it is supposed to bound.
    """
    for item in ancestors(module, node):
        if not isinstance(item, (ast.With, ast.AsyncWith)):
            continue
        for handler in item.items:
            if matches_symbol(unparse(handler.context_expr), wanted):
                return True
            if isinstance(handler.context_expr, ast.Call) and matches_symbol(
                call_name(handler.context_expr), wanted
            ):
                return True
    return False


def decorator_names(node):
    """Decorator source text for a definition, outermost call peeled off."""
    names = []
    for item in getattr(node, "decorator_list", []):
        names.append(unparse(item))
        if isinstance(item, ast.Call):
            names.append(unparse(item.func))
    return names


def keyword_map(node):
    """Keyword arguments of a Call, as `name -> source text`."""
    if not isinstance(node, ast.Call):
        return {}
    return {keyword.arg: unparse(keyword.value) for keyword in node.keywords if keyword.arg}


def class_shape(node):
    """The facts every class-level check wants, gathered once."""
    bases = set()
    for base in node.bases:
        text = unparse(base)
        bases.add(text)
        bases.add(text.rsplit(".", 1)[-1])
    return {
        "bases": bases,
        "decorators": decorator_names(node),
        "keywords": {
            keyword.arg: unparse(keyword.value) for keyword in node.keywords if keyword.arg
        },
        "body": "\n".join(unparse(statement) for statement in node.body),
    }


def tool_config(workspace, tool):
    """Merged configuration for a tool, from wherever a project declared it.

    `tool` names the pyproject table (`pytest.ini_options`) and the ini section
    heading is derived from its first segment, which covers the layouts Python
    projects actually use.
    """
    settings = {}
    table = tool.split(".")
    section = pyproject(workspace).get("tool", {})
    for key in table:
        section = section.get(key, {}) if isinstance(section, dict) else {}
    if isinstance(section, dict):
        settings.update(section)

    name = table[0]
    for filename, heading in (
        (f"{name}.ini", name),
        ("setup.cfg", f"tool:{name}"),
        ("tox.ini", name),
    ):
        settings.update(ini_section(workspace, filename, heading))

    return settings


def ini_section(workspace, filename, heading):
    """The settings under a heading of an ini file, or none."""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(workspace.read(filename) or "")
    except configparser.Error:
        return {}
    return dict(parser.items(heading)) if parser.has_section(heading) else {}


def pyproject(workspace):
    """What pyproject.toml says, or nothing when there is none that can be read."""
    try:
        return tomllib.loads(workspace.read("pyproject.toml") or "")
    except tomllib.TOMLDecodeError:
        return {}


class MissingSetting(Exception):
    """A check cannot decide until the project supplies a setting.

    The message is a whole sentence for the person who can fix it: the runner
    prints it as it stands, and the verifier shows it beside the intent.
    """


def business_rule_detector(config):
    """A predicate over source text: does it state the project's business rules?

    Which literals are business rules is something only the project knows, so a
    check that asks cannot decide until the project says.
    """
    pattern = config.get("business_rule_pattern")
    if not isinstance(pattern, str) or not pattern:
        raise MissingSetting(
            "This check needs to know which values in the code are business rules: set "
            "business_rule_pattern to a regular expression that matches them, such as the "
            "rates and limits the project works with."
        )
    rule = re.compile(pattern)
    minimum = config.get("business_rule_minimum_matches", 2)
    return lambda source: len(set(rule.findall(source))) >= minimum


def as_patterns(value):
    """Normalize an ini-or-TOML setting that may be a list or whitespace string."""
    if value is None:
        return []
    if isinstance(value, str):
        return value.split()
    return [str(item) for item in value]


def declared_requires_python(workspace):
    return pyproject(workspace).get("project", {}).get("requires-python")


def result(followed, signals, evidence, locations=None):
    """The shape every check returns.

    `locations` is where in the workspace the observations were made, as
    `{"path": <workspace-relative>, "line": <int>}` records (the line is
    optional), so a verifier can render the verdict the way a linter does.
    A check with no natural location leaves it empty; the verdict itself never
    depends on it.
    """
    return {
        "applicable": True,
        "followed": bool(followed),
        "signals": signals,
        "evidence": evidence,
        "locations": list(locations or []),
    }


def unproven(signals, evidence, questions=()):
    """The verdict of a check that looked for faults and found none.

    Such a check can refute an intent and cannot show that it is held, so
    `followed` is null rather than true. `evidence` says what was found and what
    a check cannot judge. There is no fault, so there is no location.

    `questions` are places that only a person can settle, each made by `question`.
    Only `evidence` is recorded, so it says the same in words.
    """
    verdict = {
        "applicable": True,
        "followed": None,
        "signals": signals,
        "evidence": evidence + [asked["text"] for asked in questions],
        "locations": [],
    }
    asked = [one for one in questions if one["locations"]]
    if asked:
        verdict["to_judge"] = asked
    return verdict


def question(text, locations):
    """One thing for a person to settle, with the places to look at."""
    return {"text": text, "locations": list(locations)}


def judged(signals, faults, questions, nothing_wrong):
    """The verdict of a check that looks for faults in code.

    `faults` are pairs of a sentence and its locations. One of them refutes the intent.
    `nothing_wrong` says what was looked at, and what a check cannot judge.
    """
    if faults:
        places = [place for _, locations in faults for place in locations]
        return result(False, signals, [text for text, _ in faults], places)
    return unproven(signals, nothing_wrong, questions)


def not_applicable(signals, evidence, locations=None):
    """The verdict for an intent this workspace never had occasion to exhibit.

    Some intents are conditional: "mock only owned boundaries" binds code that
    mocks something, and "keep specs beside the module" binds code that has
    specs. Forcing a conditional intent into a boolean scores the absence of the
    condition as a violation, which is how a suite that tested everything
    against a live server got marked down for not specifying its mocks.

    A third state keeps that honest. Not-applicable intents leave the
    denominator rather than failing, so an adherence rate always means "of the
    intents this work had occasion to exhibit".
    """
    # A verifier reads `applicable` first, so `False` here is inert: it never
    # counts as a violation and never enters an adherence denominator. It is not
    # null, because null is what an applicable check says when it found nothing
    # wrong.
    return {
        "applicable": False,
        "followed": False,
        "signals": signals,
        "evidence": evidence,
        "locations": list(locations or []),
    }


def location(path, line=None):
    """One verdict location. `line` is one-based and omitted when unknown."""
    record = {"path": path}
    if line:
        record["line"] = int(line)
    return record
