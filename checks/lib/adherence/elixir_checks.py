"""The checks on Elixir and Phoenix code, one per intent."""

from .elixir_casts import Casts
from .elixir_sinks import Sinks, atom_maker, evaluation
from .elixir_tasks import TaskUse
from .elixir_tests import Outcomes, vague_failures
from .elixir_waits import Waits, works_with_processes
from .elixir_web import database_access, repositories, web_modules
from .predicates import location_from_label, not_applicable, result, unproven


def note_unread_files(verdict, workspace):
    """Say in the verdict which files Elixir could not parse."""
    unread = workspace.parse_errors()
    if unread:
        verdict["signals"]["files_that_cannot_be_parsed"] = unread
        what = "file(s) cannot be parsed, and this says nothing about them"
        verdict["evidence"].append(f"{len(unread)} {what}: {places(unread)}")
        if verdict["applicable"] and verdict["followed"] is None:
            verdict.setdefault("to_judge", []).append(question(unread, what))
    return verdict


def question(found, what):
    """Places that are not faults, and that a person has to look at to tell."""
    return {
        "text": f"{len(found)} {what}",
        "locations": [location_from_label(one["where"]) for one in found],
    }


def no_fault(signals, looked_at, limit, questions=()):
    """The verdict of a check that found no fault.

    `looked_at` says what was found and `limit` what a check cannot judge. Each of
    `questions` is a list of places, what they do, and what a reader has to decide
    about them. One without places is left out.
    """
    asked = [(found, what, ask) for found, what, ask in questions if found]
    return unproven(
        signals,
        [
            looked_at,
            *(f"{len(found)} {what}, at {places(found)}. {ask}" for found, what, ask in asked),
            limit,
        ],
        [question(found, f"{what}. {ask}") for found, what, ask in asked],
    )


def refuted(signals, evidence, findings):
    """The verdict for faults that each have a `where`."""
    return result(
        False, signals, evidence, [location_from_label(found["where"]) for found in findings]
    )


def check_tests_assert(workspace, config):
    tests = workspace.tests()
    doctests = [
        node
        for module in workspace.test_modules
        for node in module.walk()
        if node.is_call("doctest")
    ]
    signals = {"tests": len(tests), "doctests": len(doctests)}
    if not tests and not doctests:
        return not_applicable(signals, ["no tests, so there is nothing they could assert"])
    outcomes = Outcomes(workspace)
    silent = [
        {"where": test.module.where(test.node), "test": test.name}
        for test in tests
        if not outcomes.can_fail(test)
    ]
    signals["tests_that_assert_nothing"] = silent
    if silent:
        return refuted(signals, [f"{len(silent)} of {len(tests)} test(s) assert nothing"], silent)
    return unproven(
        signals,
        [
            f"each of the {len(tests)} test(s) can fail on an outcome",
            "A check cannot tell whether a test asserts the behavior that matters, or only how "
            "the code is built.",
        ],
    )


def check_failures_are_named(workspace, config):
    tests = len(workspace.tests())
    if not tests:
        return not_applicable({"tests": 0}, ["no tests, so no failure is tested either way"])
    vague, refusals = vague_failures(workspace)
    signals = {
        "tests": tests,
        "failures_not_named": vague,
        "argument_errors_without_message": refusals,
    }
    if vague:
        return refuted(
            signals,
            [
                f"{len(vague)} assertion(s) accept any failure: the test does not say which "
                "failure it expects"
            ],
            vague,
        )
    return no_fault(
        signals,
        f"none of the {tests} test(s) accepts just any failure",
        "A check cannot tell which edge cases and failures matter here, or whether a test "
        "covers them.",
        [
            (
                refusals,
                "assertion(s) expect an ArgumentError and do not say what its message is",
                "Whether another mistake could raise one too is for a reader to judge.",
            )
        ],
    )


