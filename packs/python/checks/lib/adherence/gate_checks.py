"""The checks on what the gates run."""

import re

from .documents import markdown_of
from .gate_verdict import Fault, Findings, Lack, Project, judge, lack_of, project_of
from .gates import Run
from .manifest import Manifest
from .predicates import ini_section, location, not_applicable, question, tool_config
from .programs import arguments_of, option_of
from .suppressions import suppression_faults, suppressions_of

LAST_RUN = "A check cannot tell whether the last run of the gate passed."


def _has_no_tests(workspace) -> bool:
    return not any(
        module.path.name not in {"__init__.py", "conftest.py"} for module in workspace.tests
    )


# --- Ruff ---------------------------------------------------------------------------------

RUFF_WITH_VALUE = {
    "--cache-dir",
    "--color",
    "--config",
    "--exclude",
    "--extend-exclude",
    "--extend-ignore",
    "--extend-select",
    "--extension",
    "--ignore",
    "--line-length",
    "--output-file",
    "--output-format",
    "--per-file-ignores",
    "--range",
    "--select",
    "--target-version",
}


def _is_ruff(run: Run, command: str) -> bool:
    return run.name == "ruff" and command in arguments_of(run.words[1:], RUFF_WITH_VALUE)[:1]


def _paths_of_ruff(run: Run) -> list[str]:
    return arguments_of(run.words[1:], RUFF_WITH_VALUE)[1:]


def _repairs(run: Run) -> bool:
    """Whether it changes the files and passes, where a gate has to refuse them."""
    if run.words[1:2] == ["format"]:
        return not {"--check", "--diff"} & set(run.words)
    fixes = bool({"--fix", "--fix-only", "--unsafe-fixes"} & set(run.words))
    return fixes and "--exit-non-zero-on-fix" not in run.words and "--diff" not in run.words


def _ruff_runs(project: Project, command: str) -> tuple[list[Run], list[Run]]:
    """The runs of Ruff that refuse, and those that come near."""
    counted, lost = project.runs(
        lambda run: _is_ruff(run, command) and project.reaches_code(run, _paths_of_ruff(run))
    )
    compares, _ = project.runs(
        lambda run: (
            run.words[:2] == ["git", "diff"] and bool({"--exit-code", "--quiet"} & set(run.words))
        )
    )
    good = [
        run for run in counted if "--exit-zero" not in run.words and (compares or not _repairs(run))
    ]
    return good, [run for run in counted if run not in good] + lost


def _why_not(runs: list[Run]) -> str:
    if any("--exit-zero" in run.words for run in runs):
        return ", which passes whatever it finds"
    return ", which repairs the files and passes" if any(map(_repairs, runs)) else ""


def _lint_lacks(project: Project) -> tuple[list[Run], list[Lack]]:
    good, near = _ruff_runs(project, "check")
    text = "no gate runs `ruff check` on the code and stops for what it finds"
    return good, [] if good else [_with_reason(text, near)]


def _format_lacks(project: Project) -> tuple[list[Run], list[Lack]]:
    good, near = _ruff_runs(project, "format")
    text = "no gate runs `ruff format --check` on the code"
    return good, [] if good else [_with_reason(text, near)]


def _with_reason(text: str, near: list[Run]) -> Lack:
    lack = lack_of(text, near)[0]
    return lack._replace(text=lack.text + _why_not(near))


def _narrowed(runs: list[Run]) -> list[str]:
    if runs and all("--select" in " ".join(run.words) for run in runs):
        return [
            "The gate gives its own `--select`, so Ruff looks for fewer rules than the settings "
            "of the project have. Look whether that is meant."
        ]
    return []


def check_lint_gate(workspace, config):
    """uv/enforce-zero-ruff-warnings"""
    if not workspace.modules:
        return not_applicable({}, ["no Python code to look at"])
    project = project_of(workspace)
    good, lacks = _lint_lacks(project)
    limit = f"{LAST_RUN} Which rules are on is for the settings of Ruff."
    return judge(project, Findings(good, lacks, limit, notes=_narrowed(good)))


