//! Do the gates run `cargo audit` and the whole of `cargo deny check`?

use serde_json::json;

use super::answer::Answer;
use crate::gates::{Cargo, Force, Gates, Run, Search, When};
use crate::verdict::Verdict;
use crate::workspace::Workspace;

/// The parts of `cargo deny check` that `cargo audit` does not cover.
const POLICY: [&str; 3] = ["bans", "licenses", "sources"];

/// Judge the project.
pub fn check(workspace: &Workspace, gates: &Gates) -> Verdict {
    let manifests = &workspace.manifests;
    let depends = workspace
        .packages()
        .any(|package| manifests.of(package).has_external_dependencies(manifests));
    let signals = json!({"gates": gates.signals()});
    if !depends {
        let reason = "no package here has a dependency on a package from elsewhere";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let mut answer = Answer::default();
    let audits = on_any_day(gates.search(|run| run.cargo.as_ref().is_some_and(audits)));
    answer.look(gates, &audits, "cargo audit");

    let deny = on_any_day(gates.search(|run| run.is("deny") && !parts(run).is_empty()));
    if answer.look(gates, &deny, "cargo deny check") {
        let seen: Vec<&str> = deny.sure.iter().flat_map(|run| parts(run)).collect();
        let missing: Vec<&str> = POLICY
            .into_iter()
            .filter(|part| !seen.contains(part))
            .collect();
        if !missing.is_empty() {
            let what = format!("the part of cargo deny check on {}", missing.join(" and "));
            let covers = |run: &Run| missing.iter().all(|part| parts(run).contains(part));
            answer.look(
                gates,
                &on_any_day(gates.search(|run| run.is("deny") && covers(run))),
                &what,
            );
        }
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether the commands pass, or whether the policy in deny.toml is \
         the right one.",
    )
}

/// `cargo audit`, and not one of its other commands, such as `cargo audit bin`.
fn audits(cargo: &Cargo) -> bool {
    cargo.is("audit")
        && cargo
            .arguments
            .first()
            .is_none_or(|word| !matches!(word.as_str(), "bin" | "fix"))
}

/// New advisories come out on days without a change, so a timetable is as good here.
fn on_any_day(mut search: Search<'_>) -> Search<'_> {
    let (timed, doubtful) = search
        .doubtful
        .into_iter()
        .partition(|(run, _)| run.at.when == When::Timetable && run.at.force == Force::Stops);
    search.doubtful = doubtful;
    search
        .sure
        .extend(timed.into_iter().map(|(run, _): (_, _)| run));
    search
}

/// The parts that a run of `cargo deny` checks.
fn parts(run: &Run) -> Vec<&str> {
    let Some(cargo) = &run.cargo else {
        return Vec::new();
    };
    let mut words = cargo.arguments.iter().map(String::as_str);
    if !words.any(|word| word == "check") {
        return Vec::new();
    }
    let known = ["advisories", "bans", "licenses", "sources"];
    let named: Vec<&str> = words
        .flat_map(|word| {
            match word {
                "ban" => "bans",
                "license" => "licenses",
                "advisory" => "advisories",
                "source" => "sources",
                other => other,
            }
            .split(' ')
        })
        .collect();
    if named.contains(&"all") || !named.iter().any(|word| known.contains(word)) {
        return known.to_vec();
    }
    known
        .into_iter()
        .filter(|part| named.contains(part))
        .collect()
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{gated, gates, krate, workspace_of};

    const NEEDS: &str = "[package]\nname = \"a\"\n[dependencies]\nserde = \"1\"";

    fn followed(commands: &[&str]) -> serde_json::Value {
        let workspace = workspace_of(NEEDS);
        check(&workspace, &gates(commands)).into_json()["followed"].clone()
    }

    #[test]
    fn both_commands_are_needed() {
        assert_eq!(followed(&["cargo audit", "cargo deny check"]), json!(null));
        assert_eq!(followed(&["cargo deny check"]), json!(false));
        assert_eq!(followed(&["cargo audit"]), json!(false));
        assert_eq!(
            followed(&["echo cargo audit", "cargo deny check"]),
            json!(false)
        );
        assert_eq!(
            followed(&["cargo audit || true", "cargo deny check"]),
            json!(false)
        );
    }

    #[test]
    fn the_policy_can_be_checked_in_parts_and_not_in_part() {
        let parts = [
            "cargo audit",
            "cargo deny check bans",
            "cargo deny check licenses sources",
        ];
        assert_eq!(followed(&parts), json!(null));
        assert_eq!(followed(&parts[..2]), json!(false));
        assert_eq!(
            followed(&["cargo audit", "cargo deny --all-features check -A x"]),
            json!(null)
        );
        assert_eq!(followed(&["cargo audit", "cargo deny list"]), json!(false));
    }

    #[test]
    fn a_gate_that_cannot_be_followed_leaves_it_open() {
        assert_eq!(followed(&["./ci.sh"]), json!(null));
    }

    #[test]
    fn an_audit_can_run_on_a_timetable_and_not_only_for_a_release() {
        let on = |on: &str| {
            let steps = "- run: cargo audit\n- run: cargo deny check";
            let verdict = check(&workspace_of(NEEDS), &gated(on, steps)).into_json();
            (verdict["followed"].clone(), verdict["to_judge"].is_array())
        };
        assert_eq!(
            on("on:\n  schedule:\n    - cron: '0 0 * * *'"),
            (json!(null), false)
        );
        assert_eq!(on("on:\n  push:\n    tags: ['v*']"), (json!(null), true));
    }

    #[test]
    fn a_crate_without_dependencies_has_nothing_to_audit() {
        let verdict = check(&krate(&[]), &gates(&[])).into_json();
        assert_eq!(verdict["applicable"], json!(false));
    }
}
