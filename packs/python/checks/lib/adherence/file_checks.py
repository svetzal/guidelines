"""The checks on the files that describe a project: its packages, its Python and its folders."""

import ast
import re

from .gate_checks import project_of, pyproject_place
from .gate_verdict import Project
from .ignored_files import is_ignored
from .manifest import Lock, Manifest, Requirement, lowest_python, normal, read_lock
from .predicates import (
    declared_requires_python,
    judged,
    location,
    not_applicable,
    question,
    tool_config,
)

OLDEST = (3, 11)


# --- uv.lock ------------------------------------------------------------------------------


def check_lockfile(workspace, config):
    """uv/commit-cross-platform-lockfile and uv/mutate-dependencies-through-uv"""
    manifest = Manifest(workspace)
    if not manifest.project:
        return not_applicable({}, ["pyproject.toml describes no project, so there is no lock"])
    repository = workspace.repository
    path = repository.nearest("uv.lock")
    signals = {"lock": path}
    if path is None:
        fault = (
            "there is no uv.lock here or in the repository above",
            [location("pyproject.toml")],
        )
        return judged(signals, [fault], [], [])
    faults = []
    if is_ignored(repository, path):
        faults.append(("git ignores uv.lock, so nobody else gets it", _place_of(repository, path)))
    lock = read_lock(repository.read(path) or "", manifest.project.get("name"))
    stale = [] if lock is None else _stale(manifest, lock)
    signals["differences"] = stale
    if stale:
        text = f"uv.lock was not made for this pyproject.toml: {'; '.join(stale[:6])}"
        faults.append((text, [location("pyproject.toml")]))
    said = (
        "uv.lock has the same dependencies as pyproject.toml"
        if lock is not None and lock.made_for is not None
        else "uv.lock is there. It does not say what this project asks for in a way that this "
        "check can read"
    )
    return judged(
        signals,
        faults,
        [],
        [said, "A check cannot tell whether `uv sync` leaves it as it is, or who changed it."],
    )


def _place_of(repository, path: str) -> list[dict]:
    """A location cannot be above the project."""
    project = repository.project
    if project and not path.startswith(f"{project}/"):
        return []
    return [location(path[len(project) :].lstrip("/"))]


def _stale(manifest: Manifest, lock: Lock) -> list[str]:
    if lock.made_for is None:
        return []
    wanted = {(one.name, one.versions) for one in manifest.requirements}
    names = {name for name, _ in wanted}
    locked = {name for name, _ in lock.made_for}
    own = normal(str(manifest.project.get("name", "")))
    found = [f"{name} is not in it" for name in sorted(names - locked - {own})]
    found += [f"{name} is still in it" for name in sorted(locked - names - {own})]
    for name in sorted(names & locked - {own}):
        ours = {versions for one, versions in wanted if one == name}
        theirs = {versions for one, versions in lock.made_for if one == name}
        if ours != theirs:
            found.append(f"{name} has other versions there")
    return found


# --- Python -------------------------------------------------------------------------------


def check_pinned_python(workspace, config):
    """uv/pin-python-runtime"""
    if not Manifest(workspace).exists:
        return not_applicable({}, ["there is no pyproject.toml, so uv manages no project here"])
    repository = workspace.repository
    path = repository.nearest(".python-version")
    if path is None:
        text = "there is no .python-version here or in the repository above, so nothing pins Python"
        return judged({"pin": None}, [(text, [location("pyproject.toml")])], [], [])
    lines = [line.strip() for line in (repository.read(path) or "").splitlines()]
    pin = next((line for line in lines if line and not line.startswith("#")), "")
    requires = declared_requires_python(workspace)
    signals = {"pin": pin, "requires_python": requires}
    place = _place_of(repository, path)
    faults = []
    if is_ignored(repository, path):
        faults.append(("git ignores .python-version, so nobody else gets it", place))
    version = re.search(r"(?:^|\D)(3)\.(\d+)", pin)
    if version is None:
        faults.append((f".python-version has {pin or 'nothing'}, which is no version", place))
    elif not _is_in((int(version[1]), int(version[2])), requires):
        text = f".python-version has {pin}, and pyproject.toml asks for {requires}"
        faults.append((text, place))
    said = f".python-version has {pin}, which is good for requires-python"
    limit = "A check cannot tell which Python runs the commands of the project."
    return judged(signals, faults, [], [said, limit])