def check_format_gate(workspace, config):
    """uv/require-consistent-formatting"""
    if not workspace.modules:
        return not_applicable({}, ["no Python code to look at"])
    project = project_of(workspace)
    good, lacks = _format_lacks(project)
    return judge(project, Findings(good, lacks, LAST_RUN))


def check_lint_and_format(workspace, config):
    """zero-warning-lint-and-format"""
    if not workspace.modules:
        return not_applicable({}, ["no Python code to look at"])
    project = project_of(workspace)
    linted, no_lint = _lint_lacks(project)
    formatted, no_format = _format_lacks(project)
    faults = [Fault(*fault) for fault in suppression_faults(suppressions_of(workspace))]
    findings = Findings(
        linted + formatted, no_lint + no_format, LAST_RUN, faults, _narrowed(linted)
    )
    return judge(project, findings)


# --- Tests and coverage -------------------------------------------------------------------

PYTEST_WITH_VALUE = {
    "--color",
    "--cov-config",
    "--cov-fail-under",
    "--cov-report",
    "--durations",
    "--ignore",
    "--junitxml",
    "--maxfail",
    "--tb",
    "--timeout",
    "-W",
    "-c",
    "-k",
    "-m",
    "-n",
    "-o",
    "-p",
    "-r",
}


def _pytest_words(run: Run) -> list[str] | None:
    """The options of a run of pytest, also below `coverage run -m`, or None."""
    if run.name in {"pytest", "py.test"}:
        return run.words[1:]
    if run.name == "coverage" and run.words[1:2] == ["run"] and "pytest" in run.words:
        return run.words[run.words.index("pytest") + 1 :]
    return None


def _runs_tests(run: Run) -> bool:
    words = _pytest_words(run)
    only_shows = {"--collect-only", "--co", "--version", "--help"}
    return words is not None and not only_shows & set(words)


def check_passing_tests(workspace, config):
    """uv/require-passing-tests"""
    if _has_no_tests(workspace):
        return not_applicable({}, ["no test modules, so there is nothing to run"])
    project = project_of(workspace)
    good, lost = project.runs(_runs_tests)
    lacks = [] if good else lack_of("no gate runs the tests with pytest", lost)
    parts = [run for run in good if _is_a_part(run)]
    notes = (
        ["Each run is given a part of the tests. Look whether the rest runs too."]
        if good and len(parts) == len(good)
        else []
    )
    return judge(project, Findings(good, lacks, LAST_RUN, notes=notes))


def _is_a_part(run: Run) -> bool:
    words = _pytest_words(run) or []
    return option_of(words, "-k", "-m", "--ignore", "--deselect") is not None


def check_coverage(workspace, config):
    """coverage-gated-tests and uv/enforce-coverage-threshold"""
    if _has_no_tests(workspace):
        return not_applicable({}, ["no test modules, so there is no coverage to measure"])
    project = project_of(workspace)
    settings = tool_config(workspace, "pytest.ini_options")
    own = settings.get("addopts") or ""
    options = own.split() if isinstance(own, str) else [str(option) for option in own]
    floor = _floor_in_settings(workspace)

    counted, lost = project.runs(lambda run: _measures(run, options))
    compared = [run for run in counted if _has_floor(run, options, floor)]
    reports, _ = project.runs(
        lambda run: (
            run.name == "coverage" and run.words[1:2] == ["report"] and _has_floor(run, [], floor)
        )
    )
    if counted and not compared:
        compared = reports
    text = (
        "the coverage is measured and there is no threshold, so no drop stops a gate"
        if counted
        else "no gate runs pytest and measures the coverage"
    )
    limit = f"{LAST_RUN} It cannot tell whether the tests assert what matters in edge cases either."
    lacks = [] if compared else lack_of(text, counted or lost)
    return judge(project, Findings(compared, lacks, limit))


