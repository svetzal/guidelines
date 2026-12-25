//! Workspaces made of text, for the tests of the crate.

use std::collections::BTreeMap;
use std::io;
use std::path::{Path, PathBuf};

use crate::checks::prose::Prose;
use crate::gates::Gates;
use crate::module::Module;
use crate::refusal::Refusal;
use crate::repository::Repository;
use crate::tree::{Entry, EntryKind, SourceTree};
use crate::verdict::Place;
use crate::workspace::Workspace;

/// Where the made workspaces are.
pub const ROOT: &str = "/work";

/// Files by their path from the workspace, held in memory.
pub struct Written(BTreeMap<PathBuf, Vec<u8>>);

impl Written {
    pub fn new(files: &[(&str, &str)]) -> Self {
        let place =
            |(path, text): &(&str, &str)| (Path::new(ROOT).join(path), text.as_bytes().to_vec());
        Self(files.iter().map(place).collect())
    }
}

impl SourceTree for Written {
    fn is_folder(&self, path: &Path) -> bool {
        self.0
            .keys()
            .any(|file| file != path && file.starts_with(path))
    }

    fn entries(&self, folder: &Path) -> Vec<Entry> {
        let mut found = BTreeMap::new();
        for file in self.0.keys() {
            let Ok(rest) = file.strip_prefix(folder) else {
                continue;
            };
            let mut parts = rest.components();
            if let Some(first) = parts.next() {
                let kind = if parts.next().is_some() {
                    EntryKind::Folder
                } else {
                    EntryKind::File
                };
                found.insert(first.as_os_str().to_string_lossy().to_string(), kind);
            }
        }
        found
            .into_iter()
            .map(|(name, kind)| Entry { name, kind })
            .collect()
    }

    fn read(&self, path: &Path) -> io::Result<Option<Vec<u8>>> {
        Ok(self.0.get(path).cloned())
    }
}

pub fn read(files: &[(&str, &str)]) -> Result<Workspace, Refusal> {
    Workspace::read(&Written::new(files), Path::new(ROOT))
}

/// A workspace that is one crate, with these files.
pub fn krate(files: &[(&str, &str)]) -> Workspace {
    let manifest = ("Cargo.toml", "[package]\nname = \"subject\"");
    read(&[&[manifest], files].concat()).unwrap()
}

/// The one module of a crate that has only this file.
pub fn module(path: &str, source: &str) -> Module {
    krate(&[(path, source)]).modules.remove(0)
}

/// A workspace that has only this `Cargo.toml`.
pub fn workspace_of(manifest: &str) -> Workspace {
    read(&[("Cargo.toml", manifest)]).unwrap()
}

/// The gates of a project whose gate list has these commands.
pub fn gates(commands: &[&str]) -> Gates {
    let gate = |command: &&str| serde_json::json!({"command": command});
    let gates: Vec<serde_json::Value> = commands.iter().map(gate).collect();
    let list = serde_json::json!({"gates": gates}).to_string();
    gates_in(&[(".hone-gates.json", &list)])
}

/// The gates of a project with one workflow of one job. `on` is the top of the workflow.
pub fn gated(on: &str, steps: &str) -> Gates {
    gates_in(&[(".github/workflows/ci.yml", &workflow(on, steps))])
}

/// A workflow of one job. `on` is its top.
pub fn workflow(on: &str, steps: &str) -> String {
    let steps: Vec<String> = steps.lines().map(|line| format!("      {line}")).collect();
    let steps = steps.join("\n");
    format!("{on}\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n{steps}\n")
}

/// The files of a project with this text, unless it is empty.
pub fn written_about(text: &str) -> Vec<Prose> {
    let prose = Prose {
        place: Place::file("README.md"),
        text: text.to_lowercase(),
        is_gate: false,
    };
    Vec::from_iter((!text.is_empty()).then_some(prose))
}

/// The gates that these files of a project have.
pub fn gates_in(files: &[(&str, &str)]) -> Gates {
    let tree = Written::new(files);
    let workspace = Workspace::read(&tree, Path::new(ROOT)).unwrap();
    let repository = Repository::around(&tree, Path::new(ROOT));
    Gates::read(&repository, &workspace).unwrap()
}
