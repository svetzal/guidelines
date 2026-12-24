//! Do the workflows keep what Cargo downloads and builds?

use std::collections::BTreeSet;

use serde_json::json;

use super::answer::Answer;
use crate::folder::{self, HERE};
use crate::gates::{Action, Gates, Run, When};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// How a job keeps what it built.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Kept {
    Nothing,
    /// Only what was downloaded.
    Downloads,
    /// Something that this check cannot follow, or a machine that may keep its folders.
    Unknown,
    All,
}

/// Judge the project.
pub fn check(workspace: &Workspace, gates: &Gates) -> Verdict {
    let manifests = &workspace.manifests;
    let depends = workspace
        .packages()
        .any(|package| manifests.of(package).has_external_dependencies(manifests));
    // Only what a change starts gives feedback on it.
    let compiling: BTreeSet<usize> = gates
        .runs
        .iter()
        .filter(|run| {
            run.at.when == When::Change && run.cargo.as_ref().is_some_and(|c| c.compiles())
        })
        .map(|run| run.at.job)
        .filter(|job| gates.jobs[*job].runs_on.is_some())
        .collect();
    let jobs: Vec<(usize, Kept)> = compiling
        .iter()
        .map(|job| (*job, kept(gates, *job)))
        .collect();
    let place = |job: usize| gates.jobs[job].place.clone();
    let without: Vec<Place> = jobs
        .iter()
        .filter(|(_, kept)| *kept == Kept::Nothing)
        .map(|(job, _)| place(*job))
        .collect();
    let signals = json!({
        "jobs_that_compile": jobs.iter().map(|(job, _)| place(*job).label()).collect::<Vec<_>>(),
        "jobs_without_a_cache": without.iter().map(Place::label).collect::<Vec<_>>(),
        "has_external_dependencies": depends,
    });
    let mut answer = Answer::default();
    if jobs.is_empty() {
        match gates.unseen() {
            Some((why, places)) => {
                answer.question(
                    format!("no job is seen that compiles the code: {why}"),
                    places,
                );
            }
            None => {
                let reason = "no workflow here compiles the code for a change";
                return Verdict::not_applicable(signals, reason, Vec::new());
            }
        }
    }
    let some_keep = jobs.iter().any(|(_, kept)| *kept > Kept::Nothing);
    if !without.is_empty() {
        let text = format!(
            "{} job(s) compile the code for a change and keep nothing for the next run",
            without.len()
        );
        if some_keep {
            answer.question(format!("{text}, while others do: is that meant?"), without);
        } else if depends {
            answer.fault(text, without);
        } else {
            answer.question(
                format!("{text}, and there are no dependencies to build"),
                without,
            );
        }
    }
    let in_state = |state| {
        let jobs = jobs.iter().filter(move |(_, kept)| *kept == state);
        jobs.map(|(job, _)| place(*job)).collect::<Vec<_>>()
    };
    let kept = in_state(Kept::All);
    if !kept.is_empty() {
        answer.found(format!(
            "{} job(s) that compile the code have a cache for it",
            kept.len()
        ));
    }
    let downloads = in_state(Kept::Downloads);
    if !downloads.is_empty() {
        let text = "a cache here does not name the target folder, so the dependencies are \
                    compiled again";
        answer.question(text, downloads);
    }
    let unknown = in_state(Kept::Unknown);
    if !unknown.is_empty() {
        let text = "a job here compiles the code, and has a part or a machine that this check \
                    cannot follow: does it have a cache?";
        answer.question(text, unknown);
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether the cache is hit, or whether it saves time.",
    )
}

fn kept(gates: &Gates, job: usize) -> Kept {
    let by_action = gates
        .actions
        .iter()
        .filter(|action| action.at.job == job)
        .map(|action| by_action(action, &gates.project));
    let by_command = gates
        .runs
        .iter()
        .filter(|run| run.at.job == job)
        .map(by_command);
    let machine = gates.jobs[job].runs_on.as_deref().unwrap_or_default();
    let unknown = machine.contains("self-hosted") || machine.contains('$') || gates.is_closed(job);
    let rest = if unknown {
        Kept::Unknown
    } else {
        Kept::Nothing
    };
    by_action
        .chain(by_command)
        .chain([rest])
        .max()
        .unwrap_or(rest)
}