def _measures(run: Run, options: list[str]) -> bool:
    words = _pytest_words(run)
    if words is None or not _runs_tests(run):
        return False
    if run.name == "coverage":
        return True
    return "--no-cov" not in words and any(
        re.match(r"--cov(?:=|$)", word) for word in options + words
    )


def _has_floor(run: Run, options: list[str], floor: str) -> bool:
    given = option_of(options + run.words, "--cov-fail-under", "--fail-under")
    return _is_above_zero(floor if given is None else given)


def _is_above_zero(text: str) -> bool:
    return re.fullmatch(r"\d+(?:\.\d+)?", text) is None or float(text) > 0 if text else False


def _floor_in_settings(workspace) -> str:
    """`fail_under` in the settings of coverage, or an empty text."""
    places = (
        tool_config(workspace, "coverage.report"),
        ini_section(workspace, ".coveragerc", "report"),
        ini_section(workspace, "setup.cfg", "coverage:report"),
        ini_section(workspace, "tox.ini", "coverage:report"),
    )
    return next((str(place["fail_under"]) for place in places if "fail_under" in place), "")


# --- Audit of dependencies ----------------------------------------------------------------

OTHER_AUDITS = {"grype", "osv-scanner", "safety", "snyk", "trivy"}
OTHER_AUDIT = (
    "The intent asks for `pip-audit`. Decide whether this audit does the same for this project."
)


def _is_audit(run: Run) -> bool:
    if run.name == "pip-audit":
        return not {"--dry-run", "--help", "--version"} & set(run.words)
    return run.name in OTHER_AUDITS or run.words[:2] == ["uv", "audit"]


def _audits_itself(run: Run) -> bool:
    """`uvx pip-audit` looks at the packages of its own environment, and not of the project."""
    given = {"-r", "--requirement", "--requirements", "--path", "--locked", "-l", "--local"}
    has_input = any(word.partition("=")[0] in given for word in run.words)
    has_folder = arguments_of(
        run.words[1:],
        {
            "--aliases",
            "--cache-dir",
            "--desc",
            "--format",
            "--ignore-vuln",
            "--index-url",
            "--extra-index-url",
            "--output",
            "--progress-spinner",
            "--timeout",
            "--vulnerability-service",
            "-f",
            "-o",
            "-s",
        },
    )
    is_alone = bool({"uvx", "pipx run"} & set(run.starters))
    return run.name == "pip-audit" and is_alone and not has_input and not has_folder


def check_audit(workspace, config):
    """dependency-vulnerability-audits and uv/audit-known-dependency-vulnerabilities"""
    manifest = Manifest(workspace)
    others = [path for path in workspace.files if re.fullmatch(r"requirements[^/]*\.txt", path)]
    if not manifest.requirements and not others:
        return not_applicable({}, ["no dependency is declared, so there is none to audit"])
    project = project_of(workspace)
    counted, lost = project.runs(_is_audit)
    empty = [run for run in counted if _audits_itself(run)]
    good = [run for run in counted if run not in empty]
    text = "no gate stops for a dependency with a known vulnerability"
    lacks = [] if good else lack_of(text, lost)
    if empty and not good:
        why = (
            "alone looks at the packages of its own environment, and not at those of the "
            "project: give it the locked requirements with `-r`"
        )
        lacks = [Lack(f"{empty[0]}, and `{empty[0].shown}` {why}", empty)]
    questions = []
    if good and all(run.name != "pip-audit" for run in good):
        questions.append(question(OTHER_AUDIT, project.places(run.source for run in good)))
    questions += _undocumented(project, good)
    limit = (
        f"{LAST_RUN} It cannot tell what the audit finds today, or whether each finding was "
        "resolved."
    )
    return judge(project, Findings(good, lacks, limit, questions=questions))