def _is_in(version: tuple[int, int], requires: str | None) -> bool:
    """Whether a minor version is good. A patch version is not looked at."""
    lowest = lowest_python(requires)
    if lowest is not None and version < lowest:
        return False
    for part in (requires or "").split(","):
        match = re.fullmatch(r"\s*(<|<=|==)\s*(\d+)(?:\.(\d+))?(\.[\d*]+)?\s*", part)
        if match is None:
            continue
        end = (int(match[2]), int(match[3] or 0))
        is_whole = match[4] in {None, ".0"}
        if match[1] == "<" and (version > end or (version == end and is_whole)):
            return False
        if match[1] != "<" and version > end:
            return False
    return True


def check_python_baseline(workspace, config):
    """uv/preserve-python-311-baseline"""
    manifest = Manifest(workspace)
    if not manifest.exists:
        return not_applicable({}, ["there is no pyproject.toml, so no baseline is declared"])
    requires = declared_requires_python(workspace)
    lowest = lowest_python(requires)
    faults = []
    if lowest is None:
        text = "pyproject.toml has no requires-python with a lowest version"
        faults.append((text, [pyproject_place(manifest, "requires-python")]))
    elif lowest < OLDEST:
        text = f"requires-python is {requires}, which lets in Python before 3.11"
        faults.append((text, [pyproject_place(manifest, "requires-python")]))
    project = project_of(workspace)
    old = [(source, text) for source, text in project.gates.versions if _is_old(text)]
    if old:
        shown = ", ".join(sorted({f"{text} ({source})" for source, text in old}))
        faults.append(
            (f"a workflow uses Python before 3.11: {shown}", project.places(one for one, _ in old))
        )
    shims = [found for module in workspace.modules for found in _shims_in(module)]
    if shims:
        kinds = ", ".join(sorted({kind for kind, _ in shims}))
        text = f"{len(shims)} place(s) are there only for Python before 3.11: {kinds}"
        faults.append((text, [place for _, place in shims]))
    unknown = sorted({text for _, text in project.gates.versions if not re.search(r"\d", text)})
    signals = {
        "requires_python": requires,
        "versions_in_workflows": [text for _, text in project.gates.versions],
        "older_python_only": [f"{place['path']}:{place['line']}" for _, place in shims],
    }
    notes = [f"This check cannot follow the version {', '.join(unknown)}"] if unknown else []
    said = f"requires-python is {requires}, and nothing that this check knows is for older versions"
    limit = "A check cannot know every way to write code for an older version of Python."
    return judged(signals, faults, [], [said, *notes, limit])


def _is_old(text: str) -> bool:
    match = re.match(r"\D*(\d+)\.(\d+)", text)
    return match is not None and (int(match[1]), int(match[2])) < OLDEST


# Packages that carry a part of a newer standard library to an older one.
BACKPORTS = {"asyncio_timeout", "async_timeout", "exceptiongroup", "taskgroup", "tomli"}


def _shims_in(module) -> list[tuple[str, dict]]:
    found = []
    for node in ast.walk(module.tree):
        kind = _shim_kind(module, node)
        if kind:
            found.append((kind, location(module.relative, node.lineno)))
    return found


