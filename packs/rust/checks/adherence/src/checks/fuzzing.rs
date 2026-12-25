//! Does a gate run the fuzz targets that the project has?

use serde_json::json;

use super::answer::Answer;
use super::prose::{Prose, look_or_read, reasons};
use crate::gates::{Force, Gates, Run};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Packages that a fuzz target is written with.
const FUZZERS: [&str; 5] = ["afl", "bolero", "honggfuzz", "libfuzzer-sys", "ziggy"];

/// Judge the project.
pub fn check(workspace: &Workspace, gates: &Gates, prose: &[Prose]) -> Verdict {
    let manifests = &workspace.manifests;
    let targets: Vec<&str> = manifests
        .packages()
        .filter(|package| {
            let mut needs = manifests.packages_needed_by(package);
            needs.any(|name| FUZZERS.contains(&name))
        })
        .collect();
    let signals = json!({
        "gates": gates.signals(),
        "packages_with_fuzz_targets": targets,
    });
    let mut answer = Answer::default();
    if targets.is_empty() {
        let limit = "there is no fuzz target here. A check cannot tell whether the project reads \
                     input that somebody can make to harm it, so a person decides whether it needs \
                     one.";
        return answer.into_verdict(signals, limit);
    }
    let places: Vec<Place> = targets.iter().copied().map(Place::manifest_of).collect();
    let names: Vec<String> = places.iter().map(Place::label).collect();
    let search = gates.search(fuzzes).on_any_day();
    let service = gates.actions.iter().find(|action| {
        action.name.contains("fuzz") && !matches!(action.at.force, Force::Passes(_))
    });
    if let Some(action) = service.filter(|_| search.sure.is_empty()) {
        answer.found(format!("{} uses {}", action.at.place.label(), action.name));
    } else {
        let what = format!("the fuzz targets of {}", names.join(", "));
        // Services that run the targets of a project on computers of their own.
        let about = reasons(prose, &["oss-fuzz", "clusterfuzz"]);
        look_or_read(&mut answer, gates, &search, &what, about);
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether each surface that reads input from outside has a target, or \
         whether the targets run long enough.",
    )
}

/// Does it run a target? To build one finds no fault in the code.
fn fuzzes(run: &Run) -> bool {
    let Some(cargo) = &run.cargo else {
        return false;
    };
    let has = |wanted: &[&str]| {
        let mut words = cargo.arguments.iter();
        words.any(|word| wanted.contains(&word.as_str()))
    };
    match cargo.subcommand.as_str() {
        "fuzz" => has(&["run"]),
        "afl" | "ziggy" => has(&["fuzz"]),
        "hfuzz" => has(&["run"]),
        "bolero" => has(&["test"]),
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{gated, gates, read, written_about};
    use crate::workspace::Workspace;

    fn fuzzed() -> Workspace {
        let target = "[package]\nname = \"a-fuzz\"\n[dependencies]\nlibfuzzer-sys = \"0.4\"";
        read(&[
            ("Cargo.toml", "[package]\nname = \"a\""),
            ("src/lib.rs", ""),
            ("fuzz/Cargo.toml", target),
        ])
        .unwrap()
    }

    #[test]
    fn targets_have_to_run() {
        let followed = |command| {
            let verdict = check(&fuzzed(), &gates(&[command]), &[]);
            verdict.into_json()["followed"].clone()
        };
        assert_eq!(followed("cargo test"), json!(false));
        assert_eq!(followed("cargo fuzz build"), json!(false));
        assert_eq!(followed("cargo fuzz run a || true"), json!(false));
        assert_eq!(
            followed("cargo +nightly fuzz run a -- -max_total_time=60"),
            json!(null)
        );
        assert_eq!(followed("cargo hfuzz run a"), json!(null));
    }

    #[test]
    fn a_service_can_run_them() {
        let steps = "- uses: google/clusterfuzzlite/actions/run_fuzzers@v1";
        let verdict = check(&fuzzed(), &gated("on: push", steps), &[]).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(verdict["to_judge"], json!(null));
        let prose = written_about("OSS-Fuzz runs our targets.");
        let verdict = check(&fuzzed(), &gates(&["cargo test"]), &prose).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
    }

    #[test]
    fn without_a_target_a_check_cannot_tell() {
        let workspace = read(&[("Cargo.toml", "[package]\nname = \"a\"")]).unwrap();
        let verdict = check(&workspace, &gates(&["cargo test"]), &[]).into_json();
        assert_eq!(verdict["applicable"], json!(true));
        assert_eq!(verdict["followed"], json!(null));
    }
}
