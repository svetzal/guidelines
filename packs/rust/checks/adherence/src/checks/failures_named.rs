//! Does each test of a failure say which failure it expects?

use std::collections::BTreeSet;

use serde_json::json;

use super::low_level::shown;
use super::{Finding, places, signals};
use crate::facts::{AssertedError, Kind};
use crate::functions::{Function, test_functions};
use crate::imports::without_generics;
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
    let (mut vague, mut parsers) = (Vec::new(), Vec::new());
    for test in &tests {
        if test.should_panic() && !test.says_which_panic() {
            vague.push(finding(test, test.item.line, "#[should_panic]"));
        }
        for claim in claims_of_any_error(test, &without_detail) {
            let kind = if is_from_a_parser(claim) {
                &mut parsers
            } else {
                &mut vague
            };
            kind.push(finding(test, claim.line, &claim.subject));
        }
    }
    let signals = json!({
        "tests": tests.len(),
        "failures_not_named": signals(&vague),
        "parsers_that_only_refuse": signals(&parsers),
    });
    let verdict = if vague.is_empty() {
        let found = if parsers.is_empty() {
            format!(
                "none of the {} test(s) accepts just any failure",
                tests.len()
            )
        } else {
            "only assertions about a parser accept just any failure".to_string()
        };
        let limit = "A check cannot tell which edge cases and failures matter here, or whether a \
                     test covers them.";
        Verdict::unproven(signals, vec![found, limit.to_string()])
    } else {
        let fault = format!(
            "{} assertion(s) accept any failure: the test does not say which failure it expects",
            vague.len()
        );
        Verdict::refuted(signals, vec![fault], places(&vague))
    };
    if parsers.is_empty() {
        return verdict;
    }
    let places = places(&parsers);
    let question = format!(
        "{} assertion(s) say only that a parser refuses a text: can it refuse that text for more \
         than one reason? Then the test should say which. ({})",
        places.len(),
        shown(&places)
    );
    verdict.with_question(question, places)
}

fn finding(test: &Function<'_>, line: usize, claim: &str) -> Finding {
    let place = test.module.at(line);
    Finding {
        signal: json!({"where": place.label(), "claim": claim}),
        place,
    }
}

/// The assertions of a test that a result is an error, where the error could say more.
fn claims_of_any_error<'t>(
    test: &'t Function<'_>,
    without_detail: &'t BTreeSet<&str>,
) -> impl Iterator<Item = &'t AssertedError> {
    test.module.facts.asserted_errors.iter().filter(|claim| {
        let giver = last_name(claim.given_by.as_deref().unwrap_or_default());
        let has_detail =
            !ABSENCE_REPORTED_AS_ERROR.contains(&giver) && !without_detail.contains(giver);
        claim.in_item == test.item.path && !claim.used_elsewhere && has_detail
    })
}

/// For a parser, that it refuses a text is often the whole outcome. Only these names count:
/// a guard or a constructor that gives an error has a reason that the test should name.
fn is_from_a_parser(claim: &AssertedError) -> bool {
    let giver = without_generics(claim.given_by.as_deref().unwrap_or_default());
    let name = last_name(&giver);
    name == "parse" || name == "from_str" || name.starts_with("parse_")
}

fn last_name(path: &str) -> &str {
    path.rsplit("::").next().unwrap_or(path)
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
                 #[test] fn b() { assert!(my::rate(x).is_err()); }"
            ),
            json!([
                {"where": "tests/t.rs:1", "claim": "#[should_panic]"},
                {"where": "tests/t.rs:2", "claim": "my::rate(x)"},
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

    const PARSERS: [&str; 7] = [
        "\"gemini\".parse::<Provider>()",
        "parse(x)",
        "parse::<Provider>(x)",
        "my::parse_rate(x)",
        "reader.parse_rate(x)",
        "Provider::from_str(x)",
        "<Provider as FromStr>::from_str(x)",
    ];

    #[test]
    fn a_parser_that_refuses_a_text_is_for_a_person_to_judge() {
        for parser in PARSERS {
            let source = format!("#[test]\nfn t() {{ assert!({parser}.is_err()); }}");
            let verdict = check(&krate(&[("tests/t.rs", &source)])).into_json();
            assert_eq!(verdict["followed"], json!(null), "{parser}");
            assert_eq!(verdict["locations"], json!([]), "{parser}");
            assert_eq!(verdict["signals"]["failures_not_named"], json!([]));
            assert_eq!(
                verdict["signals"]["parsers_that_only_refuse"],
                json!([{"where": "tests/t.rs:2", "claim": parser.replace(' ', "")}])
            );
            assert_eq!(
                verdict["to_judge"][0]["locations"],
                json!([{"path": "tests/t.rs", "line": 2}])
            );
            assert_eq!(verdict["evidence"][2], verdict["to_judge"][0]["text"]);
        }
    }

    #[test]
    fn a_failure_of_anything_but_a_parser_stays_a_fault() {
        for source in [
            "#[test] fn t() { assert!(store.enforce_can_advance(\"one\", &[]).is_err()); }",
            "#[test] fn t() { assert!(Provider::try_from(x).is_err()); }",
            "#[test] fn t() { assert!(parser(x).is_err()); }",
            "#[test] fn t() { assert!(reparse(x).is_err()); }",
            "#[test] fn t() { assert!(parse::validate(x).is_err()); }",
            "#[test] fn t() { assert!(load::<parse>(x).is_err()); }",
            "#[test] fn t() { assert!(parse(x).and_then(check).is_err()); }",
            "#[test] #[should_panic] fn t() { parse(x).unwrap(); }",
        ] {
            let verdict = check(&krate(&[("tests/t.rs", source)])).into_json();
            assert_eq!(verdict["followed"], json!(false), "{source}");
            assert_eq!(verdict["signals"]["parsers_that_only_refuse"], json!([]));
        }
    }

    #[test]
    fn a_question_about_a_parser_stands_beside_a_fault() {
        let source = "#[test] fn a() { assert!(guard(x).is_err()); }
                      #[test] fn b() { assert!(parse(x).is_err()); }";
        let verdict = check(&krate(&[("tests/t.rs", source)])).into_json();
        assert_eq!(verdict["followed"], json!(false));
        assert_eq!(
            verdict["locations"],
            json!([{"path": "tests/t.rs", "line": 1}])
        );
        assert_eq!(
            verdict["signals"]["parsers_that_only_refuse"],
            json!([{"where": "tests/t.rs:2", "claim": "parse(x)"}])
        );
        assert_eq!(verdict.get("to_judge"), None);
        let question = verdict["evidence"][1].as_str().unwrap();
        assert!(question.contains("tests/t.rs:2"), "{question}");
    }

    #[test]
    fn a_parser_whose_error_is_looked_at_or_says_nothing_is_no_question() {
        for source in [
            "#[test] fn t() { let r = parse(x); assert!(r.is_err()); assert_eq!(r, Err(E)); }",
            "#[test] fn t() { assert!(parse(x).is_err()); } fn parse() -> Result<u8, ()> { r }",
        ] {
            let verdict = check(&krate(&[("tests/t.rs", source)])).into_json();
            assert_eq!(verdict["signals"]["parsers_that_only_refuse"], json!([]));
            assert_eq!(verdict.get("to_judge"), None, "{source}");
        }
    }
}