def _shim_kind(module, node: ast.AST) -> str | None:
    """Ruff refuses a look at `sys.version_info` that is always true or false (UP036)."""
    if isinstance(node, ast.ImportFrom) and node.module == "__future__":
        is_annotations = any(alias.name == "annotations" for alias in node.names)
        return "`from __future__ import annotations`" if is_annotations else None
    if isinstance(node, ast.Import) and {one.name for one in node.names} & BACKPORTS:
        return "a backport"
    if isinstance(node, ast.ImportFrom) and node.module in BACKPORTS and not node.level:
        return "a backport"
    return None


# --- Files and folders --------------------------------------------------------------------


def check_scaffold(workspace, config):
    """uv/initialize-projects-with-uv"""
    if not Manifest(workspace).exists:
        return not_applicable({}, ["there is no pyproject.toml, so uv manages no project here"])
    repository = workspace.repository
    missing = [
        name for name in (".python-version", ".gitignore") if repository.nearest(name) is None
    ]
    if not _readme_of(workspace):
        missing.append("README.md")
    if not workspace.production:
        missing.append("a module to start from")
    faults = []
    if missing:
        text = f"the project lacks what `uv init` makes: {', '.join(missing)}"
        faults.append((text, [location("pyproject.toml")]))
    said = "pyproject.toml, .python-version, .gitignore, a README and a module are there"
    limit = "A check cannot tell whether the module runs, or how the project was started."
    return judged({"missing": missing}, faults, [], [said, limit])


def _readme_of(workspace) -> list[str]:
    return [path for path in workspace.files if re.fullmatch(r"(?i)readme(?:\.\w+)?", path)]


NOT_PACKAGES = {
    "benchmarks",
    "docs",
    "examples",
    "experiments",
    "scripts",
    "test",
    "tests",
    "tools",
}


def check_src_layout(workspace, config):
    """conventional-src-project-layout"""
    manifest = Manifest(workspace)
    if not manifest.is_package:
        return not_applicable({}, ["the project is no package, so nothing is installed from it"])
    in_src = [module.relative for module in workspace.production if module.parts[0] == "src"]
    at_root = sorted(
        {
            module.parts[0]
            for module in workspace.production
            if len(module.parts) > 1
            and module.parts[0] not in NOT_PACKAGES | {"src"}
            and "test" not in module.parts[0]
            and f"{module.parts[0]}/__init__.py" in workspace.files
        }
    )
    signals = {"modules_in_src": len(in_src), "packages_beside_src": at_root}
    faults = []
    if at_root and not in_src:
        text = f"the package is in {', '.join(at_root)} at the top, and not in src/"
        faults.append((text, [location(f"{name}/__init__.py") for name in at_root]))
    if not _readme_of(workspace):
        faults.append(("there is no README beside pyproject.toml", [location("pyproject.toml")]))
    questions = []
    if not any(path.startswith("docs/") for path in workspace.files):
        questions.append(
            question("There is no docs/. Look whether the project is too small to need it.", [])
        )
    said = f"{len(in_src)} module(s) of the package are in src/"
    limit = "A check cannot tell which modules are the core and which are adapters."
    return judged(signals, faults, questions, [said, limit])


# --- What the dependencies are for --------------------------------------------------------

DEVELOPMENT = re.compile(
    r"autopep8|bandit|basedpyright|black|bump2version|commitizen|coverage|factory-boy|faker"
    r"|flake8(?:-.*)?|freezegun|hypothesis|ipdb|isort|mkdocs(?:-.*)?|mkdocstrings(?:-.*)?|mypy"
    r"|nox|pip-audit|pre-commit|pydocstyle|pylint|pyright|pytest(?:-.*)?|radon|respx|ruff"
    r"|safety|sphinx(?:-.*)?|time-machine|tox|twine|types-.*|vulture|yapf|.*-stubs"
)


def _misplaced(workspace, requirements: list[Requirement]) -> list[Requirement]:
    """Tools for development that no production code imports."""
    imported = {normal(root) for module in workspace.production for root in module.imported_roots()}
    return [
        one for one in requirements if DEVELOPMENT.fullmatch(one.name) and one.name not in imported
    ]


