//! Do the gates run Clippy on all targets and features, with warnings denied?

use std::collections::{BTreeMap, BTreeSet};

use serde_json::json;
use toml::{Table, Value};

use super::answer::{places, Answer};
use crate::gates::{Cargo, Gates, Run, Search};
use crate::verdict::Verdict;
use crate::workspace::Workspace;

const FEATURES: [&str; 7] = [
    "--all-features",
    "--features",
    "-F",
    "--each-feature",
    "--feature-powerset",
    "--feature",
    "--optional-deps",
];

/// Judge the project.
pub fn check(workspace: &Workspace, gates: &Gates) -> Verdict {
    let needed = Needed::of(workspace);
    let signals = json!({
        "gates": gates.signals(),
        "targets_beside_the_code_that_ships": needed.targets,
        "features_that_are_off_by_default": needed.features,
    });
    let mut answer = Answer::default();
    let mut clippy = gates.search(|run| run.is("clippy"));
    clippy
        .sure
        .sort_by_key(|run| faults(run, workspace, gates, &needed).len());
    if answer.look(gates, &clippy, "cargo clippy") {
        judge(&mut answer, workspace, gates, &needed, &clippy);
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether Clippy passes, or whether the lints were chosen well.",
    )
}

/// The run with the fewest faults is the one that counts.
fn judge(
    answer: &mut Answer,
    workspace: &Workspace,
    gates: &Gates,
    needed: &Needed,
    clippy: &Search<'_>,
) {
    let runs = &clippy.sure;
    let least = runs
        .iter()
        .map(|run| faults(run, workspace, gates, needed))
        .min_by_key(Vec::len)
        .unwrap_or_default();
    let all = |fault: &String| {
        runs.iter()
            .all(|run| faults(run, workspace, gates, needed).contains(fault))
    };
    for fault in least {
        if !all(&fault) {
            // Two runs together have everything, and neither has it alone.
            let text = format!("no single run of Clippy is complete: {fault}");
            answer.question(text, places(runs.iter().copied()));
        } else if let Some((run, why)) = clippy
            .doubtful
            .iter()
            .find(|(run, _)| !faults(run, workspace, gates, needed).contains(&fault))
        {
            let text = format!("{fault}, and there is a run without this fault, but {why}");
            answer.question(text, places([*run]));
        } else if let Some((why, places)) = gates.unseen() {
            answer.question(format!("{fault}, in the runs that are seen: {why}"), places);
        } else if fault == NOT_DENIED && denies_in_source(workspace) {
            let text = format!("{fault}, and some crates deny warnings in their source");
            answer.question(text, places(runs.iter().copied()));
        } else {
            answer.fault(fault, places(runs.iter().copied()));
        }
    }
}

const NOT_DENIED: &str = "Clippy runs without `-D warnings`, so a warning stops nothing";

fn faults(run: &Run, workspace: &Workspace, gates: &Gates, needed: &Needed) -> Vec<String> {
    let Some(cargo) = &run.cargo else {
        return Vec::new();
    };
    let mut faults = Vec::new();
    if !denies_warnings(run, workspace, gates) {
        faults.push(NOT_DENIED.to_string());
    }
    let left_out = needed.targets_left_out(cargo);
    if !left_out.is_empty() {
        let left_out = left_out.join(" and ");
        faults.push(format!(
            "Clippy runs without `--all-targets`, so it does not see the {left_out}"
        ));
    }
    if !needed.features.is_empty() && !cargo.has(&FEATURES) {
        let features: Vec<&str> = needed.features.iter().map(String::as_str).collect();
        faults.push(format!(
            "Clippy runs without `--all-features`, so it does not see the code behind {}",
            features.join(", ")
        ));
    }
    faults
}

/// Does a warning make this run of Clippy fail?
pub(super) fn denies_warnings(run: &Run, workspace: &Workspace, gates: &Gates) -> bool {
    let denies = |words: &[String]| denied_lints(words).any(|lint| lint == "warnings");
    let variables = ["RUSTFLAGS", "CARGO_BUILD_RUSTFLAGS", "CLIPPY_ARGS"];
    run.cargo.as_ref().is_some_and(|cargo| denies(&cargo.rest))
        || denies(&flags(run, gates, &variables, "rustflags"))
        || build_denies_warnings(run, gates)
        || denied_in_manifests(workspace)
}

/// The flags that a run hands to the compiler or to rustdoc: those in the first of these
/// variables that is set, or else those under this key of `[build]` in the settings of Cargo.
pub(super) fn flags(run: &Run, gates: &Gates, variables: &[&str], key: &str) -> Vec<String> {
    let split = |text: &str| text.split_whitespace().map(str::to_string).collect();
    if let Some(text) = variables.iter().find_map(|name| run.env.get(*name)) {
        return split(text);
    }
    let build = gates.cargo_config.get("build");
    match build.and_then(|build| build.get(key)) {
        Some(Value::String(text)) => split(text),
        Some(Value::Array(words)) => {
            let words = words.iter().filter_map(Value::as_str);
            words.map(str::to_string).collect()
        }
        _ => Vec::new(),
    }
}

