//! Do the gates check the format, with a style that is the one of the edition?

use std::collections::BTreeSet;

use serde_json::json;
use toml::{Table, Value};

use super::answer::Answer;
use crate::gates::{Gates, Run};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Judge the project. `settings` is its `rustfmt.toml`, with its place.
pub fn check(workspace: &Workspace, gates: &Gates, settings: Option<&(Place, Table)>) -> Verdict {
    let editions: BTreeSet<&str> = workspace
        .packages()
        .map(|package| workspace.edition(package))
        .collect();
    let set = |key: &str| {
        settings
            .and_then(|(_, table)| table.get(key))
            .and_then(Value::as_str)
    };
    // rustfmt takes the style from the edition when no style is named.
    let style = set("style_edition");
    let signals = json!({
        "gates": gates.signals(),
        "editions": editions,
        "style_edition": style,
        "edition_in_the_settings_of_rustfmt": set("edition"),
    });

    let mut answer = Answer::default();
    let checks = gates.search(|run| checks_format(run) || is_followed_by_a_diff(run, gates));
    answer.look(gates, &checks, "cargo fmt --check");
    for (key, value) in [("style_edition", style), ("edition", set("edition"))] {
        let (Some(value), Some((file, _))) = (value, settings) else {
            continue;
        };
        let path = file.label();
        let others: Vec<&str> = editions.iter().copied().filter(|e| *e != value).collect();
        if others.is_empty() {
            answer.found(format!("{path} has {key} {value}, as the packages do"));
            continue;
        }
        let text = format!(
            "{path} has {key} {value}, and packages here have edition {}",
            others.join(" and ")
        );
        let places = vec![file.clone()];
        if key == "edition" {
            // `cargo fmt` hands the edition of the package to rustfmt, and that one wins.
            let text = format!(
                "{text}: cargo fmt does not use this setting, but does an editor or rustfmt by \
                 itself?"
            );
            answer.question(text, places);
        } else if others.len() == editions.len() {
            answer.fault(text, places);
        } else {
            answer.question(text, places);
        }
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether the format is right now, or whether a change reformats \
         code that it is not about.",
    )
}

/// `cargo fmt --check`, and the same for `rustfmt`.
pub(super) fn checks_format(run: &Run) -> bool {
    match &run.cargo {
        Some(cargo) => {
            cargo.is("fmt")
                && (cargo.has(&["--check"]) || cargo.rest.iter().any(|word| word == "--check"))
        }
        None => run.words[0] == "rustfmt" && run.words.iter().any(|word| word == "--check"),
    }
}

/// `cargo fmt` and then `git diff --exit-code` fails on the same code.
fn is_followed_by_a_diff(run: &Run, gates: &Gates) -> bool {
    run.is("fmt")
        && gates.runs.iter().any(|other| {
            other.at.job == run.at.job
                && other
                    .words
                    .starts_with(&["git".to_string(), "diff".to_string()])
                && other
                    .words
                    .iter()
                    .any(|word| word == "--exit-code" || word == "--quiet")
        })
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{gated, gates, workspace_of};
    use crate::verdict::Place;

    const PACKAGE: &str = "[package]\nname = \"a\"\nedition = \"2024\"";

    fn followed(settings: &str, command: &str) -> serde_json::Value {
        let settings = (Place::file("rustfmt.toml"), settings.parse().unwrap());
        check(&workspace_of(PACKAGE), &gates(&[command]), Some(&settings)).into_json()["followed"]
            .clone()
    }

    #[test]
    fn the_format_has_to_be_checked_and_not_only_applied() {
        for command in [
            "cargo fmt --check",
            "cargo fmt --all -- --check",
            "rustfmt --check src/lib.rs",
        ] {
            assert_eq!(followed("", command), json!(null), "{command}");
        }
        for command in [
            "cargo fmt",
            "cargo test -- --check",
            "cargo fmt --check || true",
        ] {
            assert_eq!(followed("", command), json!(false), "{command}");
        }
        let steps = "- run: cargo fmt\n- run: git diff --exit-code";
        let verdict = check(&workspace_of(PACKAGE), &gated("on: push", steps), None).into_json();
        assert_eq!(verdict["followed"], json!(null));
    }

    #[test]
    fn a_style_of_another_edition_is_a_fault() {
        let command = "cargo fmt --check";
        assert_eq!(followed("style_edition = \"2024\"", command), json!(null));
        assert_eq!(followed("style_edition = \"2021\"", command), json!(false));
        assert_eq!(followed("edition = \"2021\"", command), json!(null));
        assert_eq!(followed("max_width = 100", command), json!(null));
    }
}
