//! Workspaces made of text, for the tests of the crate.

use std::collections::BTreeMap;
use std::io;
use std::path::{Path, PathBuf};

use crate::module::Module;
use crate::refusal::Refusal;
use crate::tree::{Entry, EntryKind, SourceTree};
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
