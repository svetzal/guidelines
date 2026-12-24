//! Is the version of a dependency that several members need written once, in the
//! workspace?

use std::collections::{BTreeMap, BTreeSet};

use serde_json::json;
use toml::Value;

use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Where a package needs a dependency.
struct Use<'w> {
    package: &'w str,
    /// The version it states itself, or `None` when it takes the shared one.
    version: Option<String>,
}

/// Judge the workspace.
pub fn check(workspace: &Workspace) -> Verdict {
    let manifests = &workspace.manifests;
    let packages: Vec<&str> = workspace.packages().collect();
    if packages.len() < 2 {
        let reason = "this is not a workspace of several crates";
        return Verdict::not_applicable(json!({"packages": packages}), reason, Vec::new());
    }
    // By the name in the manifest: two names for one package are two decisions.
    let mut uses: BTreeMap<&str, Vec<Use>> = BTreeMap::new();
    for package in &packages {
        for (_, name, detail) in manifests.of(package).every_dependency() {
            let version = stated(detail);
            if version.is_some() || detail.get("workspace").is_some() {
                let found = Use { package, version };
                uses.entry(name).or_default().push(found);
            }
        }
    }
    uses.retain(|_, uses| {
        let users: BTreeSet<&str> = uses.iter().map(|found| found.package).collect();
        users.len() > 1
    });
    let shared = uses.len();

    let mut repeated = Vec::new();
    let mut names = Vec::new();
    let mut places = BTreeSet::new();
    for (name, uses) in &uses {
        let stating: Vec<&Use> = uses
            .iter()
            .filter(|found| found.version.is_some())
            .collect();
        if stating.is_empty() {
            continue;
        }
        let stated: BTreeMap<&str, &String> = stating
            .iter()
            .filter_map(|found| Some((found.package, found.version.as_ref()?)))
            .collect();
        places.extend(stated.keys().copied());
        repeated.push(json!({"name": name, "stated_by": stated}));
        names.push(*name);
    }
    let signals = json!({"shared_dependencies": shared, "stated_by_members": repeated});
    if shared == 0 {
        let reason = "no dependency is shared by two crates of the workspace";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    if names.is_empty() {
        let evidence = vec![format!(
            "each of the {shared} dependencies that crates share has its version in \
             [workspace.dependencies]"
        )];
        return Verdict::decided(true, signals, evidence, Vec::new());
    }
    let evidence = vec![format!(
        "{} of the {shared} dependencies that crates share have a version in the crates and not \
         only in [workspace.dependencies]: {}",
        names.len(),
        names.join(", ")
    )];
    let places = places.into_iter().map(Place::manifest_of).collect();
    Verdict::refuted(signals, evidence, places)
}

/// The version, or the place in git, that an entry states itself.
fn stated(detail: &Value) -> Option<String> {
    if let Some(version) = detail.as_str() {
        return Some(version.to_string());
    }
    let version = detail.get("version").or_else(|| detail.get("git"))?;
    version.as_str().map(str::to_string)
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::read;

    fn judged(shared: &str, one: &str, other: &str) -> serde_json::Value {
        let root =
            format!("[workspace]\nmembers = [\"a\", \"b\"]\n[workspace.dependencies]\n{shared}");
        let one = format!("[package]\nname = \"a\"\n{one}");
        let other = format!("[package]\nname = \"b\"\n{other}");
        let files = [
            ("Cargo.toml", &*root),
            ("a/Cargo.toml", &one),
            ("b/Cargo.toml", &other),
        ];
        check(&read(&files).unwrap()).into_json()
    }

    const INHERITS: &str = "[dependencies]\nserde.workspace = true";
    const STATES: &str = "[dependencies]\nserde = { version = \"1\", features = [\"derive\"] }";

    #[test]
    fn a_shared_version_is_written_once() {
        let verdict = judged("serde = \"1\"", INHERITS, INHERITS);
        assert_eq!(verdict["followed"], json!(true));
        for (one, other) in [(STATES, STATES), (INHERITS, STATES)] {
            assert_eq!(
                judged("serde = \"1\"", one, other)["followed"],
                json!(false)
            );
        }
        let verdict = judged("serde = \"1\"", INHERITS, STATES);
        assert_eq!(verdict["locations"], json!([{"path": "b/Cargo.toml"}]));
    }

    #[test]
    fn what_one_crate_needs_or_a_path_leads_to_is_no_shared_version() {
        let verdict = judged("", STATES, "[dependencies]\ntoml = \"1\"");
        assert_eq!(verdict["applicable"], json!(false));
        let path = "[dependencies]\nc = { path = \"../c\" }";
        assert_eq!(judged("", path, path)["applicable"], json!(false));
        let old = "[dependencies]\nserde_old = { package = \"serde\", version = \"0.9\" }";
        assert_eq!(judged("", STATES, old)["applicable"], json!(false));
    }

    #[test]
    fn tests_and_platforms_share_versions_too() {
        let tests = "[dev-dependencies]\nserde = \"1\"";
        let platform = "[target.'cfg(unix)'.dependencies]\nserde = \"1\"";
        assert_eq!(judged("", tests, platform)["followed"], json!(false));
    }

    #[test]
    fn a_crate_that_only_a_path_leads_to_is_a_member() {
        let verdict = read(&[
            ("Cargo.toml", "[workspace]\n[package]\nname = \"a\"\n[dependencies]\nserde = \"1\"\nb = { path = \"b\" }"),
            ("b/Cargo.toml", "[package]\nname = \"b\"\n[dependencies]\nserde = \"1\""),
            ("c/Cargo.toml", "[package]\nname = \"c\"\n[dependencies]\nserde = \"1\""),
        ])
        .map(|workspace| check(&workspace).into_json())
        .unwrap();
        let places = json!([{"path": "Cargo.toml"}, {"path": "b/Cargo.toml"}]);
        assert_eq!(verdict["locations"], places);
    }

    #[test]
    fn one_crate_has_nobody_to_share_with() {
        let workspace = read(&[("Cargo.toml", "[package]\nname = \"a\"")]).unwrap();
        assert_eq!(check(&workspace).into_json()["applicable"], json!(false));
    }
}
