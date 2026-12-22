//! The files a check may look at, behind a trait so that the rest needs no disk.

use std::fs;
use std::io;
use std::path::Path;

/// One name in a folder.
pub struct Entry {
    /// The name, without the folder.
    pub name: String,
    /// What it is the name of.
    pub kind: EntryKind,
}

/// What a name in a folder is the name of.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum EntryKind {
    /// A folder.
    Folder,
    /// A symbolic link to a folder.
    LinkToFolder,
    /// Anything else.
    File,
}

/// Reads folders and files, and changes nothing.
pub trait SourceTree {
    /// Is there a folder at this path?
    fn is_folder(&self, path: &Path) -> bool;

    /// What is in a folder, in any order. Nothing when it cannot be listed.
    fn entries(&self, folder: &Path) -> Vec<Entry>;

    /// The content of the file at this path, or `None` when no file is there.
    fn read(&self, path: &Path) -> io::Result<Option<Vec<u8>>>;
}

/// The disk of the machine.
pub struct Disk;

impl SourceTree for Disk {
    fn is_folder(&self, path: &Path) -> bool {
        path.is_dir()
    }

    fn entries(&self, folder: &Path) -> Vec<Entry> {
        let Ok(found) = fs::read_dir(folder) else {
            return Vec::new();
        };
        found
            .flatten()
            .map(|entry| Entry {
                name: entry.file_name().to_string_lossy().to_string(),
                kind: kind_of(&entry),
            })
            .collect()
    }

    fn read(&self, path: &Path) -> io::Result<Option<Vec<u8>>> {
        if path.is_file() {
            fs::read(path).map(Some)
        } else {
            Ok(None)
        }
    }
}

fn kind_of(entry: &fs::DirEntry) -> EntryKind {
    match entry.file_type() {
        Ok(kind) if kind.is_dir() => EntryKind::Folder,
        Ok(kind) if kind.is_symlink() && entry.path().is_dir() => EntryKind::LinkToFolder,
        _ => EntryKind::File,
    }
}
