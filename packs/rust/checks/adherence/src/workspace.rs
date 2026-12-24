//! The crates of a finished project, with the facts of each file.

use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;

use crate::crates::{below, crate_folders, manifest_text, members, Listing};
use crate::facts::{file_facts, resolve, FileFacts, Files, Modules, Visibility};
use crate::folder::{self, HERE};
use crate::manifest::Manifests;
use crate::module::{Module, Unread};
use crate::refusal::Refusal;
use crate::tree::SourceTree;
use crate::verdict::Place;

/// The crates of a finished project, with the facts of each file.
///
/// Test scope is not a matter of folders in Rust: `#[cfg(test)]` puts unit tests
/// inside the file they exercise. So a check asks each item for its own scope.
pub struct Workspace {
    /// The files under the `src`, `tests` and `benches` of each crate.
    pub modules: Vec<Module>,
    /// What each `Cargo.toml` says.
    pub manifests: Manifests,
    /// The folders of the crates that the workspace lists, in order.
    pub members: Vec<String>,
    /// The folders of all its crates, as Cargo sees it. The one in the folder of the
    /// workspace itself is among them, and those that only a path leads to.
    in_workspace: Vec<String>,
}

impl Workspace {
    /// Read the project in this folder.
    pub fn read(tree: &dyn SourceTree, root: &Path) -> Result<Self, Refusal> {
        let listing = Listing::of(tree, root);
        let mut sources = Sources::read(tree, root, &listing)?;

        let mut manifests = Manifests::default();
        let mut listed = BTreeSet::new();
        if let Some(text) = manifest_text(tree, root, HERE)? {
            manifests.add(HERE, &text);
        }
        for (member, text) in members(tree, root, manifests.of(HERE))? {
            manifests.add(&member, &text);
            listed.insert(member);
        }
        for folder in &listing.candidates {
            if let Some(text) = manifest_text(tree, root, folder)? {
                manifests.add(folder, &text);
            }
        }

        let crates = crate_folders(&listing.candidates, &listed, &manifests);
        let modules = listing
            .sources
            .into_iter()
            .filter_map(|path| {
                let (package, path_in_package) = place(&crates, &path)?;
                Some(Module {
                    facts: sources.facts(&path),
                    unread: sources.unread.remove(&path),
                    source: sources.text(&path),
                    path,
                    package,
                    path_in_package,
                })
            })
            .collect();
        let mut members = Vec::from_iter(listed);
        members.sort_by(|one, other| one.split('/').cmp(other.split('/')));
        let mut in_workspace = manifests.in_workspace(&members)?;
        if in_workspace.is_empty() {
            // Without a `Cargo.toml` for all of it, each crate stands by itself.
            in_workspace = manifests.packages().map(str::to_string).collect();
        }
        Ok(Self {
            modules,
            manifests,
            members,
            in_workspace,
        })
    }

    /// The folder of each crate of the workspace. A crate that is only in a folder below it
    /// is not one of them.
    pub fn packages(&self) -> impl Iterator<Item = &str> {
        self.in_workspace.iter().map(String::as_str)
    }

    /// The edition of a crate. Cargo takes the first one when the crate names none.
    pub fn edition<'w>(&'w self, package: &'w str) -> &'w str {
        let named = self.manifests.package_key(package, "edition");
        named.and_then(toml::Value::as_str).unwrap_or("2015")
    }

    /// The files that ship.
    pub fn production(&self) -> impl Iterator<Item = &Module> + Clone {
        self.modules.iter().filter(|module| module.is_production())
    }

    /// The files that cannot be parsed, with the reason for each.
    ///
    /// When that is all of them there is nothing to judge.
    pub fn unread(&self) -> Result<Vec<(Place, &str)>, Refusal> {
        let unread: Vec<_> = self
            .modules
            .iter()
            .filter_map(|module| {
                let Unread { line, fault } = module.unread.as_ref()?;
                Some((module.at(*line), fault.as_str()))
            })
            .collect();
        if !unread.is_empty() && unread.len() == self.modules.len() {
            return Err(Refusal::NothingParses(unread.len()));
        }
        Ok(unread)
    }
}

/// The public items of every Rust source below a folder, as `path::name`.
///
/// A skeleton that a benchmark hands out has had its documentation taken off. A check
/// that knows what was in it can judge the new work only.
pub fn public_items(tree: &dyn SourceTree, root: &Path) -> Result<BTreeSet<String>, Refusal> {
    let listing = Listing::of(tree, root);
    let sources = Sources::read(tree, root, &listing)?;
    let labels = listing.sources.iter().flat_map(|path| {
        let public = sources
            .facts(path)
            .items
            .into_iter()
            .filter(|item| item.visibility == Visibility::Public);
        public.map(move |item| format!("{path}::{}", item.name))
    });
    Ok(labels.collect())
}

/// The innermost crate that a file is in, and the path of the file in it. `None` when
/// it is in no crate, or in a part of one that the checks do not read.
fn place(crates: &[String], path: &str) -> Option<(String, String)> {
    let (package, inner) = crates
        .iter()
        .rev()
        .find_map(|package| Some((package, folder::within(path, package)?)))?;
    let (first, _) = inner.split_once('/')?;
    matches!(first, "src" | "tests" | "benches").then(|| (package.clone(), inner.to_string()))
}

