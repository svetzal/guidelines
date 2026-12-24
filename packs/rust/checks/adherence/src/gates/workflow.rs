//! What a workflow of GitHub says about its jobs, apart from the commands in them.

use std::collections::BTreeMap;

use super::shell::Force;
use super::yaml::{Node, Value};
use super::When;

/// Values by the name that an expression has for them, such as `matrix.rust`.
pub type Names = BTreeMap<String, String>;

/// So many combinations of a matrix are looked at.
const COMBINATIONS: usize = 128;

/// What makes the workflow run by itself. `None` when a person starts it, or when only
/// another workflow does.
pub fn when(workflow: &Node) -> Option<When> {
    let on = workflow.get("on")?;
    let names = || {
        let listed = on.items().iter().filter_map(Node::text);
        let keys = on.entries().iter().map(|(name, _)| name.as_str());
        on.text().into_iter().chain(listed).chain(keys)
    };
    names()
        .filter_map(|name| match name {
            "push" => {
                let push = on.get("push");
                let has = |key| push.is_some_and(|push| push.get(key).is_some());
                let only_tags = (has("tags") || has("tags-ignore"))
                    && !has("branches")
                    && !has("branches-ignore");
                Some(if only_tags {
                    When::Release
                } else {
                    When::Change
                })
            }
            "pull_request" | "pull_request_target" | "merge_group" | "workflow_run" => {
                Some(When::Change)
            }
            "schedule" => Some(When::Timetable),
            "release" | "create" => Some(When::Release),
            _ => None,
        })
        .min()
}

/// What `if` and `continue-on-error` make of a failure. `None` when it never runs.
pub fn force(node: &Node, names: &Names) -> Option<Force> {
    let value = |key| Some(plain(&fill(node.get(key)?.text()?, names)));
    let condition = match value("if").as_deref() {
        None | Some("true" | "always()" | "success()" | "!cancelled()" | "! cancelled()") => {
            Force::Stops
        }
        Some("false") => return None,
        Some(_) => Force::Doubtful("it runs only under a condition"),
    };
    let goes_on = match value("continue-on-error").as_deref() {
        None | Some("false") => Force::Stops,
        Some("true") => Force::Passes("continue-on-error lets a failure through"),
        Some(_) => Force::Doubtful("its continue-on-error is worked out when it runs"),
    };
    Some(condition.max(goes_on))
}

/// An expression without the `${{ }}` around it.
fn plain(text: &str) -> String {
    let text = text.trim();
    text.strip_prefix("${{")
        .and_then(|text| text.strip_suffix("}}"))
        .unwrap_or(text)
        .trim()
        .to_string()
}

/// Every combination of the matrix of a job. One without names when it has none, or when
/// it is worked out when the workflow runs.
pub fn combinations(job: &Node) -> Vec<Names> {
    let none = || vec![Names::new()];
    let Some(matrix) = job
        .get("strategy")
        .and_then(|strategy| strategy.get("matrix"))
    else {
        return none();
    };
    let mut found = none();
    for (key, values) in matrix.entries() {
        if key == "include" || key == "exclude" {
            continue;
        }
        let values: Vec<Names> = values.items().iter().map(|item| named(key, item)).collect();
        if values.is_empty() {
            continue;
        }
        let combined = found
            .iter()
            .flat_map(|names| {
                values.iter().map(move |value| {
                    let mut names = names.clone();
                    names.extend(value.clone());
                    names
                })
            })
            .take(COMBINATIONS)
            .collect();
        found = combined;
    }
    let has_base = found.iter().any(|names| !names.is_empty());
    let base = found.clone();
    let mut added = Vec::new();
    for item in matrix.get("include").map(Node::items).unwrap_or_default() {
        let extra: Names = item
            .entries()
            .iter()
            .flat_map(|(key, value)| named(key, value))
            .collect();
        let mut fits_one = false;
        for (names, base) in found.iter_mut().zip(&base) {
            let fits = extra
                .iter()
                .all(|(key, value)| base.get(key).is_none_or(|known| known == value));
            if has_base && fits {
                names.extend(extra.clone());
                fits_one = true;
            }
        }
        if !fits_one {
            added.push(extra);
        }
    }
    if !has_base && !added.is_empty() {
        return added;
    }
    found.extend(added);
    found
}

