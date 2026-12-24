//! Does a workspace of edition 2024 resolve its dependencies with resolver 3?

use std::collections::BTreeSet;

use serde_json::json;

use super::answer::Answer;
use crate::folder::HERE;
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Judge the project.
pub fn check(workspace: &Workspace) -> Verdict {
    let manifests = &workspace.manifests;
    let root = manifests.of(HERE);
    let mut editions: BTreeSet<&str> = BTreeSet::new();
    let mut silent = Vec::new();
    for package in workspace.packages() {
        editions.insert(workspace.edition(package));
        if manifests.package_key(package, "edition").is_none() {
            silent.push(package);
        }
    }
    let declared = root.resolver();
    // Without a key, Cargo takes the resolver from the edition of the root package. A
    // workspace without a root package gets the oldest one.
    let used = declared.unwrap_or(match (root.has_package(), workspace.edition(HERE)) {
        (true, "2024") => "3",
        (true, "2021") => "2",
        _ => "1",
    });
    let signals = json!({
        "editions": editions,
        "packages_without_an_edition": silent,
        "declared_resolver": declared,
        "resolver": used,
    });
    let mut answer = Answer::default();
    let place = || vec![Place::file("Cargo.toml")];
    if editions.contains("2024") && used != "3" {
        let text = match declared {
            Some(declared) => format!("the workspace names resolver {declared}"),
            None => format!(
                "the workspace names no resolver and has no root package of edition 2024, so \
                 Cargo uses resolver {used}"
            ),
        };
        if editions.len() == 1 {
            answer.fault(
                format!("every package has edition 2024, and {text}"),
                place(),
            );
        } else {
            answer.question(
                format!("some packages have edition 2024, and {text}"),
                place(),
            );
        }
    } else {
        answer.found(format!("dependencies are resolved with resolver {used}"));
    }
    if !silent.is_empty() {
        let places = silent
            .iter()
            .map(|package| Place::manifest_of(package))
            .collect();
        let text = format!(
            "{} package(s) name no edition, and Cargo then takes 2015: is that meant?",
            silent.len()
        );
        answer.question(text, places);
    }
    answer.into_verdict(
        signals,
        "A check sees only the code as it is now. It cannot tell whether a change moved the \
         edition or the resolver, or who agreed to that.",
    )
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::read;

    fn followed(root: &str, member: &str) -> serde_json::Value {
        let files = [("Cargo.toml", root), ("a/Cargo.toml", member)];
        check(&read(&files).unwrap()).into_json()["followed"].clone()
    }

    const NEW: &str = "[package]\nname = \"a\"\nedition = \"2024\"";
    const OLD: &str = "[package]\nname = \"a\"\nedition = \"2021\"";

    #[test]
    fn a_workspace_of_edition_2024_needs_resolver_3() {
        let workspace = |rest: &str| format!("[workspace]\nmembers = [\"a\"]\n{rest}");
        assert_eq!(followed(&workspace("resolver = \"3\""), NEW), json!(null));
        assert_eq!(followed(&workspace(""), NEW), json!(false));
        assert_eq!(followed(&workspace("resolver = \"2\""), NEW), json!(false));
        assert_eq!(followed(&workspace(""), OLD), json!(null));
    }

    #[test]
    fn a_root_package_gives_the_resolver_of_its_edition() {
        let root = "[package]\nname = \"r\"\nedition = \"2024\"\n[workspace]\nmembers = [\"a\"]";
        assert_eq!(followed(root, NEW), json!(null));
    }

    #[test]
    fn an_edition_can_come_from_the_workspace() {
        let root = "[workspace]\nmembers = [\"a\"]\n[workspace.package]\nedition = \"2024\"";
        let member = "[package]\nname = \"a\"\nedition.workspace = true";
        assert_eq!(followed(root, member), json!(false));
    }
}