def _undocumented(project: Project, runs: list[Run]) -> list[dict]:
    """Findings that the audit is told to pass over, and that no document writes about."""
    named = {
        word
        for run in runs
        for before, word in zip(run.words, run.words[1:], strict=False)
        if before == "--ignore-vuln"
    } | {word.split("=", 1)[1] for run in runs for word in run.words if "--ignore-vuln=" in word}
    texts = [text for _, text in markdown_of(project)]
    silent = sorted(name for name in named if not any(name in text for text in texts))
    if not silent:
        return []
    text = (
        f"The audit passes over {', '.join(silent)}, and no Markdown file names it. Look whether "
        "a reason to accept it is written down."
    )
    return [question(text, project.places(run.source for run in runs))]


# --- Documentation ------------------------------------------------------------------------


def check_documentation_build(workspace, config):
    """synchronized-buildable-documentation and uv/keep-documentation-aligned"""
    settings = [path for path in workspace.files if re.fullmatch(r"mkdocs\.ya?ml", path)]
    if not settings:
        pages = [path for path in workspace.files if path.startswith("docs/")]
        if not any(path.endswith(".md") for path in pages):
            return not_applicable({}, ["there is no documentation that MkDocs could build"])
    project = project_of(workspace)
    good, lost = project.runs(lambda run: _builds_documentation(run))
    lacks = [] if good else lack_of("no gate runs `mkdocs build`", lost)
    if not settings and not good:
        limit = (
            "docs/ has pages and there is no mkdocs.yml, so nothing builds them. A check cannot "
            "tell whether they are meant to be built."
        )
        return judge(project, Findings([], [], limit))
    limit = f"{LAST_RUN} It cannot tell whether the pages and docstrings say what the code does."
    return judge(project, Findings(good, lacks, limit))


def _builds_documentation(run: Run) -> bool:
    return run.name == "mkdocs" and run.words[1:2] in (["build"], ["gh-deploy"])


# --- Distributions ------------------------------------------------------------------------


def check_distributions(workspace, config):
    """uv/build-standard-python-distributions"""
    if not Manifest(workspace).is_package:
        return not_applicable({}, ["the project is no package, so there is nothing to build"])
    project = project_of(workspace)
    built, lost = project.runs(lambda run: run.words[:2] == ["uv", "build"])
    whole = [run for run in built if _builds_both(built, run)]
    others, _ = project.runs(_builds_another_way)
    published, _ = project.runs(
        lambda run: (
            run.name == "twine" or run.words[:2] in (["uv", "publish"], ["poetry", "publish"])
        )
    )
    faults = []
    if others:
        shown = "; ".join(dict.fromkeys(map(str, others)))
        faults.append(
            Fault(
                f"a gate builds the distributions with another tool than `uv build`: {shown}",
                project.places(run.source for run in others),
            )
        )
    lacks = []
    if built and not whole:
        lacks = lack_of("`uv build` makes only one of the wheel and the source distribution", built)
    elif published and not built and not others:
        lacks = lack_of("a gate publishes, and no gate runs `uv build`", lost)
    limit = (
        "A check cannot tell whether the wheel and the source distribution can be installed."
        if built
        else "no gate builds or publishes the package. A check cannot tell whether "
        "`uv build` works from a clean checkout."
    )
    return judge(project, Findings(whole, lacks, limit, faults))


def _builds_both(built: list[Run], run: Run) -> bool:
    flags = {word for one in built for word in one.words} & {"--wheel", "--sdist"}
    return len(flags) != 1 or not {"--wheel", "--sdist"} & set(run.words)


def _builds_another_way(run: Run) -> bool:
    if run.name == "build" and "python -m" in run.starters:
        return True
    return run.name in {"pyproject-build", "flit"} or run.words[:2] in (
        ["poetry", "build"],
        ["pdm", "build"],
    )


# --- Type checkers ------------------------------------------------------------------------

TYPE_CHECKERS = {"basedpyright", "dmypy", "mypy", "pyre", "pyrefly", "pyright", "pytype", "ty"}


def type_checker_runs(project: Project) -> tuple[list[Run], list[Run]]:
    return project.runs(
        lambda run: run.name in TYPE_CHECKERS and not {"--version", "--help"} & set(run.words)
    )


def pyproject_place(manifest: Manifest, text: str) -> dict:
    return location("pyproject.toml", manifest.line_of(text))
