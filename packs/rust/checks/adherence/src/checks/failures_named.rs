//! Does each test of a failure say which failure it expects?

use std::collections::BTreeSet;

use serde_json::json;

use super::{places, signals, Finding};
use crate::facts::Kind;
use crate::functions::{test_functions, Function};
use crate::module::Module;
use crate::verdict::Verdict;
use crate::workspace::Workspace;

/// These give `Err` for "there is none" or "not in time", and the error says no more
/// than that. An assertion that the result is an error is then the whole outcome.
const ABSENCE_REPORTED_AS_ERROR: [&str; 6] = [
    "metadata",
    "recv_timeout",
    "symlink_metadata",
    "timeout",
    "try_recv",
    "var",
];

/// Judge the workspace.
pub fn check(workspace: &Workspace) -> Verdict {
    let tests: Vec<Function<'_>> = test_functions(&workspace.modules)
        .into_iter()
        .filter(Function::is_test)
        .collect();
    if tests.is_empty() {
        let reason = "no tests, so no failure is tested either way";
        return Verdict::not_applicable(json!({"tests": 0}), reason, Vec::new());
    }

    let without_detail = functions_with_unit_errors(&workspace.modules);
    let vague: Vec<Finding> = tests
        .iter()
        .flat_map(|test| claims_of_any_failure(test, &without_detail))
        .collect();
    let shown = json!({"tests": tests.len(), "failures_not_named": signals(&vague)});
    if !vague.is_empty() {
        let fault = format!(
            "{} assertion(s) accept any failure: the test does not say which failure it expects",
            vague.len()
        );
        return Verdict::refuted(shown, vec![fault], places(&vague));
    }
    Verdict::unproven(
        shown,
        vec![
            format!(
                "none of the {} test(s) accepts just any failure",
                tests.len()
            ),
            "A check cannot tell which edge cases and failures matter here, or whether a test \
             covers them."
                .to_string(),
        ],
    )
}

fn claims_of_any_failure(test: &Function<'_>, without_detail: &BTreeSet<&str>) -> Vec<Finding> {
    let finding = |line: usize, claim: &str| {
        let place = test.module.at(line);
        Finding {
            signal: json!({"where": place.label(), "claim": claim}),
            place,
        }
    };
    let mut found = Vec::new();
    if test.should_panic() && !test.says_which_panic() {
        found.push(finding(test.item.line, "#[should_panic]"));
    }
    for claim in &test.module.facts.asserted_errors {
        let giver = claim.given_by.as_deref().unwrap_or_default();
        let giver = giver.rsplit("::").next().unwrap_or(giver);
        let has_detail =
            !ABSENCE_REPORTED_AS_ERROR.contains(&giver) && !without_detail.contains(giver);
        if claim.in_item == test.item.path && !claim.used_elsewhere && has_detail {
            found.push(finding(claim.line, &claim.subject));
        }
    }
    found
}

/// Names that only functions returning `Result<_, ()>` have.
fn functions_with_unit_errors(modules: &[Module]) -> BTreeSet<&str> {
    let (mut give_detail, mut give_none) = (BTreeSet::new(), BTreeSet::new());
    for item in modules.iter().flat_map(|module| &module.facts.items) {
        let (Kind::Function { returns, .. } | Kind::TraitFunction { returns }) = &item.kind else {
            continue;
        };
        let is_unit = returns
            .as_ref()
            .is_some_and(|returned| returned.ends_with(", () >"));
        if is_unit {
            give_none.insert(item.name.as_str());
        } else {
            give_detail.insert(item.name.as_str());
        }
    }
    &give_none - &give_detail
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::krate;

    fn vague(source: &str) -> serde_json::Value {
        let verdict = check(&krate(&[("tests/t.rs", source)])).into_json();
        verdict["signals"]["failures_not_named"].clone()
    }

    #[test]
    fn a_test_that_accepts_any_failure_is_named() {
        assert_eq!(
            vague(
                "#[test] #[should_panic] fn a() {}
                 #[test] fn b() { assert!(my::parse(x).is_err()); }"
            ),
            json!([
                {"where": "tests/t.rs:1", "claim": "#[should_panic]"},
                {"where": "tests/t.rs:2", "claim": "my::parse(x)"},
            ])
        );
    }

    #[test]
    fn an_error_that_has_nothing_to_say_needs_no_look() {
        for source in [
            "#[test] #[should_panic(expected = \"empty\")] fn t() {}",
            "#[test] fn t() { assert!(std::env::var(x).is_err()); }",
            "#[test] fn t() { assert!(inbox.try_recv().is_err()); }",
            "#[test] fn t() { assert!(unit(x).is_err()); } fn unit() -> Result<u8, ()> { r }",
            "#[test] fn t() { let r = f(); assert!(r.is_err()); assert_eq!(r, Err(E)); }",
        ] {
            assert_eq!(vague(source), json!([]), "{source}");
        }
    }
}
