//! Does one package run on two async runtimes?

use std::collections::BTreeMap;

use serde_json::json;
use toml::Value;

use super::answer::Answer;
use super::prose::{reasons, Prose};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Packages that run async code, by the runtime that each belongs to.
const RUNTIMES: [(&str, &str); 11] = [
    ("actix-rt", "tokio"),
    ("async-executor", "smol"),
    ("async-global-executor", "smol"),
    ("async-std", "async-std"),
    ("compio", "compio"),
    ("embassy-executor", "embassy"),
    ("glommio", "glommio"),
    ("monoio", "monoio"),
    ("smol", "smol"),
    ("tokio", "tokio"),
    ("tokio-uring", "tokio"),
];

/// Judge the project. `manifest` gives the text of the `Cargo.toml` of a package.
pub fn check(
    workspace: &Workspace,
    prose: &[Prose],
    manifest: impl Fn(&str) -> Option<String>,
) -> Verdict {
    let used: BTreeMap<&str, BTreeMap<&str, &str>> = workspace
        .packages()
        .map(|package| (package, runtimes(workspace, package)))
        .filter(|(_, runtimes)| !runtimes.is_empty())
        .collect();
    let signals = json!({"runtimes": used});
    let mut names: Vec<&str> = used.values().flat_map(BTreeMap::keys).copied().collect();
    names.sort_unstable();
    names.dedup();
    if names.is_empty() {
        let mut needed = workspace.packages().flat_map(|package| {
            let needed = workspace.manifests.of(package).every_dependency();
            needed
                .filter(|(table, _, _)| *table != "dev-dependencies")
                .map(move |(_, alias, detail)| {
                    workspace.manifests.dependency_name(package, alias, detail)
                })
        });
        if needed.any(|name| RUNTIMES.iter().any(|(known, _)| *known == name)) {
            let evidence =
                "an async runtime comes in with a feature, for one platform, or without \
                            the part that runs tasks. A check cannot tell which code runs on it.";
            return Verdict::unproven(signals, vec![evidence.to_string()]);
        }
        let reason = "no package here depends on an async runtime";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let mut answer = Answer::default();
    let is_mixed = |runtimes: &BTreeMap<&str, &str>| runtimes.len() > 1;
    for (package, runtimes) in used.iter().filter(|(_, runtimes)| is_mixed(runtimes)) {
        let place = Place::manifest_of(package);
        let text = format!(
            "{} depends on {} async runtimes: {}",
            place.label(),
            runtimes.len(),
            Vec::from_iter(runtimes.keys().copied()).join(" and ")
        );
        let source = manifest(package).unwrap_or_default();
        let crates = runtimes.values();
        // The prose can give the reason for one of them only when it writes about each.
        let is_explained = crates.clone().any(|name| has_comment(&source, name))
            || crates
                .clone()
                .all(|name| !reasons(prose, &[name]).is_empty());
        if is_explained {
            let text = format!("{text}. The project writes about it: was that decided?");
            answer.question(text, vec![place]);
        } else {
            answer.fault(text, vec![place]);
        }
    }
    if names.len() == 1 {
        answer.found(format!("the async runtime here is {}", names[0]));
    } else if !used.values().any(is_mixed) {
        let text = format!(
            "packages here use different async runtimes ({}): was that decided?",
            names.join(" and ")
        );
        let places = used.keys().copied().map(Place::manifest_of).collect();
        answer.question(text, places);
    }
    answer.into_verdict(
        signals,
        "A check of one state of the code cannot tell whether a change brought in this runtime.",
    )
}

/// The runtimes that the code of a package always has, each with the package behind it. One
/// that a feature switches on is a choice of whoever uses it, and one for the tests or for one
/// platform runs beside no other.
fn runtimes<'w>(
    workspace: &'w Workspace,
    package: &'w str,
) -> BTreeMap<&'static str, &'static str> {
    let manifests = &workspace.manifests;
    let mut found = BTreeMap::new();
    let everywhere = manifests.of(package).dependencies_on_every_platform();
    for (alias, detail) in everywhere {
        let name = manifests.dependency_name(package, alias, detail);
        let is_optional = detail.get("optional").and_then(Value::as_bool) == Some(true);
        let known = RUNTIMES.iter().find(|(known, _)| *known == name);
        if let Some((name, runtime)) = known.filter(|_| !is_optional) {
            // Without its runtime, tokio is a set of channels and traits.
            let is_library = *name == "tokio" && !runs(manifests, package, alias, detail);
            if !is_library {
                found.insert(*runtime, *name);
            }
        }
    }
    found
}

