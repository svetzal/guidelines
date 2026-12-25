"""What the checks of gates have in common: how a verdict comes from what the gates run."""

import functools
from collections.abc import Callable, Iterable
from typing import NamedTuple

from .gates import Gates, Run, Source, gates_of
from .predicates import location, question, result, unproven
from .repository import Repository, is_inside, path_from


class Lack(NamedTuple):
    """What the gates lack, and the runs that come near it."""

    text: str
    runs: list[Run]


class Fault(NamedTuple):
    """What is wrong whatever the gates run, such as a comment in the code."""

    text: str
    locations: list[dict]


class Project(NamedTuple):
    workspace: object
    repository: Repository
    gates: Gates

    def runs(self, is_wanted: Callable[[Run], bool]) -> tuple[list[Run], list[Run]]:
        """The runs that a function picks, by whether a gate can fail because of them."""
        wanted = [run for run in self.gates.runs if is_wanted(run)]
        return [run for run in wanted if run.counts], [run for run in wanted if not run.counts]

    def places(self, sources: Iterable[Source]) -> list[dict]:
        """A gate can be above the folder of the project, and a location cannot."""
        project = self.repository.project
        inside = [source for source in sources if is_inside(source.path, project)]
        return [
            location(source.path[len(project) :].lstrip("/"), source.line)
            for source in dict.fromkeys(inside)
        ]

    def reaches_code(self, run: Run, paths: list[str]) -> bool:
        """Whether a command that is given these paths looks at code of the project."""
        if run.folder is None or any(mark in path for path in paths for mark in "$`"):
            return True
        project = self.repository.project
        given = [path_from(run.folder, path.split("*")[0]) for path in paths or [""]]
        sources = [
            path_from(project, path) for path in self.workspace.files if path.endswith(".py")
        ]
        return any(
            is_inside(project, path) or any(is_inside(source, path) for source in sources)
            for path in given
        )


@functools.lru_cache(maxsize=1)
def project_of(workspace) -> Project:
    return Project(workspace, workspace.repository, gates_of(workspace.repository))


UNREAD = "This check cannot follow what a gate starts here. Look whether that does what is asked."
NO_GATES = (
    "there is no .hone-gates.json and no workflow of GitHub, in this folder or in the "
    "repository around it"
)


class Findings(NamedTuple):
    #: The runs that do what is asked.
    runs: list[Run]
    lacks: list[Lack]
    #: What a check cannot tell, for when it finds nothing wrong.
    limit: str
    faults: list[Fault] = []
    notes: list[str] = []
    questions: list[dict] = []


def judge(project: Project, findings: Findings) -> dict:
    gates = project.gates
    signals = _signals_of(gates, findings.runs)
    lacking = [lack.text for lack in findings.lacks]
    if lacking and not gates.files:
        lacking.append(NO_GATES)
    is_unsure = bool(lacking and gates.obstacles)
    if is_unsure:
        lacking.append(_unread(gates))
    if findings.faults or (lacking and not is_unsure):
        near = [] if is_unsure else [run.source for lack in findings.lacks for run in lack.runs]
        return result(
            False,
            signals,
            [fault.text for fault in findings.faults] + lacking + findings.notes,
            [place for fault in findings.faults for place in fault.locations]
            + project.places(near),
        )
    if is_unsure:
        unread = question(UNREAD, project.places(one.source for one in gates.obstacles))
        verdict = unproven(signals, lacking + findings.notes, findings.questions)
        if unread["locations"]:
            verdict["to_judge"] = [unread, *verdict.get("to_judge", [])]
        return verdict
    shown = [str(run) for run in findings.runs]
    return unproven(
        signals, list(dict.fromkeys(shown)) + findings.notes + [findings.limit], findings.questions
    )


def _unread(gates: Gates) -> str:
    names = list({one.what: str(one) for one in gates.obstacles}.values())
    which = "it does that" if len(names) == 1 else "one of them does that"
    shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
    return (
        f"This check cannot follow {len(names)} thing(s) that the gates start, so it cannot tell "
        f"whether {which}: {shown}"
    )


def _signals_of(gates: Gates, runs: list[Run]) -> dict:
    stops = {"stops": True, "ignored": False}
    return {
        "gate_files": gates.files,
        "commands_of_gates": len(gates.runs),
        "runs": [
            {
                "gate": str(run.source),
                "command": " ".join(run.words),
                "a_failure_stops_the_gate": stops.get(run.effect.kind),
            }
            for run in runs
        ],
        "cannot_be_followed": [
            {"gate": str(one.source), "command": one.what} for one in gates.obstacles
        ],
    }


def lack_of(text: str, near: list[Run]) -> list[Lack]:
    """What is lacking when no run counts, with those that come near."""
    return [Lack("; ".join([text, *map(str, near[:3])]), near)]