/// Does Cargo itself make an error of each warning in the code of the project?
pub(super) fn build_denies_warnings(run: &Run, gates: &Gates) -> bool {
    let from_env = run.env.get("CARGO_BUILD_WARNINGS").map(String::as_str);
    let setting = from_env.or_else(|| gates.cargo_config.get("build")?.get("warnings")?.as_str());
    setting == Some("deny")
}

/// The lints that flags deny or forbid, in each way that rustc takes them: `-D warnings`,
/// `-Dwarnings` and `--deny=warnings`.
pub(super) fn denied_lints(words: &[String]) -> impl Iterator<Item = &str> {
    let is_level = |word: &str| matches!(word, "-D" | "--deny" | "-F" | "--forbid");
    let joined = words.iter().filter_map(|word| {
        let mut levels = ["--deny=", "--forbid=", "-D", "-F"].into_iter();
        levels.find_map(|level| word.strip_prefix(level))
    });
    let apart = words.windows(2).filter(move |pair| is_level(&pair[0]));
    joined.chain(apart.map(|pair| pair[1].as_str()))
}

/// Does every package have `warnings = "deny"` in its lints for rustc?
fn denied_in_manifests(workspace: &Workspace) -> bool {
    let manifests = &workspace.manifests;
    let mut packages = workspace.packages().peekable();
    packages.peek().is_some()
        && packages.all(|package| {
            let lints = manifests.lints_in_force(package);
            lints.is_ok_and(rustc_denies_warnings)
        })
}

/// Do these `[lints]` have `warnings = "deny"` for rustc?
pub(super) fn rustc_denies_warnings(lints: &Table) -> bool {
    let rule = lints.get("rust").and_then(|rules| rules.get("warnings"));
    rule.is_some_and(is_denied)
}

/// Is the level of this entry of `[lints]` one that stops a build?
pub(super) fn is_denied(rule: &Value) -> bool {
    let level = rule.get("level").unwrap_or(rule).as_str();
    matches!(level, Some("deny" | "forbid"))
}

fn denies_in_source(workspace: &Workspace) -> bool {
    workspace
        .modules
        .iter()
        .flat_map(|module| &module.facts.crate_attrs)
        .any(|attribute| {
            (attribute.starts_with("deny") || attribute.starts_with("forbid"))
                && attribute.contains("warnings")
        })
}

/// What the plain command does not look at.
struct Needed {
    /// Tests, benchmarks and examples, as far as there are any.
    targets: BTreeSet<&'static str>,
    features: BTreeSet<String>,
}

impl Needed {
    fn of(workspace: &Workspace) -> Self {
        let mut targets = BTreeSet::new();
        for module in &workspace.modules {
            if module.path_in_package.starts_with("benches/") {
                targets.insert("benchmarks");
            } else if module.path_in_package.starts_with("tests/")
                || !module.facts.test_spans.is_empty()
            {
                targets.insert("tests");
            }
        }
        let features = workspace
            .packages()
            .flat_map(|package| off_by_default(workspace, package))
            .collect();
        Self { targets, features }
    }

    fn targets_left_out(&self, cargo: &Cargo) -> Vec<&'static str> {
        let covered = |target: &str| {
            let option = match target {
                "tests" => ["--tests", "--test"],
                _ => ["--benches", "--bench"],
            };
            cargo.has(&["--all-targets"]) || cargo.has(&option)
        };
        let targets = self.targets.iter().copied();
        targets.filter(|target| !covered(target)).collect()
    }
}

/// The features that no build of the workspace has unless somebody asks for them on the
/// command line.
pub(super) fn off_by_default(workspace: &Workspace, package: &str) -> Vec<String> {
    let features: BTreeMap<&str, Vec<&str>> = workspace.manifests.of(package).features().collect();
    let mut on = BTreeSet::new();
    let mut waiting = vec!["default"];
    waiting.extend(asked_for(workspace, package));
    while let Some(feature) = waiting.pop() {
        if on.insert(feature) {
            waiting.extend(features.get(feature).into_iter().flatten().copied());
        }
    }
    features
        .into_keys()
        .filter(|feature| !on.contains(feature))
        .map(str::to_string)
        .collect()
}

