//! What a check answers.

use serde_json::{json, Value};

/// A place in the workspace.
#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub struct Place {
    /// What the evidence calls the file.
    name: String,
    /// Its path from the workspace. `None` when it is above that.
    path: Option<String>,
    /// One-based. Zero when it is not known.
    line: usize,
}

impl Place {
    /// A line of a file.
    pub fn new(path: &str, line: usize) -> Self {
        Self {
            name: path.to_string(),
            path: Some(path.to_string()),
            line,
        }
    }

    /// A line of a file that has a path from the repository around the project.
    pub fn in_repository(path: &str, project: &str, line: usize) -> Self {
        Self {
            name: path.to_string(),
            path: crate::folder::within(path, project).map(str::to_string),
            line,
        }
    }

    /// Is it above the workspace? Then the evidence can name it, and a location cannot.
    pub fn is_above(&self) -> bool {
        self.path.is_none()
    }

    /// A whole file.
    pub fn file(path: &str) -> Self {
        Self::new(path, 0)
    }

    /// The `Cargo.toml` in a folder.
    pub fn manifest_of(folder: &str) -> Self {
        Self::file(&crate::folder::join(folder, "Cargo.toml"))
    }

    /// Another line of the same file.
    pub fn on_line(&self, line: usize) -> Self {
        Self {
            line,
            ..self.clone()
        }
    }

    /// The place as `path:line`, as the signals have it, or the path alone.
    pub fn label(&self) -> String {
        if self.line == 0 {
            self.name.clone()
        } else {
            format!("{}:{}", self.name, self.line)
        }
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
    /// Each thing that only a person can settle, and the places it is about.
    to_judge: Vec<(String, Vec<Place>)>,
}

/// So many places are written out in the evidence. The signals have them all.
const SHOWN: usize = 5;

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
            to_judge: Vec::new(),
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
            to_judge: Vec::new(),
        }
    }

    /// The project never had occasion to hold the intent.
    pub fn not_applicable(signals: Value, reason: &str, locations: Vec<Place>) -> Self {
        Self {
            answer: Answer::NotApplicable,
            signals,
            evidence: vec![reason.to_string()],
            locations,
            to_judge: Vec::new(),
        }
    }

    /// The same answer, with something that only a person can settle.
    ///
    /// The evidence says the same in words. The protocol has a list of such places only
    /// for an answer that is not settled, so any other answer has the evidence alone.
    pub fn with_question(mut self, text: String, places: Vec<Place>) -> Self {
        self.evidence.push(text.clone());
        if self.answer == Answer::Unproven {
            self.to_judge.push((text, places));
        }
        self
    }

    /// The same answer, with the files that the check could not read.
    ///
    /// Nobody knows what is in them, so a project with one is not shown to hold the
    /// intent. A fault that was found stays a fault.
    pub fn with_unread_files(mut self, unread: &[(Place, &str)]) -> Self {
        if unread.is_empty() {
            return self;
        }
        let what = format!(
            "{} file(s) cannot be parsed, and this says nothing about them",
            unread.len()
        );
        let shown: Vec<String> = unread
            .iter()
            .take(SHOWN)
            .map(|(place, _)| place.label())
            .collect();
        let more = match unread.len().saturating_sub(SHOWN) {
            0 => String::new(),
            more => format!(" and {more} more"),
        };
        self.evidence
            .push(format!("{what}: {}{more}", shown.join(", ")));
        self.signals["files_that_cannot_be_parsed"] = unread
            .iter()
            .map(|(place, fault)| json!({"where": place.label(), "error": fault}))
            .collect();
        if matches!(self.answer, Answer::Held | Answer::Unproven) {
            self.answer = Answer::Unproven;
            self.locations.clear();
            let places = unread.iter().map(|(place, _)| place.clone()).collect();
            self.to_judge.push((what, places));
        }
        self
    }

    /// The document that the protocol asks for.
    pub fn into_json(self) -> Value {
        let followed = match self.answer {
            Answer::Held => Value::Bool(true),
            // A reader looks at `applicable` first, so `false` says nothing here.
            Answer::Refuted | Answer::NotApplicable => Value::Bool(false),
            Answer::Unproven => Value::Null,
        };
        let places = |places: &[Place]| {
            let inside = places.iter().filter(|place| !place.is_above());
            inside.map(Place::to_json).collect::<Value>()
        };
        let mut document = json!({
            "applicable": self.answer != Answer::NotApplicable,
            "followed": followed,
            "signals": self.signals,
            "evidence": self.evidence,
            "locations": places(&self.locations),
        });
        if !self.to_judge.is_empty() {
            document["to_judge"] = self
                .to_judge
                .iter()
                .map(|(text, about)| json!({"text": text, "locations": places(about)}))
                .collect();
        }
        document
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
    fn an_unread_file_takes_away_that_the_intent_is_held_and_no_fault() {
        let unread = [(Place::new("src/a.rs", 2), "expected `(`")];
        let after = |held| {
            let places = vec![Place::new("src/lib.rs", 1)];
            Verdict::decided(held, json!({}), Vec::new(), places)
                .with_unread_files(&unread)
                .into_json()
        };
        let held = after(true);
        assert_eq!(held["followed"], json!(null));
        assert_eq!(held["locations"], json!([]));
        assert_eq!(
            held["to_judge"][0]["locations"],
            json!([{"path": "src/a.rs", "line": 2}])
        );
        let refuted = after(false);
        assert_eq!(refuted["followed"], json!(false));
        assert_eq!(refuted.get("to_judge"), None);
        assert_eq!(
            refuted["signals"]["files_that_cannot_be_parsed"],
            json!([{"where": "src/a.rs:2", "error": "expected `(`"}])
        );
    }

    #[test]
    fn a_question_is_listed_only_when_the_answer_is_not_settled() {
        let asked = |verdict: Verdict| {
            let places = vec![Place::new("src/lib.rs", 3)];
            verdict
                .with_question("is it so?".to_string(), places)
                .with_unread_files(&[(Place::new("src/a.rs", 2), "expected `(`")])
                .into_json()
        };
        let open = asked(Verdict::unproven(json!({}), Vec::new()));
        assert_eq!(open["evidence"][0], json!("is it so?"));
        assert_eq!(
            open["to_judge"][0],
            json!({"text": "is it so?", "locations": [{"path": "src/lib.rs", "line": 3}]})
        );
        assert_eq!(open["to_judge"].as_array().unwrap().len(), 2);

        let refuted = asked(Verdict::refuted(json!({}), Vec::new(), Vec::new()));
        assert_eq!(refuted["evidence"][0], json!("is it so?"));
        assert_eq!(refuted.get("to_judge"), None);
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
