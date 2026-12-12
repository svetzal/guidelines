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
        verdict["evidence"].append(
            f"{len(unread)} file(s) cannot be parsed, and this says nothing about them: "
            f"{places(unread)}"
        )
    return verdict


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
    evidence = [f"none of the {tests} test(s) accepts just any failure"]
    if refusals:
        evidence.append(
            f"{len(refusals)} assertion(s) expect an ArgumentError and do not say what its "
            "message is, which a reader has to judge."
        )
    evidence.append(
        "A check cannot tell which edge cases and failures matter here, or whether a test "
        "covers them."
    )
    return unproven(signals, evidence)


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
    evidence.append("no test waits for a fixed time or polls the state of a process")
    if waits.other_polls:
        evidence.append(
            f"{len(waits.other_polls)} loop(s) sleep between looks at something else, at "
            f"{places(waits.other_polls)}. A check cannot tell whether that has a signal to "
            "wait for."
        )
    evidence.append(
        "A check cannot tell whether each test waits for the signal that its assertion needs."
    )
    return unproven(signals, evidence)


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
    evidence = [sinks_found(sinks, "run text or files as code")]
    if sinks.unknown:
        evidence.append(
            f"{len(sinks.unknown)} call(s) run something whose origin the code does not show, at "
            f"{places(sinks.unknown)}. Whether somebody else can write it is for a reader to judge."
        )
    evidence.append("A check cannot see what a package does with the text it is given.")
    return unproven(sink_signals(sinks, "evaluations"), evidence)


def check_no_outside_atoms(workspace, config):
    sinks = Sinks(workspace, atom_maker)
    if sinks.outside:
        evidence = [f"{len(sinks.outside)} call(s) make an atom of text from outside the project"]
        return refuted(
            sink_signals(sinks, "atom_makers"), evidence + ways_in(sinks.outside), sinks.outside
        )
    evidence = [sinks_found(sinks, "make atoms")]
    if sinks.unknown:
        evidence.append(
            f"{len(sinks.unknown)} call(s) make an atom of a value whose origin the code does not "
            f"show, at {places(sinks.unknown)}. Whether the number of different values has a limit "
            "is for a reader to judge."
        )
    evidence.append("A check cannot see what a package does with the text it is given.")
    return unproven(sink_signals(sinks, "atom_makers"), evidence)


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
    evidence.append(
        f"{tasks.started} place(s) start a task or a process, and none lets go of it or waits for "
        "it without a time limit"
    )
    if tasks.linked_by_hand:
        evidence.append(
            f"{len(tasks.linked_by_hand)} place(s) link the work to the process that starts it, "
            f"instead of giving it a supervisor: {places(tasks.linked_by_hand)}. Whether its "
            "failure should end that process too is for a reader to judge."
        )
    evidence.append("A check cannot tell what the caller does when a task fails or takes too long.")
    return unproven(signals, evidence)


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
    evidence = [
        f"none of the {casts.total} cast(s) visibly takes a field that the system owns from a "
        "request"
    ]
    if casts.unknown:
        evidence.append(
            f"{len(casts.unknown)} cast(s) permit such a field, at {places(casts.unknown)}. "
            "Whether a request can reach it is for a reader to judge."
        )
    if casts.unread_lists:
        evidence.append(
            f"The fields that {len(casts.unread_lists)} cast(s) permit cannot be read, at "
            f"{places(casts.unread_lists)}."
        )
    evidence.append("A check cannot tell which other fields of this project are the system's own.")
    return unproven(signals, evidence)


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
