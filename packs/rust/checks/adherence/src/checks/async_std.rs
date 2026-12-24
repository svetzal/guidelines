//! Does the project depend on `async-std`, which is discontinued?

use std::collections::BTreeSet;

use serde_json::json;
use toml::Table;

use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

const NAME: &str = "async-std";

/// Packages that make code asynchronous. With one of them there is a runtime to choose.
const ASYNCHRONOUS: [&str; 11] = [
    "async-executor",
    "async-io",
    "async-trait",
    "embassy-executor",
    "futures",
    "futures-util",
    "futures-lite",
    "glommio",
    "monoio",
    "smol",
    "tokio",
];

/// Judge the project. `lock` is its `Cargo.lock`.
pub fn check(workspace: &Workspace, lock: Option<&Table>) -> Verdict {
    let manifests = &workspace.manifests;
    let needs = |package: &str, wanted: &[&str]| {
        manifests
            .packages_needed_by(package)
            .any(|name| wanted.contains(&name))
    };
    let direct: Vec<&str> = manifests.packages().filter(|p| needs(p, &[NAME])).collect();
    let is_asynchronous = manifests
        .packages()
        .any(|package| needs(package, &ASYNCHRONOUS));
    let through = lock.map(brought_by).unwrap_or_default();
    let signals = json!({
        "packages_that_depend_on_async_std": direct,
        "packages_from_elsewhere_that_depend_on_async_std": through,
        "has_a_lock_file": lock.is_some(),
    });
    if !direct.is_empty() {
        let evidence =
            vec![
            format!("{} package(s) here depend on async-std, which is discontinued", direct.len()),
            "A check cannot tell since when. Whoever finds it there decides whether and when to \
             move to another runtime."
                .to_string(),
        ];
        let places = direct.into_iter().map(Place::manifest_of).collect();
        return Verdict::refuted(signals, evidence, places);
    }
    if !through.is_empty() {
        let text = format!(
            "async-std comes in through {}: is there a feature or a version without it?",
            Vec::from_iter(through).join(", ")
        );
        let evidence = vec!["no package here depends on async-std itself".to_string()];
        return Verdict::unproven(signals, evidence)
            .with_question(text, vec![Place::file("Cargo.lock")]);
    }
    if !is_asynchronous {
        let reason = "nothing here is asynchronous, so there is no runtime to choose";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    if lock.is_none() {
        let evidence = vec![
            "no package here depends on async-std itself".to_string(),
            "Without a Cargo.lock, a check cannot tell whether another package brings it in."
                .to_string(),
        ];
        return Verdict::unproven(signals, evidence);
    }
    let evidence = vec!["async-std is not in the Cargo.lock, nor in any Cargo.toml".to_string()];
    Verdict::decided(true, signals, evidence, Vec::new())
}

/// The packages in a lock file that depend on it. Itself, when nothing says who does.
fn brought_by(lock: &Table) -> BTreeSet<&str> {
    let packages = lock.get("package").and_then(toml::Value::as_array);
    let packages = || {
        packages
            .into_iter()
            .flatten()
            .filter_map(toml::Value::as_table)
    };
    let name = |package: &'_ Table| package.get("name").and_then(toml::Value::as_str) == Some(NAME);
    if !packages().any(name) {
        return BTreeSet::new();
    }
    let depends = |package: &&Table| {
        let needs = package.get("dependencies").and_then(toml::Value::as_array);
        needs.into_iter().flatten().any(|need| {
            // `name`, or `name version` when there is more than one version.
            need.as_str().and_then(|need| need.split(' ').next()) == Some(NAME)
        })
    };
    let found: BTreeSet<&str> = packages()
        .filter(depends)
        .filter_map(|package| package.get("name")?.as_str())
        .collect();
    if found.is_empty() {
        return BTreeSet::from([NAME]);
    }
    found
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::workspace_of;

    fn judged(dependencies: &str, lock: Option<&str>) -> serde_json::Value {
        let workspace = workspace_of(&format!("[package]\nname = \"a\"\n{dependencies}"));
        let lock = lock.map(|text| text.parse().unwrap());
        check(&workspace, lock.as_ref()).into_json()
    }

    const TOKIO: &str = "[dependencies]\ntokio = \"1\"";
    const CLEAN: &str = "[[package]]\nname = \"tokio\"";

    #[test]
    fn a_package_that_depends_on_it_is_a_fault() {
        for dependencies in [
            "[dependencies]\nasync-std = \"1\"",
            "[dev-dependencies]\nrt = { package = \"async-std\", version = \"1\" }",
            "[target.'cfg(unix)'.dependencies]\nasync-std = \"1\"",
        ] {
            let verdict = judged(dependencies, Some(CLEAN));
            assert_eq!(verdict["followed"], json!(false), "{dependencies}");
        }
    }

    #[test]
    fn a_lock_file_without_it_settles_it() {
        assert_eq!(judged(TOKIO, Some(CLEAN))["followed"], json!(true));
        assert_eq!(judged(TOKIO, None)["followed"], json!(null));
        assert_eq!(judged("", None)["applicable"], json!(false));
    }

    #[test]
    fn a_dependency_that_brings_it_in_is_named() {
        let lock = "[[package]]\nname = \"async-std\"\n[[package]]\nname = \"old\"\ndependencies = [\"async-std 1.13.0\"]";
        let verdict = judged(TOKIO, Some(lock));
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(
            verdict["signals"]["packages_from_elsewhere_that_depend_on_async_std"],
            json!(["old"])
        );
    }
}
