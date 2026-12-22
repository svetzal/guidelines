//! Is there one lint policy in the `Cargo.toml` files, that each crate has?

use std::collections::{BTreeMap, BTreeSet};

use serde_json::json;

use crate::folder::HERE;
use crate::refusal::Refusal;
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Judge the workspace.
pub fn check(workspace: &Workspace) -> Result<Verdict, Refusal> {
    let manifests = &workspace.manifests;
    let shared = manifests.of(HERE).workspace_lints()?;
    let lints = if shared.is_empty() {
        manifests.of(HERE).lints()?
    } else {
        shared
    };

    let mut not_inheriting = Vec::new();
    if !shared.is_empty() {
        for member in &workspace.members {
            if !manifests.of(member).inherits_lints()? {
                not_inheriting.push(member.as_str());
            }
        }
    }
    let unlisted: BTreeSet<&str> = workspace
        .production()
        .map(|module| module.package.as_str())
        .filter(|package| *package != HERE && !workspace.members.iter().any(|m| m == package))
        .collect();
    let mut without_policy = Vec::new();
    for package in &unlisted {
        if !manifests.has_own_lint_policy(package)? {
            without_policy.push(*package);
        }
    }
    let crate_level: Vec<&String> = workspace
        .modules
        .iter()
        .flat_map(|module| &module.facts.crate_attrs)
        .filter(|attribute| sets_a_lint_level(attribute))
        .collect();

    let mut evidence = Vec::new();
    if lints.is_empty() {
        evidence.push("Cargo.toml declares no [lints] or [workspace.lints] policy".to_string());
        if !crate_level.is_empty() {
            evidence.push(format!(
                "{} crate-level lint attribute(s) instead of a central policy",
                crate_level.len()
            ));
        }
    }
    if !not_inheriting.is_empty() {
        evidence.push(format!(
            "{} workspace member(s) do not inherit the lint policy",
            not_inheriting.len()
        ));
    }
    if !without_policy.is_empty() {
        evidence.push(format!(
            "{} crate(s) that the workspace does not list declare no lints of their own",
            without_policy.len()
        ));
    }

    let tables: BTreeSet<&String> = lints.keys().collect();
    let rules: BTreeMap<&String, BTreeSet<&String>> = lints
        .iter()
        .filter_map(|(tool, rules)| Some((tool, rules.as_table()?.keys().collect())))
        .collect();
    Ok(Verdict::decided(
        !lints.is_empty() && not_inheriting.is_empty() && without_policy.is_empty(),
        json!({
            "cargo_lint_tables": tables,
            "cargo_lints": rules,
            "crate_level_lint_attributes": crate_level,
            "members_without_lint_inheritance": not_inheriting,
            "unlisted_crates": unlisted,
            "unlisted_crates_without_lints": without_policy,
        }),
        evidence,
        without_policy
            .iter()
            .map(|package| Place::file(&format!("{package}/Cargo.toml")))
            .collect(),
    ))
}

fn sets_a_lint_level(attribute: &str) -> bool {
    ["deny", "warn", "allow", "forbid"]
        .iter()
        .any(|level| attribute.starts_with(level))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::read;

    const SHARED: &str = "[workspace]\nmembers = [\"a\"]\n[workspace.lints.clippy]\nall = \"deny\"";

    fn judged(member: &str, other: &str) -> serde_json::Value {
        let workspace = read(&[
            ("Cargo.toml", SHARED),
            ("a/Cargo.toml", member),
            ("a/src/lib.rs", ""),
            ("b/Cargo.toml", other),
            ("b/src/lib.rs", ""),
        ])
        .unwrap();
        check(&workspace).unwrap().into_json()
    }

    #[test]
    fn a_policy_that_every_crate_has_holds_the_intent() {
        let verdict = judged(
            "[package]\n[lints]\nworkspace = true",
            "[package]\n[lints.rust]\nunused = \"deny\"",
        );
        assert_eq!(verdict["followed"], json!(true));
        assert_eq!(
            verdict["signals"]["cargo_lints"],
            json!({"clippy": ["all"]})
        );
    }

    #[test]
    fn a_crate_without_the_policy_is_named() {
        let verdict = judged("[package]", "[package]");
        assert_eq!(verdict["followed"], json!(false));
        assert_eq!(
            verdict["signals"]["members_without_lint_inheritance"],
            json!(["a"])
        );
        assert_eq!(verdict["locations"], json!([{"path": "b/Cargo.toml"}]));
    }
}
