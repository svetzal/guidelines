//! Why a check gives no verdict.

use std::fmt;

/// The reason there is no verdict. Each one is shown to a person as one sentence,
/// on the first line of standard error.
#[derive(Debug, PartialEq, Eq)]
pub enum Refusal {
    /// The arguments are not the ones the protocol has.
    Usage(String),
    /// No check has this intent.
    UnknownIntent(String),
    /// The workspace is not a folder.
    NoWorkspace(String),
    /// The `--config` file, and why it holds no JSON object.
    Config(String, String),
    /// A check needs a setting that the project has not supplied. The sentence says
    /// what the check needs, and names the setting.
    MissingSetting(&'static str),
    /// A setting has a value that the check cannot use, and why.
    BadSetting(&'static str, String),
    /// A file of the project that is there and cannot be read, and why.
    Unreadable(String, String),
    /// None of this many files of the project can be parsed.
    NothingParses(usize),
    /// A part of a `Cargo.toml` is not what Cargo needs it to be.
    Manifest {
        /// The folder of the `Cargo.toml`, relative to the workspace.
        folder: String,
        /// The key, and what it has to be.
        fault: &'static str,
    },
    /// The verdict could not be written.
    Unwritable(String),
    /// The check itself went wrong.
    Stopped(String),
}

const USAGE: &str = "Run it with --workspace <project-folder> and --config <json-file>.";

impl fmt::Display for Refusal {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Usage(fault) => write!(out, "{fault} {USAGE}"),
            Self::UnknownIntent(intent) => write!(out, "No Rust check has the intent {intent}."),
            Self::NoWorkspace(path) => write!(out, "There is no folder {path}."),
            Self::Config(path, fault) => write!(out, "--config {path} {fault}."),
            Self::MissingSetting(sentence) => out.write_str(sentence),
            Self::BadSetting(name, fault) => write!(out, "The setting {name} {fault}."),
            Self::Unreadable(path, fault) => write!(out, "{path} cannot be read: {fault}."),
            Self::NothingParses(files) => {
                write!(out, "None of the {files} Rust file(s) here can be parsed.")
            }
            Self::Manifest { folder, fault } => {
                write!(out, "The Cargo.toml in {folder} has a fault: {fault}.")
            }
            Self::Unwritable(fault) => write!(out, "The verdict cannot be written: {fault}."),
            Self::Stopped(fault) => {
                write!(out, "This check stopped on a fault of its own: {fault}")
            }
        }
    }
}

impl std::error::Error for Refusal {}
