//! Does a gate build each feature of a published library?

use std::collections::{BTreeMap, BTreeSet};

use serde_json::json;

use super::answer::Answer;
use super::lock_file::is_published;
use super::zero_warnings::off_by_default;
use crate::gates::{Cargo, Gates, Run};
use crate::libraries::{libraries, Library};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Judge the project.
pub fn check(workspace: &Workspace, gates: &Gates) -> Verdict {
    let manifests = &workspace.manifests;
    let libraries = libraries(workspace);
    let features = |package: &str| -> Vec<String> {
        let names = manifests.of(package).features().map(|(name, _)| name);
        names.map(str::to_string).collect()
    };
    let flagged: BTreeMap<&str, Vec<String>> = libraries
        .iter()
        .filter(|library| is_published(workspace, library.package))
        .map(|library| (library.package, features(library.package)))
        .filter(|(_, features)| !features.is_empty())
        .collect();
    let signals = json!({"gates": gates.signals(), "features": flagged});
    if flagged.is_empty() {
        let reason = "no library here can be published and has features";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let mut answer = Answer::default();
    for library in libraries
        .iter()
        .filter(|it| flagged.contains_key(it.package))
    {
        look_at(&mut answer, workspace, gates, library);
    }
    answer.into_verdict(
        signals,
        "A check of one state of the code cannot tell whether a change moved something into or \
         out of a feature.",
    )
}

fn look_at(answer: &mut Answer, workspace: &Workspace, gates: &Gates, library: &Library<'_>) {
    let package = library.package;
    let manifest = Place::manifest_of(package);
    let off = off_by_default(workspace, package);
    let checked = off
        .iter()
        .filter(|name| is_for_users(name) && !is_other_name(workspace, package, name, &off));
    let mut missing: Vec<&str> = Vec::new();
    let mut open = Vec::new();
    for feature in checked {
        let builds = |run: &Run| builds(workspace, package, run, feature);
        let search = gates.search(|run| builds(run) == Some(true)).on_any_day();
        if !search.sure.is_empty() {
            continue;
        }
        let unknown = gates.runs.iter().filter(|run| builds(run).is_none());
        let doubtful = search.doubtful.iter().map(|(run, _)| *run);
        let runs: Vec<Place> = doubtful
            .chain(unknown)
            .map(|run| run.at.place.clone())
            .collect();
        if runs.is_empty() {
            missing.push(feature);
        } else {
            open.push((feature.as_str(), runs));
        }
    }
    if let Some((_, places)) = open.first() {
        let names: Vec<&str> = open.iter().map(|(name, _)| *name).collect();
        let text = format!(
            "it is not clear that a gate builds {} with the feature(s) {} on each change",
            manifest.label(),
            names.join(", ")
        );
        answer.question(text, places.clone());
    }
    if !missing.is_empty() && library.is_beside_a_program {
        let text = format!(
            "no gate is seen to build {} with the feature(s) {}, and its library is beside a \
             program: does anybody else use it?",
            manifest.label(),
            missing.join(", ")
        );
        answer.question(text, vec![manifest.clone()]);
    } else if !missing.is_empty() {
        let what = format!(
            "a build of {} with the feature(s) {}",
            manifest.label(),
            missing.join(", ")
        );
        answer.look(gates, &gates.search(|_| false), &what);
    } else if open.is_empty() {
        answer.found(format!(
            "each feature of {} is in a build of a gate",
            manifest.label()
        ));
    }
    let mut names = workspace.manifests.of(package).features();
    let has_defaults = names.any(|(name, needs)| name == "default" && !needs.is_empty());
    let without = gates.search(|run| {
        let compiles = run.cargo.as_ref().filter(|cargo| cargo.compiles());
        compiles.is_some_and(|cargo| {
            cargo.has(&[
                "--no-default-features",
                "--each-feature",
                "--feature-powerset",
            ])
        })
    });
    if has_defaults && without.is_empty() && missing.is_empty() && gates.unseen().is_none() {
        let text = format!(
            "no gate builds {} with --no-default-features: does it still work for those who \
             leave the defaults out?",
            manifest.label()
        );
        answer.question(text, vec![manifest]);
    }
}

/// A name with a `_` in front is a sign that nobody else is to use it, and some names say
/// that they are for another compiler or for work on the library.
fn is_for_users(feature: &str) -> bool {
    let inner = [
        "nightly",
        "unstable",
        "rustc-dep",
        "bench",
        "docs",
        "test",
        "dev",
        "internal",
    ];
    !feature.starts_with('_') && !inner.iter().any(|word| feature.contains(word))
}

/// Is it only another name for features that a gate builds by itself: do the sources not name
/// it, and is what it switches on a feature here that is not among those that are `off`?
fn is_other_name(workspace: &Workspace, package: &str, feature: &str, off: &[String]) -> bool {
    let manifest = workspace.manifests.of(package);
    let mut features = manifest.features();
    let Some((_, needs)) = features.find(|(name, _)| *name == feature) else {
        return false;
    };
    let known: BTreeSet<&str> = manifest.features().map(|(name, _)| name).collect();
    let is_on = |need: &&str| known.contains(need) && !off.iter().any(|name| name == need);
    let quoted = format!("\"{feature}\"");
    let mut files = workspace.modules.iter().filter(|m| m.package == package);
    needs.iter().all(is_on) && !needs.is_empty() && !files.any(|m| m.source.contains(&quoted))
}

/// Does a command build a package with this feature? `None` when the command does not say.
fn builds(workspace: &Workspace, package: &str, run: &Run, feature: &str) -> Option<bool> {
    let Some(cargo) = run.cargo.as_ref().filter(|cargo| cargo.compiles()) else {
        return Some(false);
    };
    if cargo.has(&["--all-features", "--each-feature", "--feature-powerset"]) {
        return Some(true);
    }
    let asked = asked(cargo);
    let known: BTreeMap<&str, Vec<&str>> = workspace.manifests.of(package).features().collect();
    let mut on: BTreeSet<&str> = BTreeSet::new();
    let mut waiting: Vec<&str> = asked
        .iter()
        // `package/feature`
        .map(|name| name.rsplit('/').next().unwrap_or(name))
        .collect();
    while let Some(name) = waiting.pop() {
        if on.insert(name) {
            waiting.extend(known.get(name).into_iter().flatten().copied());
        }
    }
    if on.contains(feature) {
        return Some(true);
    }
    let words = cargo.arguments.iter();
    // `cargo test ${{ matrix.flags }}` can be any feature.
    let is_open = words.clone().any(|word| word.contains('$'));
    (!is_open).then_some(false)
}

/// The features that a command names.
fn asked(cargo: &Cargo) -> Vec<&str> {
    let mut lists = Vec::new();
    let mut words = cargo.arguments.iter().map(String::as_str);
    while let Some(word) = words.next() {
        if matches!(word, "--features" | "-F") {
            lists.extend(words.next());
        } else if let Some(list) = word.strip_prefix("--features=") {
            lists.push(list);
        } else if let Some(list) = word.strip_prefix("-F") {
            lists.push(list);
        }
    }
    let names = lists.into_iter().flat_map(|list| list.split([',', ' ']));
    names.filter(|name| !name.is_empty()).collect()
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{gates, read};

    fn answer(features: &str, commands: &[&str]) -> serde_json::Value {
        let manifest = format!("[package]\nname = \"a\"\n[features]\n{features}");
        let files = [("Cargo.toml", manifest.as_str()), ("src/lib.rs", "")];
        check(&read(&files).unwrap(), &gates(commands)).into_json()
    }

    #[test]
    fn a_gate_builds_each_feature() {
        let followed = |command| {
            let features = "json = [\"text\"]\ntext = []";
            answer(features, &[command])["followed"].clone()
        };
        for command in [
            "cargo test --all-features",
            "cargo check --features json",
            "cargo check --features=text,json",
            "cargo check -F a/json",
            "cargo hack check --each-feature",
        ] {
            assert_eq!(followed(command), json!(null), "{command}");
        }
        for command in [
            "cargo test",
            "cargo check --features text",
            "cargo test --all-features || true",
            "cargo fmt --all-features",
        ] {
            assert_eq!(followed(command), json!(false), "{command}");
        }
    }

    #[test]
    fn a_default_feature_is_in_every_build_and_a_person_asks_for_one_without() {
        let defaults = "default = [\"json\"]\njson = []";
        let verdict = answer(defaults, &["cargo test"]);
        assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
        let verdict = answer(
            defaults,
            &["cargo test", "cargo check --no-default-features"],
        );
        assert_eq!(verdict["to_judge"], json!(null));
    }

    #[test]
    fn what_a_command_leaves_open_a_person_reads() {
        let verdict = answer("json = []", &["cargo test $FLAGS"]);
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
    }

    #[test]
    fn a_feature_for_the_authors_is_no_promise() {
        let verdict = answer("_inner = []\nnightly = []", &["cargo test"]);
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(verdict["to_judge"], json!(null));
    }

    #[test]
    fn another_name_for_a_default_needs_no_build() {
        let features = "default = [\"std\"]\nstd = []\nuse_std = [\"std\"]";
        let commands = ["cargo test", "cargo check --no-default-features"];
        assert_eq!(answer(features, &commands)["followed"], json!(null));
    }

    #[test]
    fn a_person_judges_the_library_of_a_program() {
        let verdict = answer("json = []\n[[bin]]\nname = \"b\"", &["cargo test"]);
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
    }

    #[test]
    fn a_library_without_features_has_none_to_keep() {
        assert_eq!(answer("", &["cargo test"])["applicable"], json!(false));
    }
}
