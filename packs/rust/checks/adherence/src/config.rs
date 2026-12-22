//! The settings a project has for an intent.

use std::collections::HashSet;
use std::path::PathBuf;

use fancy_regex::{Captures, Regex, RegexBuilder};
use serde_json::{Map, Value};

use crate::refusal::Refusal;

const RULE_PATTERN: &str = "business_rule_pattern";
const RULE_MINIMUM: &str = "business_rule_minimum_matches";
const BASELINE: &str = "baseline_root";

/// The JSON object of the project's settings for the intent.
#[derive(Default)]
pub struct Config(Map<String, Value>);

impl Config {
    /// The settings in a JSON document. When it does not hold them, the error says
    /// why, as words that follow the name of the file.
    pub fn parse(text: &[u8]) -> Result<Self, String> {
        match serde_json::from_slice(text) {
            Ok(Value::Object(settings)) => Ok(Self(settings)),
            Ok(_) => Err("must hold a JSON object".to_string()),
            Err(fault) => Err(format!("is not JSON: {fault}")),
        }
    }

    /// What marks a business rule in this project. Only the project knows, so a check
    /// that asks cannot decide until the project says.
    pub fn business_rules(&self) -> Result<BusinessRules, Refusal> {
        let pattern = self.0.get(RULE_PATTERN).and_then(Value::as_str);
        let Some(pattern) = pattern.filter(|pattern| !pattern.is_empty()) else {
            return Err(Refusal::MissingSetting(
                "This check needs to know which values in the code are business rules: set \
                 business_rule_pattern to a regular expression that matches them, such as the \
                 rates and limits the project works with.",
            ));
        };
        let minimum = match self.0.get(RULE_MINIMUM) {
            None => 2.0,
            Some(value) => value
                .as_f64()
                .ok_or_else(|| Refusal::BadSetting(RULE_MINIMUM, "must be a number".to_string()))?,
        };
        BusinessRules::new(pattern, minimum)
    }

    /// A workspace whose public items are not scored, when there is one.
    pub fn baseline_root(&self) -> Result<Option<PathBuf>, Refusal> {
        match self.0.get(BASELINE) {
            None | Some(Value::Null) => Ok(None),
            Some(Value::String(path)) if path.is_empty() => Ok(None),
            Some(Value::String(path)) => Ok(Some(PathBuf::from(path))),
            Some(_) => Err(Refusal::BadSetting(
                BASELINE,
                "must be the path of a folder".to_string(),
            )),
        }
    }
}

/// Tells whether source text states the business rules of a project.
#[derive(Debug)]
pub struct BusinessRules {
    pattern: Regex,
    minimum: f64,
}

impl BusinessRules {
    /// Text states the rules when the pattern matches this many different things in it.
    ///
    /// The person who sets the pattern can use look-around and back-references.
    pub fn new(pattern: &str, minimum: f64) -> Result<Self, Refusal> {
        // A large file can take many steps. The verifier stops a check that takes too long.
        let pattern = RegexBuilder::new(pattern)
            .backtrack_limit(usize::MAX)
            .build();
        let pattern = pattern.map_err(|fault| {
            bad_pattern(
                "is not a regular expression that this check can use",
                &fault,
            )
        })?;
        Ok(Self { pattern, minimum })
    }

    /// Does this source text state the business rules?
    ///
    /// Two matches are the same when their groups are, or, in a pattern without
    /// groups, when the whole of what they match is.
    pub fn are_in(&self, source: &str) -> Result<bool, Refusal> {
        let mut seen = HashSet::new();
        for found in self.pattern.captures_iter(source) {
            let found = found.map_err(|fault| bad_pattern("could not be matched", &fault))?;
            seen.insert(what_matched(&found));
        }
        Ok(seen.len() as f64 >= self.minimum)
    }
}

fn what_matched<'s>(found: &Captures<'s, str>) -> Vec<&'s str> {
    let first = usize::from(found.len() > 1);
    (first..found.len())
        .map(|group| found.get(group).map_or("", |matched| matched.as_str()))
        .collect()
}

/// The faults of a pattern come with a drawing of the pattern, over several lines.
fn bad_pattern(what: &str, fault: &fancy_regex::Error) -> Refusal {
    let fault = fault.to_string();
    let fault: Vec<&str> = fault.split_whitespace().collect();
    Refusal::BadSetting(RULE_PATTERN, format!("{what}: {}", fault.join(" ")))
}

#[cfg(test)]
mod tests {
    use super::{BusinessRules, Config};
    use crate::refusal::Refusal;

    fn are_in(pattern: &str, minimum: f64, source: &str) -> bool {
        let rules = BusinessRules::new(pattern, minimum).unwrap();
        rules.are_in(source).unwrap()
    }

    #[test]
    fn different_matches_count_and_repeated_ones_do_not() {
        assert!(are_in(r"\b500\b|\b20\b", 2.0, "500 and 20"));
        assert!(!are_in(r"\b500\b|\b20\b", 2.0, "500 and 500, not 5000"));
        assert!(are_in("x", 0.0, ""));
    }

    #[test]
    fn groups_say_what_makes_a_match_different() {
        assert!(!are_in(r"(rate)_\d", 2.0, "rate_1 rate_2"));
        assert!(are_in(r"(rate)_(\d)", 2.0, "rate_1 rate_2"));
        assert!(are_in(r"(a)?b", 2.0, "ab b"));
    }

    #[test]
    fn a_pattern_can_look_around_and_back() {
        assert!(are_in(r"(?<!v)\d+(?!px)\b", 2.0, "10 v9 11px 12"));
        assert!(are_in(r#"(["'])\d\1"#, 2.0, r#""1" '2'"#));
    }

    #[test]
    fn a_long_text_without_a_match_is_read_to_its_end() {
        let text = format!("{} 500 20", "x1 ".repeat(400_000));
        assert!(are_in(r"(?<![\w.])\d+(?!px)\b", 2.0, &text));
    }

    #[test]
    fn without_a_pattern_the_setting_is_asked_for() {
        for text in ["{}", r#"{"business_rule_pattern": ""}"#] {
            let refusal = Config::parse(text.as_bytes()).unwrap().business_rules();
            assert!(matches!(refusal, Err(Refusal::MissingSetting(_))), "{text}");
        }
    }

    #[test]
    fn a_setting_that_cannot_be_used_is_named_in_one_line() {
        for (text, name) in [
            (
                r#"{"business_rule_pattern": "(a"}"#,
                "business_rule_pattern",
            ),
            (
                r#"{"business_rule_pattern": "a", "business_rule_minimum_matches": "2"}"#,
                "business_rule_minimum_matches",
            ),
        ] {
            let refusal = Config::parse(text.as_bytes())
                .unwrap()
                .business_rules()
                .unwrap_err()
                .to_string();
            assert!(refusal.contains(name), "{refusal}");
            assert_eq!(refusal.lines().count(), 1, "{refusal}");
        }
    }

    #[test]
    fn a_document_that_is_no_object_is_refused() {
        let fault = |text: &str| Config::parse(text.as_bytes()).err().unwrap();
        assert_eq!(fault("[1]"), "must hold a JSON object");
        assert!(fault("{").starts_with("is not JSON: "));
    }
}