def _role_faults(manifest: Manifest, found: list[Requirement], where: str) -> list:
    if not found:
        return []
    names = ", ".join(sorted({one.name for one in found}))
    places = [pyproject_place(manifest, one.text) for one in found]
    return [(f"{names}: only for development, and {where}", places)]


def check_development_dependencies(workspace, config):
    """isolated-development-dependencies"""
    manifest = Manifest(workspace)
    if not manifest.requirements:
        return not_applicable({}, ["pyproject.toml declares no dependency"])
    found = _misplaced(workspace, manifest.runtime)
    faults = _role_faults(manifest, found, "in what the project needs to run")
    signals = {"development_tools_at_runtime": [one.text for one in found]}
    said = "no tool for tests, linting, audits or documentation is in project.dependencies"
    limit = "A check knows the common tools. It cannot tell what every other package is for."
    return judged(signals, faults, [], [said, limit])


def check_dependency_roles(workspace, config):
    """uv/classify-dependencies-by-role"""
    manifest = Manifest(workspace)
    if not manifest.requirements:
        return not_applicable({}, ["pyproject.toml declares no dependency"])
    at_runtime = _misplaced(workspace, manifest.runtime)
    published = _misplaced(workspace, manifest.extras)
    undeclared = _undeclared(workspace, manifest)
    faults = _role_faults(manifest, at_runtime, "in what the project needs to run")
    faults += _role_faults(
        manifest, published, "in an extra, which is published. A dependency group is for these"
    )
    if undeclared:
        project = project_of(workspace)
        names = ", ".join(sorted({run.name for run in undeclared}))
        faults.append(
            (
                f"a gate runs {names} with `uv run`, and no dependency or lock names it",
                project.places(run.source for run in undeclared),
            )
        )
    signals = {
        "development_tools_at_runtime": [one.text for one in at_runtime],
        "development_tools_in_extras": [one.text for one in published],
        "undeclared_tools": sorted({run.name for run in undeclared}),
    }
    said = "the common tools for development are in dependency groups"
    limit = "A check cannot tell whether the program needs each of its other dependencies to run."
    return judged(signals, faults, [], [said, limit])


NAMED_TOOLS = {"mypy", "pytest", "ruff", "pyright", "flake8", "mkdocs", "pip-audit", "bandit"}


def _undeclared(workspace, manifest: Manifest) -> list:
    project = project_of(workspace)
    path = workspace.repository.nearest("uv.lock")
    lock = read_lock(workspace.repository.read(path) or "", None) if path else None
    known = manifest.names | (lock.packages if lock else set())
    return [
        run
        for run in project.gates.runs
        if run.name in NAMED_TOOLS - known
        and run.starters[:1] == ("uv run",)
        and "--with" not in run.shown
    ]


# --- Versions -----------------------------------------------------------------------------

LOCKS = ("uv.lock", "poetry.lock", "pdm.lock", "Pipfile.lock", "pylock.toml")


def check_version_policy(workspace, config):
    """deployment-aware-version-constraints and uv/version-dependencies-by-artifact"""
    manifest = Manifest(workspace)
    if not manifest.runtime:
        return not_applicable({}, ["pyproject.toml declares no dependency to run with"])
    project = project_of(workspace)
    is_published = _is_published(project)
    is_application = manifest.has_commands or not manifest.is_package
    signals = {
        "is_package": manifest.is_package,
        "has_commands": manifest.has_commands,
        "is_published": is_published,
        "exact": [one.text for one in manifest.runtime if one.is_exact],
        "without_versions": [one.text for one in manifest.runtime if not one.versions],
    }
    faults: list = []
    questions: list = []
    has_lock = any(workspace.repository.nearest(name) for name in LOCKS)
    if is_application and not has_lock and not all(one.is_exact for one in manifest.runtime):
        text = "this is a program, and no lock file or exact version says what it is deployed with"
        faults.append((text, [location("pyproject.toml")]))
    if manifest.is_package:
        found = _library_findings(manifest, is_published and not is_application)
        (faults if is_published and not is_application else questions).extend(found)
    said = "the versions of the dependencies fit what the files say of the project"
    limit = "A check cannot tell whether a range has versions that do not work."
    return judged(signals, faults, [question(*one) for one in questions], [said, limit])


