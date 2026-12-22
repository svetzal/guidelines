//! Can each test fail on an outcome?

use std::collections::HashSet;

use serde_json::json;

use super::{places, signals, Finding};
use crate::assertions::asserting_functions;
use crate::functions::{test_functions, Function};
use crate::verdict::Verdict;
use crate::workspace::Workspace;

/// Judge the workspace.
pub fn check(workspace: &Workspace) -> Verdict {
    let tests: Vec<Function<'_>> = test_functions(&workspace.modules)
        .into_iter()
        .filter(Function::is_test)
        .collect();
    if tests.is_empty() {
        let reason = "no tests, so there is nothing they could assert";
        return Verdict::not_applicable(json!({"tests": 0}), reason, Vec::new());
    }

    let asserting: HashSet<_> = asserting_functions(&workspace.modules)
        .iter()
        .map(identity)
        .collect();
    let silent: Vec<Finding> = tests
        .iter()
        .filter(|test| !asserting.contains(&identity(test)))
        .map(|test| {
            let place = test.module.at(test.item.line);
            Finding {
                signal: json!({"where": place.label(), "test": test.item.path}),
                place,
            }
        })
        .collect();
    let shown = json!({"tests": tests.len(), "tests_that_assert_nothing": signals(&silent)});
    if !silent.is_empty() {
        let fault = format!("{} of {} test(s) assert nothing", silent.len(), tests.len());
        return Verdict::refuted(shown, vec![fault], places(&silent));
    }
    Verdict::unproven(
        shown,
        vec![
            format!("each of the {} test(s) can fail on an outcome", tests.len()),
            "A check cannot tell whether a test asserts the behavior that matters, or only how \
             the code is built."
                .to_string(),
        ],
    )
}

fn identity<'w>(function: &Function<'w>) -> (&'w str, &'w str, usize) {
    let (module, item) = (function.module, function.item);
    (&module.path, &item.path, item.line)
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::krate;

    #[test]
    fn a_test_that_asserts_nothing_is_named() {
        let source = "#[test] fn good() { assert!(ok) }\n#[test] fn silent() { run() }";
        let verdict = check(&krate(&[("tests/t.rs", source)])).into_json();
        assert_eq!(verdict["followed"], json!(false));
        assert_eq!(
            verdict["signals"],
            json!({
                "tests": 2,
                "tests_that_assert_nothing": [{"where": "tests/t.rs:2", "test": "silent"}],
            })
        );
    }
}