/// `matrix.key`, and `matrix.key.inner` when the value is a map.
fn named(key: &str, value: &Node) -> Names {
    match &value.value {
        Value::Text(text) => Names::from([(format!("matrix.{key}"), text.clone())]),
        Value::Map(entries) => entries
            .iter()
            .filter_map(|(inner, value)| {
                Some((format!("matrix.{key}.{inner}"), value.text()?.to_string()))
            })
            .collect(),
        Value::Null | Value::List(_) => Names::new(),
    }
}

/// The text with the values of known names in the place of their `${{ }}`.
pub fn fill(text: &str, names: &Names) -> String {
    let mut filled = String::new();
    let mut rest = text;
    while let Some(start) = rest.find("${{") {
        let Some(length) = rest[start..].find("}}") else {
            break;
        };
        let end = start + length + 2;
        filled.push_str(&rest[..start]);
        let expression = &rest[start..end];
        match names.get(&plain(expression)) {
            Some(value) => filled.push_str(value),
            None => filled.push_str(expression),
        }
        rest = &rest[end..];
    }
    filled + rest
}

/// The variables in the `env` of a workflow, a job or a step.
pub fn env(node: &Node, names: &Names) -> Names {
    let entries = node.get("env").map(Node::entries).unwrap_or_default();
    entries
        .iter()
        .filter_map(|(name, value)| Some((name.clone(), fill(value.text()?, names))))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::{combinations, fill, force, when, Names};
    use crate::gates::shell::Force;
    use crate::gates::yaml::parse;
    use crate::gates::When;

    #[test]
    fn a_workflow_runs_for_the_most_telling_of_its_events() {
        for (on, expected) in [
            ("on: push", Some(When::Change)),
            ("on: [workflow_dispatch, pull_request]", Some(When::Change)),
            ("on:\n  push:\n    tags: ['v*']", Some(When::Release)),
            (
                "on:\n  push:\n    tags: ['v*']\n    branches: [main]",
                Some(When::Change),
            ),
            (
                "on:\n  schedule:\n    - cron: '0 0 * * *'\n  push:",
                Some(When::Change),
            ),
            (
                "on:\n  schedule:\n    - cron: '0 0 * * *'",
                Some(When::Timetable),
            ),
            ("on: workflow_dispatch", None),
            ("on:\n  workflow_call:", None),
        ] {
            assert_eq!(when(&parse(on).unwrap()), expected, "{on}");
        }
    }

    #[test]
    fn a_step_that_is_switched_off_never_runs() {
        let of = |text| force(&parse(text).unwrap(), &Names::new());
        assert_eq!(of("run: x"), Some(Force::Stops));
        assert_eq!(of("if: false"), None);
        assert_eq!(of("if: ${{ false }}"), None);
        assert_eq!(of("if: ${{ always() }}"), Some(Force::Stops));
        assert!(matches!(
            of("if: github.ref == 'x'"),
            Some(Force::Doubtful(_))
        ));
        assert!(matches!(
            of("continue-on-error: true"),
            Some(Force::Passes(_))
        ));
    }

    #[test]
    fn a_matrix_gives_each_combination_its_names() {
        let job = parse(
            "strategy:\n  matrix:\n    os: [a, b]\n    rust: [stable, '1.85']\n    include:\n      \
             - os: a\n        extra: yes\n      - os: c\n        rust: beta",
        )
        .unwrap();
        let said: Vec<String> = combinations(&job)
            .iter()
            .map(|names| {
                fill(
                    "${{ matrix.os }} ${{matrix.rust}} ${{ matrix.extra }}",
                    names,
                )
            })
            .collect();
        let none = "${{ matrix.extra }}";
        assert_eq!(
            said,
            [
                "a stable yes".to_string(),
                "a 1.85 yes".to_string(),
                format!("b stable {none}"),
                format!("b 1.85 {none}"),
                format!("c beta {none}"),
            ]
        );
        assert_eq!(combinations(&parse("steps: []").unwrap()), [Names::new()]);
    }
}
