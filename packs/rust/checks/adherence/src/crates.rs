//! Which folders of a workspace are crates of the project, and which files are read.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

use glob::Pattern;

use crate::folder::{self, HERE};
use crate::manifest::{Manifest, Manifests};
use crate::refusal::Refusal;
use crate::tree::{EntryKind, SourceTree};

/// Code that is not the project's own, or is there to be read by its tests.
const NOT_THE_PROJECTS_OWN: [&str; 8] = [
    "_build",
    "deps",
    "fixtures",
    "node_modules",
    "target",
    "testdata",
    "third_party",
    "vendor",
];

/// What is below a folder.
#[derive(Default)]
pub struct Listing {
    /// Every Rust source, in the order of its path.
    pub sources: Vec<String>,
    /// Every folder that has a `Cargo.toml`.
    pub with_manifest: BTreeSet<String>,
    /// The folders among them that can be a crate of the project without being
    /// listed as a member.
    pub candidates: BTreeSet<String>,
}

impl Listing {
    /// List everything below a folder but `target` and `.git`.
    pub fn of(tree: &dyn SourceTree, root: &Path) -> Self {
        let mut listing = Self::default();
        listing.add(tree, root, HERE, true);
        listing
            .sources
            .sort_by(|one, other| one.split('/').cmp(other.split('/')));
        listing
    }

    fn add(&mut self, tree: &dyn SourceTree, root: &Path, folder: &str, is_own: bool) {
        for entry in tree.entries(&below(root, folder)) {
            let path = folder::join(folder, &entry.name);
            match entry.kind {
                EntryKind::File if entry.name == "Cargo.toml" => {
                    self.with_manifest.insert(folder.to_string());
                    if is_own {
                        self.candidates.insert(folder.to_string());
                    }
                }
                EntryKind::File => {
                    if Path::new(&entry.name).extension() == Some("rs".as_ref()) {
                        self.sources.push(path);
                    }
                }
                EntryKind::Folder | EntryKind::LinkToFolder => {
                    if entry.name != "target" && entry.name != ".git" {
                        let is_own = is_own
                            && entry.kind == EntryKind::Folder
                            && is_the_projects_own(&entry.name);
                        self.add(tree, root, &path, is_own);
                    }
                }
            }
        }
    }
}

/// The files of the project itself with a name that fits, wherever they are below it.
pub fn own_files(
    tree: &dyn SourceTree,
    root: &Path,
    fits: impl Fn(&str) -> bool,
) -> BTreeSet<String> {
    let mut found = BTreeSet::new();
    let mut waiting = vec![HERE.to_string()];
    while let Some(folder) = waiting.pop() {
        for entry in tree.entries(&below(root, &folder)) {
            let path = folder::join(&folder, &entry.name);
            match entry.kind {
                EntryKind::File if fits(&entry.name) => {
                    found.insert(path);
                }
                EntryKind::Folder if is_the_projects_own(&entry.name) => waiting.push(path),
                EntryKind::File | EntryKind::Folder | EntryKind::LinkToFolder => {}
            }
        }
    }
    found
}

/// Does a folder with this name hold code that is not the project's own?
pub fn is_code_of_others(folder: &str) -> bool {
    NOT_THE_PROJECTS_OWN.contains(&folder)
}

fn is_the_projects_own(folder: &str) -> bool {
    !folder.starts_with('.') && !is_code_of_others(folder)
}

/// The path of a folder or a file of the workspace.
pub fn below(root: &Path, path: &str) -> PathBuf {
    if path == HERE {
        root.to_path_buf()
    } else {
        root.join(path)
    }
}

/// The text of a `Cargo.toml`, or `None` when the folder has none.
pub fn manifest_text(
    tree: &dyn SourceTree,
    root: &Path,
    folder: &str,
) -> Result<Option<String>, Refusal> {
    let path = below(root, &folder::join(folder, "Cargo.toml"));
    let unreadable = |fault: String| Refusal::Unreadable(path.display().to_string(), fault);
    let Some(text) = tree
        .read(&path)
        .map_err(|fault| unreadable(fault.to_string()))?
    else {
        return Ok(None);
    };
    String::from_utf8(text)
        .map(Some)
        .map_err(|_| unreadable("it is not UTF-8".to_string()))
}

