//! What the gates of a project run, as far as its files say.
//!
//! Gates are the workflows in `.github/workflows` and the commands in `.hone-gates.json`.
//! A gate can start a recipe of a plain `Makefile` or `justfile`, or an alias of Cargo, and
//! those are followed. Nothing is ever run.
//!
//! A check asks [`Gates::search`] for a command. When it finds none, [`Gates::unseen`]
//! says whether something here cannot be followed. Then the check cannot tell, and must
//! not call the command missing.

mod cargo;
mod read;
mod shell;
mod tasks;
mod workflow;
mod yaml;

use std::collections::{BTreeMap, BTreeSet};

use serde_json::{Value, json};
use toml::Table;

pub use cargo::Cargo;
pub use read::is_dynamic;
pub use shell::Force;

use crate::verdict::Place;

/// What makes a gate run.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum When {
    /// A change to the code, or a proposal of one.
    Change,
    /// A timetable.
    Timetable,
    /// A tag or a release.
    Release,
}

/// Where and when something is run.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Setting {
    /// The line that says it.
    pub place: Place,
    /// What makes it run.
    pub when: When,
    /// What its failure does.
    pub force: Force,
    /// The job that it is in, as an index into [`Gates::jobs`].
    pub job: usize,
}

impl Setting {
    /// Why it may not guard a change, if anything says so.
    pub fn doubt(&self) -> Option<&'static str> {
        match (self.force, self.when) {
            (Force::Doubtful(why) | Force::Passes(why), _) => Some(why),
            (Force::Stops, When::Timetable) => Some("it runs only on a timetable"),
            (Force::Stops, When::Release) => Some("it runs only for a release or a tag"),
            (Force::Stops, When::Change) => None,
        }
    }
}

/// One command that a gate runs.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Run {
    /// The program and its arguments.
    pub words: Vec<String>,
    /// The same, when the program is Cargo.
    pub cargo: Option<Cargo>,
    /// The variables that the gate sets for it.
    pub env: BTreeMap<String, String>,
    /// The toolchain that the command names, or that its job sets above every other
    /// choice.
    pub named_toolchain: Option<String>,
    /// The toolchain that its job installed. A `rust-toolchain.toml` goes over it.
    pub default_toolchain: Option<String>,
    /// The folder that it is about, from the one of the repository. `None` when nobody can
    /// tell.
    pub folder: Option<String>,
    /// The folder that it is started in, from the one of the repository. `None` when nobody
    /// can tell.
    pub started_in: Option<String>,
    /// Where and when.
    pub at: Setting,
}

impl Run {
    /// Is it Cargo with this subcommand?
    pub fn is(&self, subcommand: &str) -> bool {
        self.cargo
            .as_ref()
            .is_some_and(|cargo| cargo.is(subcommand))
    }

    /// The words as one text.
    pub fn text(&self) -> String {
        self.words.join(" ")
    }
}

/// One action that a step uses.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Action {
    /// Its name in lower case, without the version.
    pub name: String,
    /// What the step gives it.
    pub with: BTreeMap<String, String>,
    /// Where and when.
    pub at: Setting,
}

/// One job of a workflow, or one gate of a list.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Job {
    /// Where it starts.
    pub place: Place,
    /// Its name.
    pub name: String,
    /// What it runs on. Nothing for a gate of a list.
    pub runs_on: Option<String>,
}

/// Everything that the gates run.
#[derive(Debug, Default)]
pub struct Gates {
    /// The folder of the project in the repository.
    pub project: String,
    /// Was the whole repository read, up to its `.git`?
    is_all_there_is: bool,
    /// The files that say what runs, from the folder of the repository.
    pub files: Vec<String>,
    /// The commands.
    pub runs: Vec<Run>,
    /// The actions.
    pub actions: Vec<Action>,
    /// The jobs.
    pub jobs: Vec<Job>,
    /// `.cargo/config.toml`.
    pub cargo_config: Table,
    /// What cannot be followed, and the job that it is in.
    closed: Vec<(Setting, String)>,
    /// The files of other systems that run gates.
    elsewhere: Vec<Place>,
    /// Commands about code beside the project, and where each one is.
    beside: BTreeSet<(String, String)>,
}

