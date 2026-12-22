//! What a check answers.

use serde_json::{json, Value};

/// A place in the workspace.
#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub struct Place {
    path: String,
    /// One-based. Zero when it is not known.
    line: usize,
}

impl Place {
    /// A line of a file.
    pub fn new(path: &str, line: usize) -> Self {
        Self {
            path: path.to_string(),
            line,
        }
    }

    /// A whole file.
    pub fn file(path: &str) -> Self {
        Self::new(path, 0)
    }

    /// The place as `path:line`, as the signals have it.
    pub fn label(&self) -> String {
        format!("{}:{}", self.path, self.line)
    }

    fn to_json(&self) -> Value {
        if self.line == 0 {
            json!({"path": self.path})
        } else {
            json!({"path": self.path, "line": self.line})
        }
    }
}

/// Does the project hold the intent, as far as a check can tell?
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Answer {
    /// Nothing in the project raises the question.
    NotApplicable,
    /// What the check read is the whole of what the intent asks.
    Held,
    /// There is a fault.
    Refuted,
    /// The check looked for faults and found none, which does not show that the
    /// intent is held.
    Unproven,
}

/// The answer of a check, with what it rests on.
#[derive(Debug)]
pub struct Verdict {
    answer: Answer,
    signals: Value,
    evidence: Vec<String>,
    locations: Vec<Place>,
}

impl Verdict {
    /// The project holds the intent, or it does not.
    pub fn decided(
        held: bool,
        signals: Value,
        evidence: Vec<String>,
        locations: Vec<Place>,
    ) -> Self {
        Self {
            answer: if held { Answer::Held } else { Answer::Refuted },
            signals,
            evidence,
            locations,
        }
    }

    /// There is a fault, at each of these places.
    pub fn refuted(signals: Value, evidence: Vec<String>, locations: Vec<Place>) -> Self {
        Self::decided(false, signals, evidence, locations)
    }

    /// No fault was found. The evidence says what was found, and what a check
    /// cannot judge.
    pub fn unproven(signals: Value, evidence: Vec<String>) -> Self {
        Self {
            answer: Answer::Unproven,
            signals,
            evidence,
            locations: Vec::new(),
        }
    }

    /// The project never had occasion to hold the intent.
    pub fn not_applicable(signals: Value, reason: &str, locations: Vec<Place>) -> Self {
        Self {
            answer: Answer::NotApplicable,
            signals,
            evidence: vec![reason.to_string()],
            locations,
        }
    }

    /// The document that the protocol asks for.
    pub fn into_json(self) -> Value {
        let followed = match self.answer {
            Answer::Held => Value::Bool(true),
            // A reader looks at `applicable` first, so `false` says nothing here.
            Answer::Refuted | Answer::NotApplicable => Value::Bool(false),
            Answer::Unproven => Value::Null,
        };
        let locations: Vec<Value> = self.locations.iter().map(Place::to_json).collect();
        json!({
            "applicable": self.answer != Answer::NotApplicable,
            "followed": followed,
            "signals": self.signals,
            "evidence": self.evidence,
            "locations": locations,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::{Place, Verdict};
    use serde_json::json;

    #[test]
    fn each_answer_has_its_own_pair_of_fields() {
        let fields = |verdict: Verdict| {
            let document = verdict.into_json();
            (document["applicable"].clone(), document["followed"].clone())
        };
        let none = || (json!({}), Vec::new());

        let (signals, evidence) = none();
        assert_eq!(
            fields(Verdict::decided(true, signals, evidence, Vec::new())),
            (json!(true), json!(true))
        );
        let (signals, evidence) = none();
        assert_eq!(
            fields(Verdict::refuted(signals, evidence, Vec::new())),
            (json!(true), json!(false))
        );
        let (signals, evidence) = none();
        assert_eq!(
            fields(Verdict::unproven(signals, evidence)),
            (json!(true), json!(null))
        );
        assert_eq!(
            fields(Verdict::not_applicable(json!({}), "no tests", Vec::new())),
            (json!(false), json!(false))
        );
    }

    #[test]
    fn a_place_leaves_out_a_line_that_is_not_known() {
        let places = vec![Place::new("src/lib.rs", 3), Place::file("a/Cargo.toml")];
        let document = Verdict::refuted(json!({}), Vec::new(), places).into_json();
        assert_eq!(
            document["locations"],
            json!([{"path": "src/lib.rs", "line": 3}, {"path": "a/Cargo.toml"}])
        );
    }
}
