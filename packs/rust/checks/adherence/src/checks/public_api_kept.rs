//! Does a project that publishes a library from its gates look for a break first?

use serde_json::json;

use super::answer::Answer;
use super::lock_file::is_published;
use super::prose::{look_or_read, reasons, Prose};
use crate::gates::{Force, Gates, Run};
use crate::libraries::{libraries, Library};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Judge the project.
pub fn check(workspace: &Workspace, gates: &Gates, prose: &[Prose]) -> Verdict {
    let (alone, beside): (Vec<Library<'_>>, Vec<_>) = libraries(workspace)
        .into_iter()
        .filter(|library| is_published(workspace, library.package))
        .partition(|library| !library.is_beside_a_program);
    let packages = |found: &[Library<'_>]| -> Vec<String> {
        found.iter().map(|it| it.package.to_string()).collect()
    };
    let signals = json!({
        "gates": gates.signals(),
        "published_libraries": packages(&alone),
        "published_libraries_beside_a_program": packages(&beside),
    });
    if alone.is_empty() && beside.is_empty() {
        let reason = "no library here can be published";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let publishing: Vec<&Run> = gates.runs.iter().filter(|run| publishes(run)).collect();
    let promises = |library: &&Library<'_>| {
        let version = workspace
            .manifests
            .package_key(library.package, "version")
            .and_then(toml::Value::as_str);
        // Cargo takes every 0.0.x as a break of the one before.
        version.is_some_and(|version| !version.starts_with("0.0."))
    };
    let bound: Vec<&Library<'_>> = alone.iter().filter(promises).collect();
    let mut answer = Answer::default();
    let search = gates.search(compares).on_any_day();
    let releases = gates.actions.iter().find(|action| {
        // It compares the API with the last release, unless it is told not to.
        action.name.contains("release-plz") && !matches!(action.at.force, Force::Passes(_))
    });
    let is_compared = !search.sure.is_empty() || releases.is_some();
    if let Some(action) = releases {
        answer.found(format!(
            "{} uses {}, which looks for a break before a release",
            action.at.place.label(),
            action.name
        ));
    } else if is_compared || (!publishing.is_empty() && !bound.is_empty()) {
        let what = match publishing.first() {
            Some(run) => format!(
                "cargo semver-checks, though {} publishes a library",
                run.at.place.label()
            ),
            None => "cargo semver-checks".to_string(),
        };
        let words = ["semver-checks", "public-api"];
        look_or_read(&mut answer, gates, &search, &what, reasons(prose, &words));
    } else {
        let libraries = alone.iter().chain(&beside);
        let places: Vec<Place> = libraries.map(|it| Place::manifest_of(it.package)).collect();
        answer.question(
            "a library here can be published, and it is not seen that a gate compares its public \
             API with the last release: do others depend on it?",
            places,
        );
    }
    answer.into_verdict(
        signals,
        "A check of one state of the code cannot tell what a change took away, or whether the \
         behavior changed.",
    )
}

/// A dry run publishes nothing.
fn publishes(run: &Run) -> bool {
    let cargo = run.cargo.as_ref().filter(|cargo| cargo.is("publish"));
    cargo.is_some_and(|cargo| !cargo.has(&["--dry-run", "-n"]))
}

fn compares(run: &Run) -> bool {
    run.is("semver-checks") || run.is("public-api") || {
        run.words.first().is_some_and(|word| word == "release-plz")
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{gated, gates, read, written_about};

    fn answer(manifest: &str, commands: &[&str], prose: &str) -> serde_json::Value {
        let files = [("Cargo.toml", manifest), ("src/lib.rs", "pub fn a() {}")];
        let prose = written_about(prose);
        check(&read(&files).unwrap(), &gates(commands), &prose).into_json()
    }

    const LIBRARY: &str = "[package]\nname = \"a\"\nversion = \"1.2.0\"";

    #[test]
    fn who_publishes_from_a_gate_compares_first() {
        let followed = |commands: &[&str]| answer(LIBRARY, commands, "")["followed"].clone();
        assert_eq!(followed(&["cargo test", "cargo publish"]), json!(false));
        assert_eq!(
            followed(&["cargo semver-checks || true", "cargo publish"]),
            json!(false)
        );
        assert_eq!(
            followed(&["cargo semver-checks", "cargo publish"]),
            json!(null)
        );
        assert_eq!(
            followed(&["cargo public-api diff", "cargo publish"]),
            json!(null)
        );
        assert_eq!(followed(&["./ci.sh", "cargo publish"]), json!(null));
    }

    #[test]
    fn an_action_can_compare() {
        let library = read(&[("Cargo.toml", LIBRARY), ("src/lib.rs", "")]).unwrap();
        let steps = "- uses: release-plz/action@v0.5\n- run: cargo publish";
        let verdict = check(&library, &gated("on: push", steps), &[]).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(verdict["to_judge"], json!(null));
    }

    #[test]
    fn a_person_says_whether_others_depend_on_it() {
        let early = "[package]\nname = \"a\"\nversion = \"0.0.3\"";
        let program = "[package]\nname = \"a\"\nversion = \"1.0.0\"\n[[bin]]\nname = \"b\"";
        for (manifest, command, prose) in [
            (LIBRARY, "cargo test", ""),
            (LIBRARY, "cargo publish --dry-run", ""),
            (LIBRARY, "cargo publish", "Run cargo semver-checks by hand."),
            (early, "cargo publish", ""),
            (program, "cargo publish", ""),
        ] {
            let verdict = answer(manifest, &[command], prose);
            assert_eq!(verdict["followed"], json!(null), "{command}");
            assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
        }
    }

    #[test]
    fn what_stays_at_home_promises_nothing() {
        let home = "[package]\nname = \"a\"\npublish = false";
        assert_eq!(answer(home, &[], "")["applicable"], json!(false));
    }
}