/// The text of each source, and the syntax tree of each one that parses.
struct Sources {
    texts: BTreeMap<String, String>,
    parsed: Files,
    unread: BTreeMap<String, Unread>,
    modules: Modules,
}

impl Sources {
    fn read(tree: &dyn SourceTree, root: &Path, listing: &Listing) -> Result<Self, Refusal> {
        let mut texts = BTreeMap::new();
        let mut parsed = Files::new();
        let mut unread = BTreeMap::new();
        for path in &listing.sources {
            let place = below(root, path);
            let bytes = tree.read(&place).map_err(|fault| {
                Refusal::Unreadable(place.display().to_string(), fault.to_string())
            })?;
            let bytes = bytes.unwrap_or_default();
            match parse(&bytes) {
                Ok(file) => {
                    parsed.insert(path.clone(), file);
                }
                Err(fault) => {
                    unread.insert(path.clone(), fault);
                }
            }
            texts.insert(path.clone(), with_plain_line_ends(&bytes));
        }
        let crates = listing
            .with_manifest
            .iter()
            // The module rules know the workspace itself by an empty path.
            .map(|folder| if folder == HERE { "" } else { folder }.to_string())
            .collect();
        let modules = resolve(&parsed, &crates);
        Ok(Self {
            texts,
            parsed,
            unread,
            modules,
        })
    }

    /// The facts of one file. There are none when it does not parse.
    fn facts(&self, path: &str) -> FileFacts {
        self.parsed
            .get(path)
            .map(|file| file_facts(path, file, &self.modules))
            .unwrap_or_default()
    }

    /// The text of one file, which nothing asks for a second time.
    fn text(&mut self, path: &str) -> String {
        self.texts.remove(path).unwrap_or_default()
    }
}

fn parse(text: &[u8]) -> Result<syn::File, Unread> {
    let code = std::str::from_utf8(text).map_err(|_| Unread {
        line: 0,
        fault: "it is not UTF-8".to_string(),
    })?;
    syn::parse_file(code).map_err(|fault| Unread {
        line: fault.span().start().line,
        fault: fault.to_string(),
    })
}

fn with_plain_line_ends(text: &[u8]) -> String {
    String::from_utf8_lossy(text)
        .replace("\r\n", "\n")
        .replace('\r', "\n")
}

#[cfg(test)]
mod tests {
    use std::path::Path;

    use super::public_items;
    use crate::refusal::Refusal;
    use crate::testing::{krate, read, Written, ROOT};

    #[test]
    fn a_file_belongs_to_the_innermost_crate_it_is_in() {
        let crate_manifest = "[package]\nname = \"x\"";
        let workspace = read(&[
            ("Cargo.toml", crate_manifest),
            ("src/lib.rs", ""),
            ("examples/tour.rs", ""),
            ("build.rs", ""),
            ("tool/Cargo.toml", crate_manifest),
            ("tool/src/main.rs", ""),
            ("vendor/copied/src/lib.rs", ""),
        ])
        .unwrap();
        let places: Vec<(&str, &str)> = workspace
            .modules
            .iter()
            .map(|module| (&*module.package, &*module.path_in_package))
            .collect();
        assert_eq!(places, [(".", "src/lib.rs"), ("tool", "src/main.rs")]);
    }

    #[test]
    fn a_file_that_does_not_parse_has_no_facts_and_keeps_its_text() {
        let workspace = krate(&[("src/lib.rs", "fn broken( {\r\n}")]);
        assert_eq!(workspace.modules[0].source, "fn broken( {\n}");
        assert!(workspace.modules[0].facts.items.is_empty());
    }

    #[test]
    fn a_file_that_does_not_parse_is_named_with_its_line() {
        let workspace = krate(&[("src/lib.rs", ""), ("src/a.rs", "fn a() {}\nfn broken( {")]);
        let unread = workspace.unread().unwrap();
        let places: Vec<String> = unread.iter().map(|(place, _)| place.label()).collect();
        assert_eq!(places, ["src/a.rs:2"]);
    }

    #[test]
    fn a_workspace_without_a_file_that_parses_is_refused() {
        let workspace = krate(&[("src/lib.rs", "fn broken( {")]);
        assert_eq!(workspace.unread(), Err(Refusal::NothingParses(1)));
        assert_eq!(krate(&[]).unread(), Ok(Vec::new()), "no files is no fault");
    }

    #[test]
    fn a_manifest_with_a_section_of_the_wrong_kind_is_refused() {
        let refusal = read(&[("Cargo.toml", "workspace = 3")]).err();
        assert_eq!(
            refusal,
            Some(Refusal::Manifest {
                folder: ".".to_string(),
                fault: "workspace must be a table",
            })
        );
    }

    #[test]
    fn the_public_items_of_a_folder_need_no_crate() {
        let tree = Written::new(&[("src/a.rs", "pub struct A; struct B; pub(crate) fn c() {}")]);
        let found = public_items(&tree, Path::new(ROOT)).unwrap();
        assert_eq!(Vec::from_iter(found), ["src/a.rs::A"]);
    }
}
