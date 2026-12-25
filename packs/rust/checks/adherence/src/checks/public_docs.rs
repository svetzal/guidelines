//! Does a gate build the documentation of the libraries, with the warnings of rustdoc
//! denied?

use std::cmp::Reverse;

use serde_json::json;
use toml::{Table, Value};

use super::answer::{Answer, places};
use super::zero_warnings::{
    build_denies_warnings, denied_lints, flags, is_denied, rustc_denies_warnings,
};
use crate::folder::HERE;
use crate::gates::{Gates, Run, Search, is_dynamic};
use crate::libraries::{Library, libraries};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// To deny one of these makes an error of a broken link, which is the least that a gate on
/// documentation has to find.
const LINTS: [&str; 3] = [
    "warnings",
    "rustdoc::all",
    "rustdoc::broken_intra_doc_links",
];

const NOT_DENIED: &str =
    "cargo doc runs without the warnings of rustdoc denied, so a broken link stops nothing";

/// Does a warning of rustdoc stop the build?
#[derive(Clone, Copy, PartialEq, Eq)]
enum Denied {
    Yes,
    /// Nobody can tell from the files, for this reason.
    Unsure(&'static str),
    No,
}

/// Judge the project.
pub fn check(workspace: &Workspace, gates: &Gates) -> Verdict {
    let libraries: Vec<(Library<'_>, Denied)> = libraries(workspace)
        .into_iter()
        .map(|library| (library, in_library(workspace, &library)))
        .collect();
    let denying = libraries
        .iter()
        .filter(|(_, denied)| *denied == Denied::Yes);
    let signals = json!({
        "gates": gates.signals(),
        "libraries": paths(&libraries),
        "libraries_that_deny_warnings_of_rustdoc": paths(denying),
    });
    if libraries.is_empty() {
        let reason = "no crate here has a library, so there is no public API to document";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let mut answer = Answer::default();
    let mut docs = gates.search(|run| run.is("doc") || run.is("rustdoc"));
    docs.sure
        .sort_by_key(|run| in_run(run, gates) != Denied::Yes);
    if answer.look(gates, &docs, "cargo doc") {
        judge(&mut answer, workspace, gates, &libraries, &docs);
    }
    answer.into_settled_verdict(
        signals,
        "A check cannot tell whether the documentation builds.",
    )
}

fn paths<'l, 'w: 'l>(
    libraries: impl IntoIterator<Item = &'l (Library<'w>, Denied)>,
) -> Vec<&'w str> {
    let libraries = libraries.into_iter();
    libraries
        .map(|(library, _)| library.root.path.as_str())
        .collect()
}

