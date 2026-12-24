//! Is there a `Cargo.lock` for a program, and does a published library leave its users a
//! range of versions?

use std::collections::BTreeSet;

use serde_json::json;
use toml::Value;

use super::answer::Answer;
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Judge the project. `ignored` is its `.gitignore`.
pub fn check(workspace: &Workspace, has_lock: bool, ignored: Option<&str>) -> Verdict {
    let manifests = &workspace.manifests;
    let packages: BTreeSet<&str> = workspace.packages().collect();
    let has = |package: &str, fits: &dyn Fn(&str) -> bool| {
        workspace
            .production()
            .any(|module| module.package == package && fits(&module.path_in_package))
    };
    // A crate that only runs tasks of the repository is not an application.
    let programs: Vec<&str> = packages
        .iter()
        .copied()
        .filter(|package| manifests.of(package).package_name().ok().flatten() != Some("xtask"))
        .filter(|package| {
            manifests.of(package).declares_a_program()
                || has(package, &|path| {
                    path == "src/main.rs" || path.starts_with("src/bin/")
                })
        })
        .collect();
    let libraries: Vec<&str> = packages
        .iter()
        .copied()
        .filter(|package| is_published(workspace, package))
        .filter(|package| {
            let start = manifests.of(package).library_path().unwrap_or("src/lib.rs");
            has(package, &|path| path == start)
        })
        .collect();
    let signals = json!({
        "programs": programs,
        "published_libraries": libraries,
        "has_a_lock_file": has_lock,
        "ignores_the_lock_file": ignored.is_some_and(ignores_lock),
    });
    if programs.is_empty() && libraries.is_empty() {
        let reason = "there is no program here, and no library that others can depend on";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let mut answer = Answer::default();
    let missing = if ignored.is_some_and(ignores_lock) {
        let place = Place::file(".gitignore");
        Some((".gitignore leaves the Cargo.lock out", vec![place]))
    } else if has_lock {
        None
    } else {
        let places = programs.iter().map(|package| Place::manifest_of(package));
        Some(("there is no Cargo.lock", places.collect()))
    };
    match missing {
        _ if programs.is_empty() => {}
        None => answer.found("there is a Cargo.lock for the program(s)"),
        // A library with a program beside it in one crate can be either to its users.
        Some((what, places)) if programs.iter().all(|package| libraries.contains(package)) => {
            answer.question(
                format!("a crate here is a published library and a program, and {what}"),
                places,
            );
        }
        Some((what, places)) => {
            answer.fault(format!("a program is built here, and {what}"), places);
        }
    }
    for library in &libraries {
        let pinned = pinned(workspace, library);
        if pinned.is_empty() {
            continue;
        }
        let text = format!(
            "the library of {} asks for one exact version of {}, which its users cannot combine \
             with another",
            Place::manifest_of(library).label(),
            pinned.join(", ")
        );
        let places = vec![Place::manifest_of(library)];
        if programs.contains(library) {
            answer.question(text, places);
        } else {
            answer.fault(text, places);
        }
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether the Cargo.lock is committed and up to date, or whether \
         the ranges are the right ones.",
    )
}

/// A `publish` of `false`, or of an empty list, keeps a package at home.
pub(super) fn is_published(workspace: &Workspace, package: &str) -> bool {
    match workspace.manifests.package_key(package, "publish") {
        Some(Value::Boolean(publish)) => *publish,
        Some(Value::Array(registries)) => !registries.is_empty(),
        _ => true,
    }
}

/// The dependencies that its users get with it, with a version such as `=1.2.3`. A crate
/// beside it can be tied to it on purpose, and so can one that has its name in front, such
/// as the macros that belong to it.
fn pinned(workspace: &Workspace, package: &str) -> Vec<String> {
    let manifests = &workspace.manifests;
    let own = manifests.of(package).package_name().ok().flatten();
    let belongs = |name: &str| {
        let rest = own.and_then(|own| name.strip_prefix(own));
        rest.is_some_and(|rest| rest.starts_with(['-', '_']))
    };
    let is_exact = |detail: &Value| {
        let version = detail.as_str().or_else(|| detail.get("version")?.as_str());
        detail.get("path").is_none()
            && version.is_some_and(|version| version.trim_start().starts_with('='))
    };
    let found: BTreeSet<String> = manifests
        .of(package)
        .every_dependency()
        .filter(|(table, name, _)| *table != "dev-dependencies" && !belongs(name))
        .filter(|(_, name, detail)| {
            let shared = detail
                .get("workspace")
                .and_then(|_| manifests.shared_dependency(package, name));
            is_exact(shared.unwrap_or(detail))
        })
        .map(|(_, name, _)| name.to_string())
        .collect();
    found.into_iter().collect()
}

/// The last line that is about it decides, as in git.
fn ignores_lock(text: &str) -> bool {
    let about = text.lines().map(str::trim).filter_map(|line| {
        let (pattern, ignores) = match line.strip_prefix('!') {
            Some(pattern) => (pattern, false),
            None => (line, true),
        };
        let pattern = pattern.trim_start_matches("**/").trim_start_matches('/');
        matches!(pattern, "Cargo.lock" | "*.lock").then_some(ignores)
    });
    about.fold(false, |_, ignores| ignores)
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::{check, ignores_lock};
    use crate::testing::read;

    fn judged(manifest: &str, file: &str, has_lock: bool) -> serde_json::Value {
        let files = [("Cargo.toml", manifest), (file, "")];
        check(&read(&files).unwrap(), has_lock, None).into_json()
    }

    const PLAIN: &str = "[package]\nname = \"a\"\n[dependencies]\nserde = \"1\"";
    const EXACT: &str = "[package]\nname = \"a\"\n[dependencies]\nserde = \"=1.0.1\"";

    #[test]
    fn a_program_has_a_lock_file() {
        assert_eq!(judged(PLAIN, "src/main.rs", true)["followed"], json!(null));
        assert_eq!(
            judged(PLAIN, "src/main.rs", false)["followed"],
            json!(false)
        );
        assert_eq!(judged(PLAIN, "src/lib.rs", false)["followed"], json!(null));
    }

    #[test]
    fn a_lock_file_that_git_ignores_is_not_committed() {
        assert!(ignores_lock("target\n/Cargo.lock\n"));
        assert!(!ignores_lock("# Cargo.lock\ntarget"));
        assert!(!ignores_lock("Cargo.lock\n!Cargo.lock"));
        let files = [("Cargo.toml", PLAIN), ("src/main.rs", "")];
        let verdict = check(&read(&files).unwrap(), true, Some("Cargo.lock")).into_json();
        assert_eq!(verdict["locations"], json!([{"path": ".gitignore"}]));
    }

    #[test]
    fn a_library_can_be_tied_to_a_crate_of_its_own() {
        for (name, followed) in [("a-macros", json!(null)), ("abacus", json!(false))] {
            let manifest = PLAIN.replace("serde = \"1\"", &format!("{name} = \"=1.0.1\""));
            let verdict = judged(&manifest, "src/lib.rs", false);
            assert_eq!(verdict["followed"], followed, "{name}");
        }
    }

    #[test]
    fn a_library_with_a_program_of_its_own_is_for_a_person() {
        let files = [
            ("Cargo.toml", PLAIN),
            ("src/lib.rs", ""),
            ("src/main.rs", ""),
        ];
        let verdict = check(&read(&files).unwrap(), false, None).into_json();
        assert_eq!(verdict["followed"], json!(null));
    }

    #[test]
    fn a_published_library_leaves_a_range() {
        assert_eq!(judged(EXACT, "src/lib.rs", false)["followed"], json!(false));
        assert_eq!(judged(EXACT, "src/main.rs", true)["followed"], json!(null));
        let kept = EXACT.replace("[dep", "publish = false\n[dep");
        assert_eq!(
            judged(&kept, "src/lib.rs", false)["applicable"],
            json!(false)
        );
        let tests = EXACT.replace("[dep", "[dev-dep");
        assert_eq!(judged(&tests, "src/lib.rs", false)["followed"], json!(null));
    }
}