/// What a search among the commands found.
#[derive(Debug, Default)]
pub struct Search<'g> {
    /// Those that run on a change, and stop it when they fail.
    pub sure: Vec<&'g Run>,
    /// Those that may not, each with the reason.
    pub doubtful: Vec<(&'g Run, &'static str)>,
    /// Those whose failure changes nothing, each with the reason.
    pub passes: Vec<(&'g Run, &'static str)>,
}

impl Search<'_> {
    /// The same, for a command that is as good on a timetable as on a change.
    pub fn on_any_day(mut self) -> Self {
        let (timed, doubtful) = self
            .doubtful
            .into_iter()
            .partition(|(run, _)| run.at.when == When::Timetable && run.at.force == Force::Stops);
        self.doubtful = doubtful;
        self.sure
            .extend(timed.into_iter().map(|(run, _): (_, _)| run));
        self
    }

    /// Does nothing here fit, whatever it stops?
    pub fn is_empty(&self) -> bool {
        self.sure.is_empty() && self.doubtful.is_empty() && self.passes.is_empty()
    }
}

impl Gates {
    /// The commands that fit.
    pub fn search(&self, fits: impl Fn(&Run) -> bool) -> Search<'_> {
        let mut search = Search::default();
        for run in self.runs.iter().filter(|run| fits(run)) {
            match (run.at.force, run.at.doubt()) {
                (Force::Passes(why), _) => search.passes.push((run, why)),
                (_, Some(why)) => search.doubtful.push((run, why)),
                (_, None) => search.sure.push(run),
            }
        }
        search
    }

    /// Why a command that is not seen can still be run, and where that is.
    pub fn unseen(&self) -> Option<(String, Vec<Place>)> {
        if !self.elsewhere.is_empty() {
            let names: Vec<String> = self.elsewhere.iter().map(Place::label).collect();
            return Some((
                format!(
                    "{} can run more, and this check does not read it",
                    names.join(" and ")
                ),
                self.elsewhere.clone(),
            ));
        }
        if self.files.is_empty() && !self.is_all_there_is {
            return Some((
                "this folder has no workflow and no .hone-gates.json, and it has no .git, so its \
                 gates can be somewhere else"
                    .to_string(),
                vec![Place::file("Cargo.toml")],
            ));
        }
        let mut places: Vec<Place> = Vec::new();
        for (at, _) in &self.closed {
            if !places.contains(&at.place) {
                places.push(at.place.clone());
            }
        }
        let first = &self.closed.first()?.1;
        let more = match places.len() {
            1 => String::new(),
            count => format!(" (and {} more like it)", count - 1),
        };
        Some((format!("this check cannot follow {first}{more}"), places))
    }

    /// Does a job have a part that cannot be followed?
    pub fn is_closed(&self, job: usize) -> bool {
        self.closed.iter().any(|(at, _)| at.job == job)
    }

    /// The files as places.
    pub fn places(&self) -> Vec<Place> {
        self.files
            .iter()
            .map(|path| Place::in_repository(path, &self.project, 0))
            .collect()
    }

    /// What was read, for the signals of a check.
    pub fn signals(&self) -> Value {
        json!({
            "files": self.files,
            "commands_of_cargo": self
                .runs
                .iter()
                .filter(|run| run.cargo.is_some())
                .map(|run| {
                    json!({
                        "gate": run.at.place.label(),
                        "command": run.text(),
                        "doubt": run.at.doubt(),
                    })
                })
                .collect::<Vec<_>>(),
            "not_followed": self
                .closed
                .iter()
                .map(|(at, what)| json!({"gate": at.place.label(), "what": what}))
                .collect::<Vec<_>>(),
            "not_read": self.elsewhere.iter().map(Place::label).collect::<Vec<_>>(),
            "about_other_code": self
                .beside
                .iter()
                .map(|(place, command)| json!({"gate": place, "command": command}))
                .collect::<Vec<_>>(),
        })
    }
}