/// The folders of the crates that a workspace lists as members, each with the text of
/// its `Cargo.toml`.
///
/// As in Cargo, `exclude` takes back what a pattern matches, and not a folder that
/// `members` names in full.
pub fn members(
    tree: &dyn SourceTree,
    root: &Path,
    manifest: Manifest<'_>,
) -> Result<BTreeMap<String, String>, Refusal> {
    let excluded: Vec<String> = manifest
        .excluded()?
        .into_iter()
        .map(folder::plain)
        .collect();
    let is_excluded = |found: &String| {
        excluded
            .iter()
            .any(|outer| found == outer || folder::within(found, outer).is_some())
    };
    let mut found = BTreeSet::new();
    for pattern in manifest.members()? {
        let pattern = from_root(root, pattern)?;
        let named = folder::plain(pattern);
        if tree.is_folder(&below(root, &named)) {
            found.insert(named);
        } else {
            let matching = matching(tree, root, pattern)?;
            found.extend(matching.into_iter().filter(|folder| !is_excluded(folder)));
        }
    }
    let mut members = BTreeMap::new();
    for folder in found {
        if let Some(text) = manifest_text(tree, root, &folder)? {
            members.insert(folder, text);
        }
    }
    Ok(members)
}

/// The pattern as seen from the workspace, when it is written from the root of the disk.
fn from_root<'p>(root: &Path, pattern: &'p str) -> Result<&'p str, Refusal> {
    let path = Path::new(pattern);
    if !path.is_absolute() {
        return Ok(pattern);
    }
    path.strip_prefix(root)
        .ok()
        .and_then(Path::to_str)
        .ok_or_else(|| Refusal::Manifest {
            folder: HERE.to_string(),
            fault: "workspace.members has a path that is not in the workspace",
        })
}

/// The folders that a pattern such as `crates/*` matches.
fn matching(tree: &dyn SourceTree, root: &Path, pattern: &str) -> Result<Vec<String>, Refusal> {
    let mut found = vec![HERE.to_string()];
    for part in folder::parts(pattern) {
        if part == "**" {
            found = found
                .iter()
                .flat_map(|folder| with_everything_below(tree, root, folder))
                .collect();
        } else if part.contains(['*', '?', '[']) {
            let part = Pattern::new(part).map_err(|_| Refusal::Manifest {
                folder: HERE.to_string(),
                fault: "a pattern in workspace.members cannot be read",
            })?;
            found = found
                .iter()
                .flat_map(|folder| {
                    folders_in(tree, root, folder)
                        .into_iter()
                        .filter(|(name, _)| part.matches(name))
                        .map(|(name, _)| folder::join(folder, &name))
                        .collect::<Vec<_>>()
                })
                .collect();
        } else {
            found = found
                .iter()
                .map(|folder| folder::join(folder, part))
                .collect();
        }
    }
    Ok(found)
}

fn with_everything_below(tree: &dyn SourceTree, root: &Path, folder: &str) -> Vec<String> {
    let mut found = vec![folder.to_string()];
    let mut next = 0;
    while let Some(outer) = found.get(next).cloned() {
        found.extend(
            folders_in(tree, root, &outer)
                .into_iter()
                .filter(|(_, kind)| *kind == EntryKind::Folder)
                .map(|(name, _)| folder::join(&outer, &name)),
        );
        next += 1;
    }
    found
}

fn folders_in(tree: &dyn SourceTree, root: &Path, folder: &str) -> Vec<(String, EntryKind)> {
    tree.entries(&below(root, folder))
        .into_iter()
        .filter(|entry| entry.kind != EntryKind::File)
        .map(|entry| (entry.name, entry.kind))
        .collect()
}

/// Every crate of the project, as folders, with each outer one before the ones in it.
///
/// A crate does not have to be a member of the workspace. One that the workspace does
/// list is the project's own wherever it is. A crate under the `tests/` or `benches/`
/// of another crate is part of that crate's tests, and one under its `examples/` is an
/// example, unless the workspace lists it.
pub fn crate_folders(
    candidates: &BTreeSet<String>,
    members: &BTreeSet<String>,
    manifests: &Manifests,
) -> Vec<String> {
    let mut found: Vec<&String> = candidates
        .iter()
        .filter(|folder| manifests.of(folder).has_package())
        .chain(members)
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    found.sort_by_key(|folder| (folder::depth(folder), folder.split('/').collect::<Vec<_>>()));

    let mut crates: Vec<String> = Vec::new();
    for folder in found {
        let lent: &[&str] = if members.contains(folder) {
            &["tests", "benches"]
        } else {
            &["tests", "benches", "examples"]
        };
        let is_part_of_another = crates.iter().any(|outer| {
            folder::within(folder, outer)
                .and_then(|inner| inner.split('/').next())
                .is_some_and(|first| lent.contains(&first))
        });
        if !is_part_of_another {
            crates.push(folder.clone());
        }
    }
    crates
}