fn judge(
    answer: &mut Answer,
    workspace: &Workspace,
    gates: &Gates,
    libraries: &[(Library<'_>, Denied)],
    docs: &Search<'_>,
) {
    let by_libraries = libraries.iter().all(|(_, denied)| *denied == Denied::Yes);
    let denies = |run: &Run| by_libraries || in_run(run, gates) == Denied::Yes;
    let good: Vec<&Run> = docs
        .sure
        .iter()
        .copied()
        .filter(|run| denies(run))
        .collect();
    if !good.is_empty() {
        answer.found("the warnings of rustdoc are denied there");
        if libraries.len() > 1 && !good.iter().any(|run| is_about_all(run, workspace)) {
            let text = "cargo doc runs with warnings denied, and it may leave a library out: it \
                        does not ask for the whole workspace";
            answer.question(text, places(good));
        }
        return;
    }
    let unsure = |run: &&'_ Run| match in_run(run, gates) {
        Denied::Unsure(why) => Some((why, places([*run]))),
        Denied::Yes | Denied::No => None,
    };
    if let Some((run, why)) = docs.doubtful.iter().find(|(run, _)| denies(run)) {
        let text = format!("{NOT_DENIED}, and there is a run that denies them, but {why}");
        answer.question(text, places([*run]));
    } else if let Some((why, places)) = docs.sure.iter().find_map(unsure) {
        answer.question(
            format!("cargo doc may not have warnings denied: {why}"),
            places,
        );
    } else if let Some((why, places)) = gates.unseen() {
        let text = format!("{NOT_DENIED}, in the runs that are seen: {why}");
        answer.question(text, places);
    } else if libraries.iter().any(|(_, denied)| *denied != Denied::No) {
        let left = libraries.iter().filter_map(place_to_look);
        let text = format!("{NOT_DENIED}, unless each library denies them itself");
        answer.question(text, left.collect());
    } else {
        answer.fault(NOT_DENIED, places(docs.sure.iter().copied()));
    }
}

/// Where a person sees whether a library denies the warnings, when that is not clear.
fn place_to_look((library, denied): &(Library<'_>, Denied)) -> Option<Place> {
    match denied {
        Denied::Yes => None,
        Denied::Unsure(_) => Some(Place::file(&library.root.path)),
        Denied::No => Some(Place::manifest_of(library.package)),
    }
}

/// Does the run ask for every library of the workspace?
fn is_about_all(run: &Run, workspace: &Workspace) -> bool {
    let has_root_package = workspace.manifests.of(HERE).has_package();
    run.cargo.as_ref().is_some_and(|cargo| {
        cargo.is("doc")
            && !cargo.has(&["-p", "--package", "--exclude"])
            // Without the option, Cargo takes the package of the folder alone.
            && (!has_root_package || cargo.has(&["--workspace", "--all"]))
    })
}

/// What the command, its variables and the settings of Cargo say. `RUSTFLAGS` is not among
/// them, because rustdoc does not get it.
fn in_run(run: &Run, gates: &Gates) -> Denied {
    // `cargo doc` takes no flags after a `--`.
    let after = run.cargo.as_ref().filter(|cargo| cargo.is("rustdoc"));
    let after = after.map_or(&[][..], |cargo| &cargo.rest);
    let variables = ["RUSTDOCFLAGS", "CARGO_BUILD_RUSTDOCFLAGS"];
    let flags = flags(run, gates, &variables, "rustdocflags");
    let mut words = after.iter().chain(&flags);
    if denies(after) || denies(&flags) || build_denies_warnings(run, gates) {
        Denied::Yes
    } else if words.any(|word| is_dynamic(word)) {
        Denied::Unsure("its flags are worked out when it runs")
    } else if run.words.iter().any(|word| word.contains("rustdocflags")) {
        Denied::Unsure("it has flags for rustdoc in its --config")
    } else if has_flags_for_a_target(&gates.cargo_config) {
        Denied::Unsure("the settings of Cargo have rustdocflags for a target")
    } else {
        Denied::No
    }
}

fn has_flags_for_a_target(config: &Table) -> bool {
    let targets = config.get("target").and_then(Value::as_table);
    let mut targets = targets.into_iter().flat_map(Table::values);
    targets.any(|target| target.get("rustdocflags").is_some())
}

fn denies(words: &[String]) -> bool {
    denied_lints(words).any(is_enough)
}

fn is_enough(lint: &str) -> bool {
    LINTS.contains(&lint.replace('-', "_").as_str())
}

/// What the lints of a library say, in its `Cargo.toml` and at the top of its source.
fn in_library(workspace: &Workspace, library: &Library<'_>) -> Denied {
    let lints = workspace.manifests.lints_in_force(library.package);
    // Cargo hands `warnings` of `[lints.rust]` to rustdoc too.
    if lints.is_ok_and(|lints| rustc_denies_warnings(lints) || denies_broken_links(lints)) {
        return Denied::Yes;
    }
    if library.root.unread.is_some() {
        return Denied::Unsure("its source cannot be parsed");
    }
    let attributes = library.root.facts.crate_attrs.iter();
    let mut found = Denied::No;
    for attribute in attributes {
        let attribute: String = attribute.split_whitespace().collect();
        let names_a_lint = attribute.split(['(', ')', ',']).any(is_enough);
        if names_a_lint && (attribute.starts_with("deny(") || attribute.starts_with("forbid(")) {
            return Denied::Yes;
        }
        if names_a_lint && (attribute.contains(",deny(") || attribute.contains(",forbid(")) {
            found = Denied::Unsure("it denies them under a condition");
        }
    }
    found
}

/// Does `[lints.rustdoc]` make an error of a broken link?
///
/// Cargo hands the lints over by priority, and those with the same one in the reverse order
/// of their names. The last one that is about a link counts.
fn denies_broken_links(lints: &Table) -> bool {
    let rules = lints.get("rustdoc").and_then(Value::as_table);
    let priority = |rule: &Value| rule.get("priority").and_then(Value::as_integer);
    rules
        .into_iter()
        .flatten()
        .map(|(name, rule)| (name.replace('-', "_"), rule))
        .filter(|(name, _)| name == "all" || name == "broken_intra_doc_links")
        .max_by_key(|(name, rule)| (priority(rule).unwrap_or_default(), Reverse(name.clone())))
        .is_some_and(|(_, rule)| is_denied(rule))
}

#[cfg(test)]
mod tests {
    use serde_json::{Value, json};

    use super::check;
    use crate::gates::Gates;
    use crate::testing::{gated, gates, gates_in, read};

    const PLAIN: &str = "[package]\nname = \"a\"";
    const DENIED: &str = "RUSTDOCFLAGS='-D warnings' cargo doc";

    fn judged(manifest: &str, source: &str, gates: &Gates) -> Value {
        let files = [("Cargo.toml", manifest), ("src/lib.rs", source)];
        check(&read(&files).unwrap(), gates).into_json()
    }

    fn followed(manifest: &str, source: &str, command: &str) -> Value {
        judged(manifest, source, &gates(&[command]))["followed"].clone()
    }

    /// The answer for a gate that runs plain `cargo doc` with these settings of Cargo.
    fn with_settings(settings: &str, command: &str) -> Value {
        let list = json!({"gates": [{"command": command}]}).to_string();
        let files = [
            (".hone-gates.json", &*list),
            (".cargo/config.toml", settings),
        ];
        judged(PLAIN, "", &gates_in(&files))["followed"].clone()
    }

    #[test]
    fn the_command_can_deny_warnings() {
        for command in [
            DENIED,
            "RUSTDOCFLAGS=-Dwarnings cargo d --no-deps",
            "RUSTDOCFLAGS='--cfg docsrs --deny=warnings' cargo doc",
            "RUSTDOCFLAGS='-D rustdoc::all' cargo doc",
            "RUSTDOCFLAGS='-D rustdoc::broken-intra-doc-links' cargo doc",
            "CARGO_BUILD_RUSTDOCFLAGS='-D warnings' cargo doc",
            "CARGO_BUILD_WARNINGS=deny cargo doc",
            "cargo rustdoc -- -D warnings",
        ] {
            assert_eq!(followed(PLAIN, "", command), json!(true), "{command}");
        }
    }

    #[test]
    fn a_run_that_lets_warnings_through_is_a_fault() {
        for command in [
            "cargo doc --no-deps",
            "cargo rustdoc",
            "RUSTFLAGS='-D warnings' cargo doc",
            "RUSTDOCFLAGS='-W warnings' cargo doc",
            "RUSTDOCFLAGS='-D rustdoc::bare_urls' cargo doc",
            "RUSTDOCFLAGS='' CARGO_BUILD_RUSTDOCFLAGS='-D warnings' cargo doc",
            "cargo doc -- -D warnings",
        ] {
            assert_eq!(followed(PLAIN, "", command), json!(false), "{command}");
        }
        let steps = "- run: cargo test\n- run: cargo doc";
        let verdict = judged(PLAIN, "", &gated("on: push", steps));
        let place = json!([{"path": ".github/workflows/ci.yml", "line": 7}]);
        assert_eq!(verdict["locations"], place);
    }

    #[test]
    fn no_run_at_all_is_a_fault() {
        assert_eq!(followed(PLAIN, "", "cargo test"), json!(false));
        assert_eq!(followed(PLAIN, "", "./check.sh"), json!(null));
        assert_eq!(
            followed(PLAIN, "", &format!("{DENIED} || true")),
            json!(false)
        );
    }

    #[test]
    fn the_settings_of_cargo_can_deny_warnings() {
        let build = "[build]\nrustdocflags = [\"-D\", \"warnings\"]";
        assert_eq!(with_settings(build, "cargo doc"), json!(true));
        let over = "RUSTDOCFLAGS='--cfg docsrs' cargo doc";
        assert_eq!(with_settings(build, over), json!(false));
        let warnings = "[build]\nwarnings = \"deny\"";
        assert_eq!(with_settings(warnings, "cargo doc"), json!(true));
        let for_rustc = "[build]\nrustflags = \"-D warnings\"";
        assert_eq!(with_settings(for_rustc, "cargo doc"), json!(false));
    }

    #[test]
    fn the_lints_of_the_project_can_deny_warnings() {
        for (lints, expected) in [
            ("[lints.rustdoc]\nall = \"deny\"", true),
            ("[lints.rustdoc]\nbroken_intra_doc_links = \"forbid\"", true),
            (
                "[lints.rustdoc]\nbroken-intra-doc-links = { level = \"deny\" }",
                true,
            ),
            ("[lints.rust]\nwarnings = \"deny\"", true),
            ("[lints.rustdoc]\nbare_urls = \"deny\"", false),
            ("[lints.rustdoc]\nall = \"warn\"", false),
            // Tried with Cargo 1.100: the lint with the higher priority counts, and the
            // group when both have the same.
            (
                "[lints.rustdoc]\nall = { level = \"deny\", priority = -1 }\nbroken_intra_doc_links = \"warn\"",
                false,
            ),
            (
                "[lints.rustdoc]\nall = \"deny\"\nbroken_intra_doc_links = \"warn\"",
                true,
            ),
        ] {
            let manifest = format!("{PLAIN}\n{lints}");
            assert_eq!(
                followed(&manifest, "", "cargo doc"),
                json!(expected),
                "{lints}"
            );
        }
    }

    #[test]
    fn the_source_of_the_library_can_deny_warnings() {
        for (source, expected) in [
            ("#![deny(rustdoc::all)]", json!(true)),
            (
                "#![forbid(unsafe_code, rustdoc::broken_intra_doc_links)]",
                json!(true),
            ),
            ("#![deny(warnings)]", json!(true)),
            ("#![warn(rustdoc::all)]", json!(false)),
            ("#![deny(missing_docs)]", json!(false)),
            ("#![cfg_attr(doc, deny(rustdoc::all))]", json!(null)),
            ("fn broken( {", json!(null)),
        ] {
            assert_eq!(followed(PLAIN, source, "cargo doc"), expected, "{source}");
        }
    }

    #[test]
    fn what_is_worked_out_later_is_for_a_person() {
        for command in [
            "RUSTDOCFLAGS=$FLAGS cargo doc",
            "cargo doc --config 'build.rustdocflags=\"-Dwarnings\"'",
        ] {
            assert_eq!(followed(PLAIN, "", command), json!(null), "{command}");
        }
        let target = "[target.'cfg(unix)']\nrustdocflags = \"-D warnings\"";
        assert_eq!(with_settings(target, "cargo doc"), json!(null));
        let verdict = judged(PLAIN, "", &gates(&["cargo doc", "./more.sh"]));
        assert_eq!(verdict["followed"], json!(null));
    }

    #[test]
    fn a_good_run_under_a_condition_is_for_a_person() {
        let good = "- run: cargo doc\n  if: matrix.docs\n  env:\n    RUSTDOCFLAGS: -D warnings";
        for steps in [good.to_string(), format!("- run: cargo doc\n{good}")] {
            let verdict = judged(PLAIN, "", &gated("on: push", &steps));
            assert_eq!(verdict["followed"], json!(null), "{steps}");
            assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1, "{steps}");
        }
    }

    #[test]
    fn one_run_with_warnings_denied_is_enough() {
        let verdict = judged(PLAIN, "", &gates(&["cargo doc", DENIED]));
        assert_eq!(verdict["followed"], json!(true));
    }

    /// Two libraries. The first one has these lints, and the `Cargo.toml` above them this.
    fn two(root: &str, lints: &str, command: &str) -> Value {
        let first = format!("{PLAIN}\n{lints}");
        let workspace = read(&[
            ("Cargo.toml", root),
            ("a/Cargo.toml", &first),
            ("a/src/lib.rs", ""),
            (
                "b/Cargo.toml",
                "[package]\nname = \"b\"\n[lints]\nworkspace = true",
            ),
            ("b/src/lib.rs", ""),
        ]);
        check(&workspace.unwrap(), &gates(&[command])).into_json()
    }

    #[test]
    fn each_library_has_to_deny_warnings_when_the_gate_does_not() {
        let own = "[lints.rustdoc]\nall = \"deny\"";
        let shared =
            "[workspace]\nmembers = [\"a\", \"b\"]\n[workspace.lints.rustdoc]\nall = \"deny\"";
        assert_eq!(two(shared, own, "cargo doc")["followed"], json!(true));
        let bare = "[workspace]\nmembers = [\"a\", \"b\"]";
        let verdict = two(bare, own, "cargo doc");
        assert_eq!(verdict["followed"], json!(null));
        let places = json!([{"path": "b/Cargo.toml"}]);
        assert_eq!(verdict["to_judge"][0]["locations"], places);
        assert_eq!(two(bare, "", "cargo doc")["followed"], json!(false));
    }

    #[test]
    fn a_run_for_a_part_of_the_workspace_does_not_settle_it() {
        let bare = "[workspace]\nmembers = [\"a\", \"b\"]";
        let with_package = format!("{bare}\n[package]\nname = \"c\"");
        for (root, command, expected) in [
            (bare, DENIED, json!(true)),
            (bare, "RUSTDOCFLAGS=-Dwarnings cargo doc -p a", json!(null)),
            (bare, "cargo rustdoc -p a -- -D warnings", json!(null)),
            (&with_package, DENIED, json!(null)),
            (
                &with_package,
                "RUSTDOCFLAGS=-Dwarnings cargo doc --workspace",
                json!(true),
            ),
        ] {
            assert_eq!(two(root, "", command)["followed"], expected, "{command}");
        }
    }

    #[test]
    fn a_project_without_a_library_has_nothing_to_document() {
        let program = [("Cargo.toml", PLAIN), ("src/main.rs", "pub fn a() {}")];
        let verdict = check(&read(&program).unwrap(), &gates(&["cargo test"])).into_json();
        assert_eq!(verdict["applicable"], json!(false));
    }
}