/// Does this dependency on tokio ask for its runtime?
fn runs(
    manifests: &crate::manifest::Manifests,
    package: &str,
    alias: &str,
    detail: &Value,
) -> bool {
    let shared = detail
        .get("workspace")
        .and_then(|_| manifests.shared_dependency(package, alias));
    let lists = [Some(detail), shared].into_iter().flatten();
    lists
        .filter_map(|detail| detail.get("features")?.as_array())
        .flatten()
        .filter_map(Value::as_str)
        .any(|feature| matches!(feature, "full" | "rt" | "rt-multi-thread" | "macros"))
}

/// Is there a comment on the line of a dependency, or on the line above it?
fn has_comment(manifest: &str, name: &str) -> bool {
    let lines: Vec<&str> = manifest.lines().map(str::trim).collect();
    lines.iter().enumerate().any(|(at, line)| {
        let rest = line.strip_prefix(name).unwrap_or_default();
        rest.starts_with([' ', '=', '.'])
            && (rest.contains('#') || at > 0 && lines[at - 1].starts_with('#'))
    })
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{read, workspace_of, written_about};

    fn answer(dependencies: &str, prose: &str) -> serde_json::Value {
        let manifest = format!("[package]\nname = \"a\"\n[dependencies]\n{dependencies}");
        let prose = written_about(prose);
        let text = |_: &str| Some(manifest.clone());
        check(&workspace_of(&manifest), &prose, text).into_json()
    }

    const TOKIO: &str = "tokio = { version = \"1\", features = [\"full\"] }";

    #[test]
    fn a_package_has_one_runtime() {
        let followed = |more: &str| answer(&format!("{TOKIO}\n{more}"), "")["followed"].clone();
        assert_eq!(followed("smol = \"2\""), json!(false));
        assert_eq!(
            followed("run = { package = \"smol\", version = \"2\" }"),
            json!(false)
        );
        assert_eq!(followed(""), json!(null));
        assert_eq!(followed("actix-rt = \"2\""), json!(null));
        assert_eq!(
            followed("smol = { version = \"2\", optional = true }"),
            json!(null)
        );
        assert_eq!(followed("[dev-dependencies]\nsmol = \"2\""), json!(null));
        assert_eq!(
            followed("[target.'cfg(unix)'.dependencies]\nsmol = \"2\""),
            json!(null)
        );
    }

    #[test]
    fn the_channels_of_tokio_are_no_runtime() {
        let both = "tokio = { version = \"1\", features = [\"sync\"] }\nsmol = \"2\"";
        assert_eq!(answer(both, "")["followed"], json!(null));
        assert_eq!(answer("tokio = \"1\"", "")["followed"], json!(null));
        assert_eq!(answer("serde = \"1\"", "")["applicable"], json!(false));
    }

    #[test]
    fn a_person_reads_the_reason_for_two() {
        let both = format!("{TOKIO}\nsmol = \"2\"");
        let commented = format!("{TOKIO}\n# The window system runs on it.\nsmol = \"2\"");
        for verdict in [
            answer(&both, "The server is on tokio, and the window is on smol."),
            answer(&commented, ""),
        ] {
            assert_eq!(verdict["followed"], json!(null));
            assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
        }
        assert_eq!(answer(&both, "It is on tokio.")["followed"], json!(false));
    }

    #[test]
    fn a_person_judges_packages_that_differ() {
        let package = |name: &str, needs: &str| {
            format!("[package]\nname = \"{name}\"\n[dependencies]\n{needs}")
        };
        let workspace = read(&[
            ("Cargo.toml", "[workspace]\nmembers = [\"a\", \"b\"]"),
            ("a/Cargo.toml", &package("a", TOKIO)),
            ("b/Cargo.toml", &package("b", "embassy-executor = \"0.6\"")),
        ]);
        let verdict = check(&workspace.unwrap(), &[], |_| None).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
    }
}