/// The features of a package that a crate of the workspace asks for, for its code or for
/// its tests. Cargo builds a package once, with everything that is asked of it.
fn asked_for<'w>(workspace: &'w Workspace, package: &'w str) -> Vec<&'w str> {
    let manifests = &workspace.manifests;
    let Ok(Some(name)) = manifests.of(package).package_name() else {
        return Vec::new();
    };
    let listed = |detail: &'w Value| {
        let features = detail.get("features").and_then(Value::as_array);
        features.into_iter().flatten().filter_map(Value::as_str)
    };
    workspace
        .packages()
        .flat_map(|user| {
            let entries = manifests.of(user).every_dependency();
            entries.map(move |(_, alias, detail)| (user, alias, detail))
        })
        .filter(|(user, alias, detail)| manifests.dependency_name(user, alias, detail) == name)
        .flat_map(|(user, alias, detail)| {
            let shared = manifests.shared_dependency(user, alias);
            let shared = shared.filter(|_| detail.get("workspace").is_some());
            listed(detail).chain(shared.into_iter().flat_map(listed))
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{gated, gates, read};

    const PLAIN: &str = "[package]\nname = \"a\"";
    const TESTED: &str = "#[cfg(test)]\nmod tests { #[test] fn a() { assert!(true); } }";

    fn followed(manifest: &str, source: &str, commands: &[&str]) -> serde_json::Value {
        let files = [("Cargo.toml", manifest), ("src/lib.rs", source)];
        check(&read(&files).unwrap(), &gates(commands)).into_json()["followed"].clone()
    }

    #[test]
    fn warnings_are_denied_on_the_command_line_or_in_a_setting() {
        for command in [
            "cargo clippy -- -D warnings",
            "cargo clippy -- -Dwarnings",
            "cargo clippy -- --deny warnings",
            "RUSTFLAGS='-D warnings' cargo clippy",
            "CARGO_BUILD_WARNINGS=deny cargo clippy",
        ] {
            assert_eq!(followed(PLAIN, "", &[command]), json!(null), "{command}");
        }
        for command in ["cargo clippy", "cargo clippy -- -W warnings", "cargo check"] {
            assert_eq!(followed(PLAIN, "", &[command]), json!(false), "{command}");
        }
        let denied = "[package]\nname = \"a\"\n[lints.rust]\nwarnings = \"deny\"";
        assert_eq!(followed(denied, "", &["cargo clippy"]), json!(null));
        assert_eq!(
            followed(PLAIN, "#![deny(warnings)]", &["cargo clippy"]),
            json!(null)
        );
    }

    #[test]
    fn a_workflow_can_deny_warnings_for_every_job() {
        let on = "on: push\nenv:\n  RUSTFLAGS: -Dwarnings";
        let workspace = read(&[("Cargo.toml", PLAIN)]).unwrap();
        let verdict = check(&workspace, &gated(on, "- run: cargo clippy")).into_json();
        assert_eq!(verdict["followed"], json!(null));
    }

    #[test]
    fn a_complete_run_under_a_condition_is_for_a_person() {
        let workspace = read(&[("Cargo.toml", PLAIN)]).unwrap();
        let steps = "- run: cargo clippy\n- run: cargo clippy -- -D warnings\n  if: matrix.lint";
        let verdict = check(&workspace, &gated("on: push", steps)).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
    }

    #[test]
    fn tests_are_looked_at_too() {
        assert_eq!(
            followed(PLAIN, TESTED, &["cargo clippy -- -D warnings"]),
            json!(false)
        );
        for option in ["--all-targets", "--tests"] {
            let command = format!("cargo clippy {option} -- -D warnings");
            assert_eq!(
                followed(PLAIN, TESTED, &[&command]),
                json!(null),
                "{option}"
            );
        }
    }

    #[test]
    fn features_that_are_off_are_looked_at_too() {
        let on = "[package]\nname = \"a\"\n[features]\ndefault = [\"b\"]\nb = []";
        let off = "[package]\nname = \"a\"\n[features]\nb = []";
        let command = ["cargo clippy -- -D warnings"];
        assert_eq!(followed(on, "", &command), json!(null));
        assert_eq!(followed(off, "", &command), json!(false));
        assert_eq!(
            followed(off, "", &["cargo clippy --all-features -- -D warnings"]),
            json!(null)
        );
    }

    #[test]
    fn a_feature_that_another_crate_asks_for_is_on() {
        let files = |asks: &str| {
            let user = format!(
                "[package]\nname = \"b\"\n[dev-dependencies]\na = {{ path = \"../a\", features = [{asks}] }}"
            );
            let workspace = read(&[
                ("Cargo.toml", "[workspace]\nmembers = [\"a\", \"b\"]"),
                (
                    "a/Cargo.toml",
                    "[package]\nname = \"a\"\n[features]\nfakes = []",
                ),
                ("b/Cargo.toml", &user),
            ]);
            let gates = gates(&["cargo clippy --all-targets -- -D warnings"]);
            check(&workspace.unwrap(), &gates).into_json()["followed"].clone()
        };
        assert_eq!(files("\"fakes\""), json!(null));
        assert_eq!(files(""), json!(false));
    }

    #[test]
    fn one_complete_run_is_enough() {
        let whole = "cargo clippy --all-targets -- -D warnings";
        assert_eq!(
            followed(PLAIN, TESTED, &["cargo clippy", whole]),
            json!(null)
        );
        assert_eq!(
            followed(PLAIN, TESTED, &["cargo clippy", "./more.sh"]),
            json!(null)
        );
    }
}
