//! What the tests share.

use std::path::PathBuf;

/// A folder on the disk, for the tests that ask for one.
pub struct Shelf {
    folder: PathBuf,
}

impl Shelf {
    pub fn new(name: &str) -> Self {
        let folder = std::env::temp_dir().join(name);
        std::fs::create_dir_all(&folder).unwrap();
        Self { folder }
    }

    pub fn write(&self, text: &str) -> PathBuf {
        let file = self.folder.join("labels.txt");
        std::fs::write(&file, text).unwrap();
        file
    }
}

/// The same method names, and all of it in memory.
#[derive(Default)]
pub struct Held(String);

impl Held {
    pub fn write(&mut self, text: &str) -> &Self {
        self.0.push_str(text);
        self
    }

    pub fn read(&self) -> &str {
        &self.0
    }
}
