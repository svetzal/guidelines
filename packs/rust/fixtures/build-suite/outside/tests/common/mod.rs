//! What the tests share.

use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

/// Making one reaches nothing. Its methods do.
pub struct Shelf {
    folder: PathBuf,
}

impl Shelf {
    pub fn named(name: &str) -> Self {
        Self {
            folder: std::env::temp_dir().join(name),
        }
    }

    pub fn write(&self, text: &str) -> PathBuf {
        make(&self.folder);
        self.folder.join(text)
    }
}

pub fn shelf() -> Shelf {
    Shelf::named("shelf")
}

/// The two call each other until the folder is there.
fn make(folder: &Path) {
    if !folder.is_dir() {
        make_in(folder);
    }
}

fn make_in(folder: &Path) {
    let _ = fs::create_dir(folder);
    make(folder);
}

pub fn list(folder: &str) -> bool {
    Command::new("ls").arg(folder).status().is_ok()
}
