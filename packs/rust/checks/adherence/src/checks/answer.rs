//! Puts together the answer of a check that looks at files and gates.

use serde_json::Value;

use crate::folder::HERE;
use crate::gates::{Gates, Run, Search};
use crate::verdict::{Place, Verdict};

/// What such a check found so far.
#[derive(Default)]
pub struct Answer {
    /// What is as it should be.
    found: Vec<String>,
    faults: Vec<(String, Vec<Place>)>,
    questions: Vec<(String, Vec<Place>)>,
    /// Commands that something out of sight can run, with why it is out of sight.
    unseen: Option<(Vec<String>, String, Vec<Place>)>,
}

impl Answer {
    /// Something that is as it should be.
    pub fn found(&mut self, text: impl Into<String>) {
        self.found.push(text.into());
    }

    /// Something that is wrong.
    pub fn fault(&mut self, text: impl Into<String>, places: Vec<Place>) {
        self.faults.push((text.into(), places));
    }

    /// Something that only a person can settle.
    pub fn question(&mut self, text: impl Into<String>, places: Vec<Place>) {
        self.questions.push((text.into(), places));
    }

    /// Say what a search for a command came to. True when a gate surely runs it.
    ///
    /// It is a fault that no gate runs it only when every gate can be followed.
    pub fn look(&mut self, gates: &Gates, search: &Search<'_>, what: &str) -> bool {
        if let Some(run) = search.sure.first() {
            self.found
                .push(format!("{} runs `{}`", run.at.place.label(), run.text()));
            return true;
        }
        if let Some((run, why)) = search.doubtful.first() {
            let text = format!("{} runs {what}, but {why}", run.at.place.label());
            let places = search.doubtful.iter().map(|(run, _)| run.at.place.clone());
            self.question(text, places.collect());
            return false;
        }
        if let Some((why, places)) = gates.unseen() {
            let (commands, _, _) = self.unseen.get_or_insert((Vec::new(), why, places));
            commands.push(what.to_string());
            return false;
        }
        match search.passes.first() {
            Some((run, why)) => {
                let text = format!(
                    "{} runs {what}, and its failure stops nothing: {why}",
                    run.at.place.label()
                );
                self.fault(text, places(search.passes.iter().map(|(run, _)| *run)));
            }
            None if gates.files.is_empty() => {
                let text = "this repository has no workflow of GitHub and no .hone-gates.json";
                if !self.faults.iter().any(|(known, _)| known == text) {
                    self.fault(text, Vec::new());
                }
                self.fault(format!("no gate runs {what}"), Vec::new());
            }
            None => self.fault(format!("no gate runs {what}"), gates.places()),
        }
        false
    }

    /// A gate can be above the folder of the project, and a location cannot. So the text
    /// names the file, when it does not do so already.
    fn name_what_is_above(&mut self) {
        for (text, places) in self.faults.iter_mut().chain(&mut self.questions) {
            let mut above: Vec<String> = Vec::new();
            for label in places.iter().filter(|p| p.is_above()).map(Place::label) {
                if !text.contains(&label) && !above.contains(&label) {
                    above.push(label);
                }
            }
            if !above.is_empty() {
                text.push_str(&format!(" (read: {})", above.join(", ")));
            }
        }
        for (_, places) in &mut self.questions {
            if places.iter().all(Place::is_above) {
                *places = vec![Place::manifest_of(HERE)];
            }
        }
    }

    /// The verdict of a check that can see all that its intent asks. The project holds it
    /// when there is no fault and no question.
    pub fn into_settled_verdict(self, signals: Value, limit: &str) -> Verdict {
        if self.faults.is_empty() && self.questions.is_empty() && self.unseen.is_none() {
            return Verdict::decided(true, signals, self.found, Vec::new());
        }
        self.into_verdict(signals, limit)
    }

    /// The verdict. `limit` says what the check cannot judge, for when it finds no fault.
    pub fn into_verdict(mut self, signals: Value, limit: &str) -> Verdict {
        if let Some((commands, why, places)) = self.unseen.take() {
            let text = format!(
                "it is not seen that a gate runs {}: {why}",
                commands.join(", ")
            );
            self.question(text, places);
        }
        self.name_what_is_above();
        let (texts, locations): (Vec<String>, Vec<Vec<Place>>) = self.faults.into_iter().unzip();
        if !texts.is_empty() {
            let mut unique: Vec<Place> = Vec::new();
            for place in locations.into_iter().flatten() {
                if !unique.contains(&place) {
                    unique.push(place);
                }
            }
            if unique.iter().all(Place::is_above) {
                unique = vec![Place::manifest_of(HERE)];
            }
            let questions = self.questions.into_iter().map(|(text, _)| text);
            return Verdict::refuted(
                signals,
                texts.into_iter().chain(questions).collect(),
                unique,
            );
        }
        let mut evidence = self.found;
        evidence.push(limit.to_string());
        self.questions.into_iter().fold(
            Verdict::unproven(signals, evidence),
            |verdict, (text, places)| verdict.with_question(text, places),
        )
    }
}

/// Where commands are run.
pub fn places<'g>(runs: impl IntoIterator<Item = &'g Run>) -> Vec<Place> {
    runs.into_iter().map(|run| run.at.place.clone()).collect()
}
