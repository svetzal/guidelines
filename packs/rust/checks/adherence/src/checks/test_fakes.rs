//! Do the tests put a fake in the place of a trait that the project owns?

use std::collections::BTreeSet;
use std::sync::LazyLock;

use regex::Regex;
use serde_json::json;

use super::{places, signals, Finding};
use crate::facts::Kind;
use crate::module::Module;
use crate::verdict::Verdict;
use crate::words::fixed;
use crate::workspace::Workspace;

static FAKE_NAME: LazyLock<Regex> =
    LazyLock::new(|| fixed(r"^(Fake|Stub|Dummy|InMemory|Static|Recording|Canned)"));

/// Judge the workspace.
pub fn check(workspace: &Workspace) -> Verdict {
    let owned: BTreeSet<&str> = workspace
        .production()
        .flat_map(Module::production_items)
        .filter(|item| matches!(item.kind, Kind::Trait))
        .map(|item| item.name.as_str())
        .collect();
    let (fakes, faked) = fakes(workspace, &owned);
    let has_tests = workspace.modules.iter().any(Module::is_test)
        || workspace.production().any(Module::has_inline_test_module);

    let shown = json!({"owned_traits": owned, "test_fakes": signals(&fakes)});
    if !has_tests {
        let reason = "no tests, so nothing was substituted either way";
        return Verdict::not_applicable(shown, reason, places(&fakes));
    }
    if owned.is_empty() {
        let reason = "no owned trait to substitute; the gateway intent covers that";
        return Verdict::not_applicable(shown, reason, places(&fakes));
    }
    if fakes.is_empty() {
        let fault = "tests substitute nothing that implements an owned trait".to_string();
        return Verdict::refuted(shown, vec![fault], Vec::new());
    }
    Verdict::unproven(
        shown,
        vec![
            format!(
                "{} of {} owned trait(s) have a fake",
                faked.len(),
                owned.len()
            ),
            "A check cannot tell whether the tests use the fakes well, or whether a trait \
             without one needs it."
                .to_string(),
        ],
    )
}

/// The fakes, and the traits that have one.
///
/// An in-memory implementation of an owned contract is a fake wherever it lives.
/// Requiring it to sit in test scope would fail a crate that ships one as a testing
/// affordance, which is a normal and good thing to do.
fn fakes<'w>(
    workspace: &'w Workspace,
    owned: &BTreeSet<&str>,
) -> (Vec<Finding>, BTreeSet<&'w str>) {
    let mut fakes = Vec::new();
    let mut faked = BTreeSet::new();
    for module in &workspace.modules {
        for item in &module.facts.items {
            let Kind::Impl {
                of: Some(implemented),
                target,
            } = &item.kind
            else {
                continue;
            };
            let in_tests = module.has_in_tests(item);
            let is_fake = in_tests || FAKE_NAME.is_match(target);
            if !is_fake || !owned.contains(implemented.as_str()) {
                continue;
            }
            let place = module.at(item.line);
            faked.insert(implemented.as_str());
            fakes.push(Finding {
                signal: json!({
                    "where": place.label(),
                    "trait": implemented,
                    "type": target,
                    "in_test_scope": in_tests,
                }),
                place,
            });
        }
    }
    (fakes, faked)
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::krate;

    fn evidence(source: &str) -> serde_json::Value {
        let verdict = check(&krate(&[("src/lib.rs", source)])).into_json();
        verdict["evidence"][0].clone()
    }

    #[test]
    fn a_fake_is_one_by_its_place_or_by_its_name() {
        for fake in [
            "trait Port {} #[cfg(test)] mod tests { impl Port for Twin {} }",
            "trait Port {} impl Port for InMemoryPort {} #[cfg(test)] mod tests {}",
        ] {
            assert_eq!(evidence(fake), json!("1 of 1 owned trait(s) have a fake"));
        }
    }

    #[test]
    fn an_implementation_that_ships_under_its_own_name_is_no_fake() {
        assert_eq!(
            evidence("trait Port {} impl Port for Disk {} #[cfg(test)] mod tests {}"),
            json!("tests substitute nothing that implements an owned trait")
        );
    }

    #[test]
    fn without_tests_or_traits_there_is_nothing_to_judge() {
        assert_eq!(
            evidence("trait Port {}"),
            json!("no tests, so nothing was substituted either way")
        );
        assert_eq!(
            evidence("#[cfg(test)] mod tests {}"),
            json!("no owned trait to substitute; the gateway intent covers that")
        );
    }
}
