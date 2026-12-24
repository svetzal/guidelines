//! Do the doctests run where `cargo nextest` runs the tests?

use serde_json::json;

use super::answer::Answer;
use crate::gates::{Cargo, Gates, Run};
use crate::verdict::Verdict;
use crate::workspace::Workspace;

/// Options that pick targets, and so leave the doctests out. `--all-targets` does too.
const PICKS_TARGETS: [&str; 11] = [
    "--all-targets",
    "--lib",
    "--bins",
    "--bin",
    "--tests",
    "--test",
    "--benches",
    "--bench",
    "--examples",
    "--example",
    "--no-run",
];

/// Judge the project.
pub fn check(workspace: &Workspace, gates: &Gates) -> Verdict {
    let manifests = &workspace.manifests;
    let has_library = workspace.production().any(|module| {
        let declared = manifests.of(&module.package).library_path();
        module.path_in_package == declared.unwrap_or("src/lib.rs")
    });
    let nextest: Vec<&Run> = gates.runs.iter().filter(|run| runs_nextest(run)).collect();
    let signals = json!({"gates": gates.signals(), "has_a_library": has_library});
    if !has_library {
        let reason = "no crate here has a library, and only a library has doctests";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let mut answer = Answer::default();
    if nextest.is_empty() {
        let Some((why, places)) = gates.unseen() else {
            let reason = "no gate runs cargo nextest";
            return Verdict::not_applicable(signals, reason, Vec::new());
        };
        answer.question(
            format!("it is not seen that a gate runs cargo nextest: {why}"),
            places,
        );
    } else {
        let doctests = gates.search(|run| run.cargo.as_ref().is_some_and(runs_doctests));
        answer.look(
            gates,
            &doctests,
            "the doctests, which cargo nextest leaves out, with cargo test --doc",
        );
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether the doctests pass, or whether they run for each crate \
         that has them.",
    )
}

fn runs_nextest(run: &Run) -> bool {
    run.cargo.as_ref().is_some_and(|cargo| {
        let names_it = cargo
            .arguments
            .first()
            .is_some_and(|word| word == "nextest");
        (cargo.is("nextest") && cargo.tests()) || (cargo.is("llvm-cov") && names_it)
    })
}

fn runs_doctests(cargo: &Cargo) -> bool {
    match cargo.subcommand.as_str() {
        "test" => cargo.has(&["--doc"]) || !cargo.has(&PICKS_TARGETS),
        "llvm-cov" => cargo.has(&["--doc", "--doctests"]),
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{gates, krate};

    fn judged(file: &str, commands: &[&str]) -> serde_json::Value {
        check(&krate(&[(file, "")]), &gates(commands)).into_json()
    }

    #[test]
    fn a_step_of_its_own_runs_the_doctests() {
        for command in [
            "cargo test --doc",
            "cargo test --workspace",
            "cargo llvm-cov --doctests",
        ] {
            let verdict = judged("src/lib.rs", &["cargo nextest run", command]);
            assert_eq!(verdict["followed"], json!(null), "{command}");
        }
        for command in [
            "cargo test --all-targets",
            "cargo test --lib",
            "echo cargo test --doc",
        ] {
            let verdict = judged("src/lib.rs", &["cargo nextest run", command]);
            assert_eq!(verdict["followed"], json!(false), "{command}");
        }
        let verdict = judged("src/lib.rs", &["cargo llvm-cov nextest"]);
        assert_eq!(verdict["followed"], json!(false));
    }

    #[test]
    fn without_nextest_or_a_library_the_question_does_not_arise() {
        let verdict = judged("src/lib.rs", &["cargo test"]);
        assert_eq!(verdict["applicable"], json!(false));
        let verdict = judged("src/main.rs", &["cargo nextest run"]);
        assert_eq!(verdict["applicable"], json!(false));
        let verdict = judged("src/lib.rs", &["./ci.sh"]);
        assert_eq!(verdict["followed"], json!(null));
    }
}
