//! Keeps the hours in files.

use std::fs;
use std::path::PathBuf;

use crate::hours::HourStore;

/// One file for each name.
pub struct FileStore {
    /// The folder that holds the files.
    pub folder: PathBuf,
}

impl HourStore for FileStore {
    fn read_to_string(&self, name: &str) -> Option<String> {
        fs::read_to_string(self.folder.join(name)).ok()
    }

    fn write(&self, name: &str, text: &str) {
        let _ = fs::write(self.folder.join(name), text);
    }
}

#[cfg(test)]
mod tests;