#[cfg(test)]
mod tests {
    use std::collections::BTreeSet;
    use std::path::Path;

    use super::{crate_folders, members, Listing};
    use crate::manifest::Manifests;
    use crate::refusal::Refusal;
    use crate::testing::{Written, ROOT};

    const CRATE: &str = "[package]";

    fn found(root_manifest: &str, folders: &[&str]) -> (Vec<String>, Vec<String>) {
        let mut files = vec![("Cargo.toml".to_string(), root_manifest)];
        files.extend(
            folders
                .iter()
                .map(|folder| (format!("{folder}/Cargo.toml"), CRATE)),
        );
        let files: Vec<(&str, &str)> = files.iter().map(|(path, text)| (&**path, *text)).collect();
        let tree = Written::new(&files);
        let mut manifests = Manifests::default();
        manifests.add(".", root_manifest);
        for folder in folders {
            manifests.add(folder, CRATE);
        }
        let root = Path::new(ROOT);
        let members = members(&tree, root, manifests.of(".")).unwrap();
        let members: BTreeSet<String> = members.into_keys().collect();
        let listing = Listing::of(&tree, root);
        let crates = crate_folders(&listing.candidates, &members, &manifests);
        (Vec::from_iter(members), crates)
    }

    #[test]
    fn a_pattern_lists_folders_and_exclude_takes_some_back() {
        let (members, _) = found(
            "[workspace]\nmembers = [\"./crates/*\", \"tools/x-?\", \"old/kept\"]\n\
             exclude = [\"crates/b\", \"old\"]",
            &[
                "crates/a",
                "crates/b",
                "tools/x-1",
                "tools/x-10",
                "old/kept",
            ],
        );
        assert_eq!(members, ["crates/a", "old/kept", "tools/x-1"]);
    }

    #[test]
    fn a_member_can_be_written_from_the_root_of_the_disk() {
        let (members, _) = found("[workspace]\nmembers = [\"/work/a\"]", &["a", "b"]);
        assert_eq!(members, ["a"]);

        let tree = Written::new(&[]);
        let mut manifests = Manifests::default();
        manifests.add(".", "[workspace]\nmembers = [\"/elsewhere/a\"]");
        assert_eq!(
            super::members(&tree, Path::new(ROOT), manifests.of(".")),
            Err(Refusal::Manifest {
                folder: ".".to_string(),
                fault: "workspace.members has a path that is not in the workspace",
            })
        );
    }

    #[test]
    fn two_stars_match_at_any_depth() {
        let (members, _) = found(
            "[workspace]\nmembers = [\"crates/**/api\"]",
            &["crates/api", "crates/a/b/api", "crates/a/c"],
        );
        assert_eq!(members, ["crates/a/b/api", "crates/api"]);
    }

    #[test]
    fn a_crate_need_not_be_listed_unless_its_folder_is_not_the_projects() {
        let (_, crates) = found(
            "[package]\n[workspace]\nmembers = [\"vendor/listed\"]",
            &[
                "tool",
                "vendor/listed",
                "vendor/other",
                ".hidden/x",
                "a/target/x",
            ],
        );
        assert_eq!(crates, [".", "tool", "vendor/listed"]);
    }

    #[test]
    fn a_crate_in_the_tests_of_another_is_part_of_it() {
        let (_, crates) = found(
            "[workspace]\nmembers = [\"a/examples/listed\", \"a/tests/listed\"]",
            &[
                "a",
                "a/tests/x",
                "a/examples/x",
                "a/examples/listed",
                "a/tests/listed",
                "tests/y",
            ],
        );
        assert_eq!(crates, ["a", "tests/y", "a/examples/listed"]);
    }
}