def check_tests_wait_for_signals(workspace, config):
    tests = len(workspace.tests())
    if not tests or not works_with_processes(workspace):
        return not_applicable({"tests": tests}, ["no test starts, messages or waits for a process"])
    waits = Waits(workspace)
    signals = {
        "tests": tests,
        "fixed_waits": waits.fixed,
        "polls_of_processes": waits.process_polls,
        "other_polls_with_sleeps": waits.other_polls,
        "sleeps_in_code_handed_on": waits.not_the_test,
    }
    evidence = []
    if waits.fixed:
        evidence.append(
            f"{len(waits.fixed)} sleep(s) make a test wait for a fixed time instead of a signal"
        )
    if waits.process_polls:
        evidence.append(
            f"{len(waits.process_polls)} loop(s) ask again and again for the state of a process"
        )
    if evidence:
        return refuted(signals, evidence, waits.fixed + waits.process_polls)
    return no_fault(
        signals,
        "no test waits for a fixed time or polls the state of a process",
        "A check cannot tell whether each test waits for the signal that its assertion needs.",
        [
            (
                waits.other_polls,
                "loop(s) in tests sleep between looks at something else",
                "Whether that has a signal to wait for is for a reader to judge.",
            )
        ],
    )


def places(findings):
    """`lib/a.ex:3, lib/b.ex:9 and 4 more`"""
    shown = [found["where"] for found in findings[:5]]
    more = len(findings) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more else "")


def check_no_outside_code_is_run(workspace, config):
    sinks = Sinks(workspace, evaluation)
    if sinks.outside:
        evidence = [f"{len(sinks.outside)} call(s) run text from outside the project as code"]
        return refuted(
            sink_signals(sinks, "evaluations"), evidence + ways_in(sinks.outside), sinks.outside
        )
    return no_fault(
        sink_signals(sinks, "evaluations"),
        sinks_found(sinks, "run text or files as code"),
        "A check cannot see what a package does with the text it is given.",
        [
            (
                sinks.unknown,
                "call(s) run something as code whose origin the code does not show",
                "Whether somebody else can write it is for a reader to judge.",
            )
        ],
    )


def check_no_outside_atoms(workspace, config):
    sinks = Sinks(workspace, atom_maker)
    if sinks.outside:
        evidence = [f"{len(sinks.outside)} call(s) make an atom of text from outside the project"]
        return refuted(
            sink_signals(sinks, "atom_makers"), evidence + ways_in(sinks.outside), sinks.outside
        )
    return no_fault(
        sink_signals(sinks, "atom_makers"),
        sinks_found(sinks, "make atoms"),
        "A check cannot see what a package does with the text it is given.",
        [
            (
                sinks.unknown,
                "call(s) make an atom of a value whose origin the code does not show",
                "Whether the number of different values has a limit is for a reader to judge.",
            )
        ],
    )


def ways_in(findings):
    """Where each value came in, which can be far from where it is used."""
    shown = [f"{found['where']} gets it from {found['from']}" for found in findings[:5]]
    return shown + ([f"and {len(findings) - 5} more"] if len(findings) > 5 else [])


def sinks_found(sinks, what_they_do):
    total = sinks.fixed + len(sinks.checked) + len(sinks.unknown)
    if not total:
        return f"the running system has no calls that {what_they_do}"
    return f"{total} call(s) {what_they_do}, and none visibly takes just any value from outside"


def sink_signals(sinks, name):
    return {
        f"{name}_given_outside_values": sinks.outside,
        f"{name}_given_checked_values": sinks.checked,
        f"{name}_given_values_of_unknown_origin": sinks.unknown,
        f"{name}_given_fixed_values": sinks.fixed,
        f"{name}_at_compile_time": sinks.compile_time,
        f"{name}_in_tools": sinks.in_tools,
    }