def _is_published(project: Project) -> bool:
    runs, _ = project.runs(
        lambda run: (
            run.name == "twine" or run.words[:2] in (["uv", "publish"], ["poetry", "publish"])
        )
    )
    return bool(runs)


def _library_findings(manifest: Manifest, is_library: bool) -> list[tuple[str, list[dict]]]:
    found = []
    for wanted, why in (
        ([one for one in manifest.runtime if one.is_exact], "asks for one exact version"),
        (
            [one for one in manifest.runtime if not one.versions and "@" not in one.text],
            "has no versions",
        ),
    ):
        if wanted:
            names = ", ".join(one.name for one in wanted)
            text = f"a requirement {why}: {names}. "
            text += (
                "A library has to say which range of versions it works with."
                if is_library
                else "Look whether other projects depend on this package."
            )
            found.append((text, [pyproject_place(manifest, one.text) for one in wanted]))
    return found


# --- Markers of tests ---------------------------------------------------------------------


def check_test_layers(workspace, config):
    """unit-integration-test-separation and uv/separate-test-layers"""
    tests = [
        module
        for module in workspace.tests
        if module.path.name not in {"__init__.py", "conftest.py"}
    ]
    if not tests:
        return not_applicable({}, ["no test modules, so there are no layers"])
    used = {name for module in workspace.tests for name in _markers_in(module)}
    named = [module for module in tests if _is_named_integration(module)]
    bare = [module for module in named if not _markers_in(module) - KNOWN_MARKERS]
    adds = [module for module in workspace.tests if "add_marker" in module.source]
    settings = tool_config(workspace, "pytest.ini_options")
    signals = {
        "markers": sorted(used),
        "integration_tests_by_name": [module.relative for module in named],
        "integration_tests_without_a_marker": [module.relative for module in bare],
        "declared_markers": str(settings.get("markers", "")),
    }
    faults: list = []
    questions: list = []
    if bare:
        text = f"{len(bare)} test module(s) are called integration tests and have no pytest marker"
        places = [location(module.relative) for module in bare]
        if adds:
            why = "A conftest.py adds markers while the tests are collected. Look whether to these."
            questions.append(question(f"{text}. {why}", places))
        else:
            faults.append((text, places))
    marks = sorted(used - KNOWN_MARKERS)
    said = f"the tests have the markers {', '.join(marks)}" if marks else "no test has a marker"
    limit = "A check cannot tell which of the other tests need something outside the process."
    return judged(signals, faults, questions, [said, limit])


KNOWN_MARKERS = {
    "anyio",
    "asyncio",
    "filterwarnings",
    "parametrize",
    "skip",
    "skipif",
    "usefixtures",
    "xfail",
}


def _markers_in(module) -> set[str]:
    """`mark.<name>` in a decorator, in `pytestmark` or anywhere else."""
    return {
        node.attr
        for node in ast.walk(module.tree)
        if isinstance(node, ast.Attribute) and ast.unparse(node.value) in {"pytest.mark", "mark"}
    }


def _is_named_integration(module) -> bool:
    folders = {"integration", "integration_tests", "integration_checks", "e2e"}
    has_tests = any(node.name.startswith(("should_", "test_")) for node in module.functions())
    is_named = re.search(r"(?:^|_)(?:integration|e2e)(?:_|$)", module.path.stem) is not None
    return has_tests and (is_named or bool(folders & set(module.parts[:-1])))