fn by_action(action: &Action, project: &str) -> Kept {
    let input = |key: &str| action.with.get(key).map_or("", String::as_str);
    match action.name.as_str() {
        "swatinem/rust-cache" => by_rust_cache(input("workspaces"), project),
        "leafwing-studios/cargo-cache" => Kept::All,
        "actions-rust-lang/setup-rust-toolchain" | "moonrepo/setup-rust" => {
            if input("cache") == "false" {
                Kept::Nothing
            } else {
                Kept::All
            }
        }
        // It only puts sccache there. RUSTC_WRAPPER makes rustc use it.
        "mozilla-actions/sccache-action" => Kept::Nothing,
        name if name.starts_with("actions/cache") || name.ends_with("/cache") => {
            let path = input("path");
            if path.contains("target") {
                Kept::All
            } else if path.contains("cargo") {
                Kept::Downloads
            } else if path.contains('$') {
                Kept::Unknown
            } else {
                Kept::Nothing
            }
        }
        name if name.contains("cache") => Kept::Unknown,
        _ => Kept::Nothing,
    }
}

/// It keeps the target folder of each workspace that it is told of, which is the root of the
/// repository when it is told of none. What was downloaded it always keeps.
fn by_rust_cache(workspaces: &str, project: &str) -> Kept {
    let named = workspaces.lines().map(|line| {
        let folder = line.split("->").next().unwrap_or_default();
        folder::plain(folder.trim())
    });
    let named: Vec<String> = named.filter(|folder| folder != HERE).collect();
    let is_own = |folder: &str| {
        folder == project
            || folder::within(folder, project).is_some()
            || folder::within(project, folder).is_some()
    };
    if named.iter().any(|folder| is_own(folder)) || (named.is_empty() && project == HERE) {
        Kept::All
    } else if named.iter().any(|folder| folder.contains('$')) {
        Kept::Unknown
    } else {
        Kept::Downloads
    }
}

fn by_command(run: &Run) -> Kept {
    let wrapper = run
        .env
        .get("RUSTC_WRAPPER")
        .or_else(|| run.env.get("CARGO_BUILD_RUSTC_WRAPPER"));
    match wrapper {
        Some(wrapper) if wrapper.contains("sccache") => Kept::All,
        Some(wrapper) if !wrapper.is_empty() => Kept::Unknown,
        _ => Kept::Nothing,
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::gates::Gates;
    use crate::testing::{gated, gates, workspace_of};

    const NEEDS: &str = "[package]\nname = \"a\"\n[dependencies]\nserde = \"1\"";

    fn judged(manifest: &str, steps: &str) -> serde_json::Value {
        check(&workspace_of(manifest), &gated("on: push", steps)).into_json()
    }

    #[test]
    fn a_job_that_compiles_needs_a_cache() {
        for cache in [
            "- uses: Swatinem/rust-cache@v2",
            "- uses: actions-rust-lang/setup-rust-toolchain@v1",
            "- uses: actions/cache@v4\n  with:\n    path: |\n      ~/.cargo\n      target",
            "- uses: actions/cache@v4\n  with:\n    path: ~/.cargo/registry",
            "- uses: ./.github/actions/setup",
        ] {
            let verdict = judged(NEEDS, &format!("{cache}\n- run: cargo test"));
            assert_eq!(verdict["followed"], json!(null), "{cache}");
        }
        for other in [
            "- uses: actions/checkout@v5",
            "# - uses: Swatinem/rust-cache@v2",
            "- uses: Swatinem/rust-cache@v2\n  if: false",
            "- uses: actions/cache@v4\n  with:\n    path: node_modules",
        ] {
            let verdict = judged(NEEDS, &format!("{other}\n- run: cargo test"));
            assert_eq!(verdict["followed"], json!(false), "{other}");
        }
    }

    #[test]
    fn a_job_that_compiles_nothing_needs_none() {
        assert_eq!(
            judged(NEEDS, "- run: cargo fmt --check")["applicable"],
            json!(false)
        );
        let local = check(&workspace_of(NEEDS), &gates(&["cargo test"])).into_json();
        assert_eq!(local["applicable"], json!(false));
    }

    #[test]
    fn a_project_without_gates_can_have_them_around_it() {
        let verdict = check(&workspace_of(NEEDS), &Gates::default()).into_json();
        assert_eq!(verdict["followed"], json!(null));
    }

    #[test]
    fn a_crate_without_dependencies_is_for_a_person() {
        let verdict = judged("[package]\nname = \"a\"", "- run: cargo test");
        assert_eq!(verdict["followed"], json!(null));
    }
}
