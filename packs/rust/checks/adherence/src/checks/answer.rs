//! Puts together the answer of a check that looks at files and gates.

use serde_json::Value;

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
            None => self.fault(format!("no gate runs {what}"), gates.places()),
        }
        false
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
        let (texts, locations): (Vec<String>, Vec<Vec<Place>>) = self.faults.into_iter().unzip();
        if !texts.is_empty() {
            let mut unique: Vec<Place> = Vec::new();
            for place in locations.into_iter().flatten() {
                if !unique.contains(&place) {
                    unique.push(place);
                }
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