def check_tasks_are_held(workspace, config):
    tasks = TaskUse(workspace)
    signals = {
        "tasks_and_processes_started": tasks.started,
        "detached": tasks.detached,
        "never_awaited": tasks.never_awaited,
        "endless_waits": tasks.endless_waits,
        "assertions_in_detached_processes": tasks.unseen_asserts,
        "linked_by_hand": tasks.linked_by_hand,
    }
    faults = {
        "call(s) start work that nothing supervises, links or monitors": tasks.detached,
        "call(s) of Task.async start a task that nothing awaits": tasks.never_awaited,
        "wait(s) for a task have no time limit": tasks.endless_waits,
        "process(es) in a test make an assertion whose failure the test does not see": (
            tasks.unseen_asserts
        ),
    }
    evidence = [f"{len(found)} {fault}" for fault, found in faults.items() if found]
    if evidence:
        return refuted(signals, evidence, [one for found in faults.values() for one in found])
    if not tasks.started and not tasks.waits:
        return not_applicable(signals, ["the running system starts no tasks or processes by hand"])
    return no_fault(
        signals,
        f"{tasks.started} place(s) start a task or a process, and none lets go of it or waits for "
        "it without a time limit",
        "A check cannot tell what the caller does when a task fails or takes too long.",
        [
            (
                tasks.linked_by_hand,
                "place(s) link work to the process that starts it, instead of giving it a "
                "supervisor",
                "Whether its failure should end that process too is for a reader to judge.",
            )
        ],
    )


def check_queries_stay_in_contexts(workspace, config):
    repos = repositories(workspace)
    modules = web_modules(workspace)
    signals = {"repositories": sorted(repos), "web_modules": len(modules)}
    if not repos:
        return not_applicable(signals, ["no module uses Ecto.Repo, so there is no database to ask"])
    if not modules:
        return not_applicable(signals, ["no module belongs to a web layer"])
    access, queries = database_access(modules, repos)
    signals |= {"repository_calls_in_web_layer": access, "queries_built_in_web_layer": queries}
    evidence = []
    if access:
        evidence.append(f"{len(access)} call(s) in the web layer go to the repository directly")
    if queries:
        evidence.append(f"{len(queries)} expression(s) in the web layer build a database query")
    if evidence:
        return refuted(signals, evidence, access + queries)
    return unproven(
        signals,
        [
            f"none of the {len(modules)} module(s) of the web layer builds a query or calls the "
            "repository",
            "A check cannot tell whether the contexts hold the rules on who may read what, or "
            "whether their tests cover them.",
        ],
    )


def check_system_fields_are_not_cast(workspace, config):
    casts = Casts(workspace)
    signals = {
        "casts": casts.total,
        "system_fields_cast_from_requests": casts.from_requests,
        "system_fields_cast_from_values_of_unknown_origin": casts.unknown,
        "casts_with_unread_field_lists": casts.unread_lists,
    }
    if not casts.total:
        return not_applicable(signals, ["no changeset casts anything"])
    if casts.from_requests:
        fields = sorted({field for found in casts.from_requests for field in found["fields"]})
        return refuted(
            signals,
            [
                f"{len(casts.from_requests)} changeset(s) let a request set what the system owns: "
                + ", ".join(fields)
            ],
            casts.from_requests,
        )
    return no_fault(
        signals,
        f"none of the {casts.total} cast(s) visibly takes a field that the system owns from a "
        "request",
        "A check cannot tell which other fields of this project are the system's own.",
        [
            (
                casts.unknown,
                "cast(s) permit a field that the system owns",
                "Whether a request can reach it is for a reader to judge.",
            ),
            (
                casts.unread_lists,
                "cast(s) permit fields that the check cannot read",
                "Whether the system owns one of them is for a reader to judge.",
            ),
        ],
    )


CHECKS = {
    "elixir": {
        "craftsperson/cover-edge-cases-and-failure-paths": check_failures_are_named,
        "craftsperson/elixir/prevent-unbounded-atom-creation": check_no_outside_atoms,
        "craftsperson/elixir/prevent-untrusted-code-evaluation": check_no_outside_code_is_run,
        "craftsperson/elixir/supervise-and-time-bound-tasks": check_tasks_are_held,
        "craftsperson/elixir/synchronize-tests-with-process-signals": check_tests_wait_for_signals,
        "craftsperson/test-observable-behavior": check_tests_assert,
    },
    "phoenix": {
        "craftsperson/elixir/phoenix/keep-ecto-queries-in-contexts": check_queries_stay_in_contexts,
        "craftsperson/elixir/phoenix/protect-system-owned-fields-from-cast": (
            check_system_fields_are_not_cast
        ),
    },
}
