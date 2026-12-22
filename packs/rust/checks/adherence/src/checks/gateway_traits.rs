//! Is there a gateway trait of the project's own, with something that implements it and
//! something without effects that depends on it?

use std::collections::{BTreeMap, BTreeSet};

use serde_json::json;

use crate::facts::Kind;
use crate::verdict::Verdict;
use crate::workspace::Workspace;

/// Judge the workspace.
pub fn check(workspace: &Workspace) -> Verdict {
    let effectful: BTreeSet<&str> = workspace
        .production()
        .filter(|module| module.performs_io())
        .map(|module| module.path.as_str())
        .collect();

    let mut declared = BTreeMap::new();
    let mut locations = Vec::new();
    for module in workspace.production() {
        for item in module.production_items() {
            if matches!(item.kind, Kind::Trait) {
                declared.insert(item.name.as_str(), module.path.as_str());
                locations.push(module.at(item.line));
            }
        }
    }

    let mut implementations = Vec::new();
    for module in workspace.production() {
        for item in module.production_items() {
            let Kind::Impl {
                of: Some(implemented),
                target,
            } = &item.kind
            else {
                continue;
            };
            if !declared.contains_key(implemented.as_str()) {
                continue;
            }
            let place = module.at(item.line);
            implementations.push(json!({
                "where": place.label(),
                "trait": implemented,
                "type": target,
                "at_effect_boundary": effectful.contains(module.path.as_str()),
            }));
            locations.push(place);
        }
    }

    let consumers = effect_free_consumers(workspace, &effectful, &declared);
    let is_depended_upon = consumers.values().any(|paths| !paths.is_empty());

    let mut evidence = Vec::new();
    if declared.is_empty() {
        evidence.push("no gateway trait is declared".to_string());
    }
    if implementations.is_empty() {
        evidence.push("no concrete type implements a declared gateway trait".to_string());
    } else if !is_depended_upon {
        evidence.push("no effect-free module depends on a gateway trait".to_string());
    }
    Verdict::decided(
        !implementations.is_empty() && is_depended_upon,
        json!({
            "declared_traits": declared,
            "effect_free_consumers": consumers,
            "effectful_modules": effectful,
            "trait_implementations": implementations,
        }),
        evidence,
        locations,
    )
}

/// For each trait, the other files without effects that name it.
///
/// What the intent asks is that the core depend on the contract and not on a concrete
/// client. Which file the trait is declared in is not that question: a trait and its
/// implementation living together is ordinary Rust.
fn effect_free_consumers<'w>(
    workspace: &'w Workspace,
    effectful: &BTreeSet<&str>,
    declared: &BTreeMap<&'w str, &'w str>,
) -> BTreeMap<&'w str, Vec<&'w str>> {
    let effect_free: Vec<(&str, String)> = workspace
        .production()
        .filter(|module| !effectful.contains(module.path.as_str()))
        .map(|module| (module.path.as_str(), module.production_source()))
        .collect();
    declared
        .iter()
        .map(|(name, home)| {
            let consumers = effect_free
                .iter()
                .filter(|(path, source)| path != home && source.contains(name))
                .map(|(path, _)| *path)
                .collect();
            (*name, consumers)
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::krate;

    const GATEWAY: &str = "use std::fs; pub trait Store {} impl Store for Disk {}";

    fn judged(core: &str) -> serde_json::Value {
        check(&krate(&[("src/lib.rs", core), ("src/disk.rs", GATEWAY)])).into_json()
    }

    #[test]
    fn a_core_that_names_the_trait_holds_the_intent() {
        let verdict = judged("fn run(store: &dyn Store) {}");
        assert_eq!(verdict["followed"], json!(true));
        assert_eq!(
            verdict["signals"]["effect_free_consumers"],
            json!({"Store": ["src/lib.rs"]})
        );
    }

    #[test]
    fn a_trait_that_only_tests_or_effectful_code_name_is_not_depended_upon() {
        for core in [
            "",
            "#[cfg(test)] mod tests { use crate::Store; }",
            "use std::net; fn run(store: &dyn Store) {}",
        ] {
            let verdict = judged(core);
            assert_eq!(verdict["followed"], json!(false), "{core}");
            assert_eq!(
                verdict["evidence"],
                json!(["no effect-free module depends on a gateway trait"]),
                "{core}"
            );
        }
    }
}
