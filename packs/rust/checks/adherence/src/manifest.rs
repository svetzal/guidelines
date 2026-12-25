//! What the `Cargo.toml` files of a workspace say.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::LazyLock;

use toml::{Table, Value};

use crate::folder::{self, HERE};
use crate::refusal::Refusal;

/// The tables that a dependency can be in.
const DEPENDENCIES: [&str; 3] = ["dependencies", "dev-dependencies", "build-dependencies"];

static NO_TABLE: LazyLock<Table> = LazyLock::new(Table::new);

/// The `Cargo.toml` of each folder that has one. A folder without one, or with one
/// that is not TOML, has an empty manifest.
#[derive(Default)]
pub struct Manifests(BTreeMap<String, Table>);

impl Manifests {
    /// Add the manifest of a folder, from its text. With a byte order mark in front it
    /// is not TOML, though Cargo would take it.
    pub fn add(&mut self, folder: &str, text: &str) {
        let table = if text.starts_with('\u{feff}') {
            Table::new()
        } else {
            text.parse().unwrap_or_default()
        };
        self.0.insert(folder.to_string(), table);
    }

    /// The manifest of a folder.
    pub fn of<'m>(&'m self, folder: &'m str) -> Manifest<'m> {
        Manifest {
            folder,
            table: self.0.get(folder).unwrap_or(&NO_TABLE),
        }
    }

    /// Does another of these packages depend on this one, for its code, its tests or its
    /// build?
    pub fn is_used_by_another(&self, package: &str, packages: &BTreeSet<&str>) -> bool {
        let Ok(Some(name)) = self.of(package).package_name() else {
            return false;
        };
        packages
            .iter()
            .filter(|other| **other != package)
            .any(|other| self.needs(other, name))
    }

    /// The folder of each manifest that describes a crate.
    pub fn packages(&self) -> impl Iterator<Item = &str> {
        let packages = self
            .0
            .iter()
            .filter(|(_, table)| table.contains_key("package"));
        packages.map(|(folder, _)| folder.as_str())
    }

    /// The real name of each package that a package depends on, of every kind.
    pub fn packages_needed_by<'n>(&'n self, package: &'n str) -> impl Iterator<Item = &'n str> {
        self.of(package)
            .every_dependency()
            .map(move |(_, alias, detail)| self.dependency_name(package, alias, detail))
    }

    /// A key of `[package]`, such as `edition`. An inherited one has its value in the
    /// `[workspace.package]` around it.
    pub fn package_key<'n>(&'n self, package: &'n str, key: &str) -> Option<&'n Value> {
        let own = self.of(package).table.get("package")?.get(key)?;
        if own.get("workspace").is_none() {
            return Some(own);
        }
        self.in_shared_table(package, "package", key)
    }

    /// The entry of `[workspace.dependencies]` that a package inherits.
    pub fn shared_dependency<'n>(&'n self, package: &'n str, alias: &str) -> Option<&'n Value> {
        self.in_shared_table(package, "dependencies", alias)
    }

    fn in_shared_table<'n>(
        &'n self,
        package: &'n str,
        table: &str,
        key: &str,
    ) -> Option<&'n Value> {
        folder::with_parents(package)
            .find_map(|holder| self.0.get(holder)?.get("workspace")?.get(table)?.get(key))
    }

    /// The crates of the workspace in this folder: its own package, the ones it lists, and
    /// those that one of them has as a dependency with a path, as Cargo sees it.
    pub fn in_workspace<'n>(&'n self, listed: &'n [String]) -> Result<Vec<String>, Refusal> {
        let excluded = self.of(HERE).excluded()?;
        let is_excluded = |folder: &str| {
            excluded.iter().any(|outer| {
                let outer = folder::plain(outer);
                folder == outer || folder::within(folder, &outer).is_some()
            })
        };
        let has_package = |folder: &&str| self.of(folder).has_package();
        let start = std::iter::once(HERE).chain(listed.iter().map(String::as_str));
        let mut waiting: Vec<String> = start.filter(has_package).map(str::to_string).collect();
        let mut found = BTreeSet::new();
        while let Some(package) = waiting.pop() {
            for (_, alias, detail) in self.of(&package).every_dependency() {
                let own = detail.get("path").map(|path| (package.as_str(), path));
                let shared = || {
                    let path = self.shared_dependency(&package, alias)?.get("path")?;
                    detail.get("workspace").map(|_| (HERE, path))
                };
                let Some((from, path)) = own.or_else(shared) else {
                    continue;
                };
                let folder = path.as_str().and_then(|path| folder::resolve(from, path));
                waiting.extend(folder.filter(|folder| {
                    !found.contains(folder) && !is_excluded(folder) && self.of(folder).has_package()
                }));
            }
            found.insert(package);
        }
        Ok(found.into_iter().collect())
    }

    fn needs(&self, package: &str, name: &str) -> bool {
        self.of(package)
            .every_dependency()
            .any(|(_, alias, detail)| self.dependency_name(package, alias, detail) == name)
    }

    /// The name of the package behind a dependency. An inherited one can have its real
    /// name in the workspace.
    pub fn dependency_name<'n>(
        &'n self,
        package: &str,
        alias: &'n str,
        detail: &'n Value,
    ) -> &'n str {
        let real_name = |detail: &'n Value| detail.get("package").and_then(Value::as_str);
        let inherited = || {
            detail.get("workspace")?;
            folder::with_parents(package).find_map(|holder| {
                let shared = self.0.get(holder)?.get("workspace")?.get("dependencies")?;
                shared.get(alias)
            })
        };
        real_name(detail)
            .or_else(|| inherited().and_then(real_name))
            .unwrap_or(alias)
    }

    /// The `[lints]` that hold for a package: its own, or those of the workspace around it.
    pub fn lints_in_force<'n>(&'n self, package: &'n str) -> Result<&'n Table, Refusal> {
        let manifest = self.of(package);
        if !manifest.inherits_lints()? {
            return manifest.lints();
        }
        for holder in folder::with_parents(package) {
            let lints = self.of(holder).workspace_lints()?;
            if !lints.is_empty() {
                return Ok(lints);
            }
        }
        Ok(&NO_TABLE)
    }

    /// Does this crate, which the workspace does not list, state its lints?
    ///
    /// It cannot inherit the lints of a workspace it is not in. It can have its own
    /// `[lints]`, or be in a workspace of its own, whose lints it inherits.
    pub fn has_own_lint_policy(&self, package: &str) -> Result<bool, Refusal> {
        Ok(!self.lints_in_force(package)?.is_empty())
    }
}

/// One `Cargo.toml`.
#[derive(Clone, Copy)]
pub struct Manifest<'m> {
    folder: &'m str,
    table: &'m Table,
}

impl<'m> Manifest<'m> {
    /// Does it describe a crate?
    pub fn has_package(&self) -> bool {
        self.table.contains_key("package")
    }

    /// The name of its package.
    pub fn package_name(&self) -> Result<Option<&'m str>, Refusal> {
        let package = self.section("package", "package must be a table")?;
        Ok(package.get("name").and_then(Value::as_str))
    }

    /// Does it have a `[[bin]]`?
    pub fn declares_a_program(&self) -> bool {
        self.table
            .get("bin")
            .is_some_and(|programs| programs.as_array().is_none_or(|list| !list.is_empty()))
    }

    /// The file that its `[lib]` says the library starts in.
    pub fn library_path(&self) -> Option<&'m str> {
        self.table.get("lib")?.get("path")?.as_str()
    }

    /// The files that its `[[test]]` entries say a test target starts in.
    pub fn test_paths(&self) -> impl Iterator<Item = &'m str> + use<'m> {
        let targets = self.table.get("test").and_then(Value::as_array);
        targets
            .into_iter()
            .flatten()
            .filter_map(|target| target.get("path")?.as_str())
    }

    /// Every dependency by the table and the name it has here, with those for tests, for a
    /// build script and for one platform.
    pub fn every_dependency(
        &self,
    ) -> impl Iterator<Item = (&'static str, &'m str, &'m Value)> + use<'m> {
        let platforms = self.table.get("target").and_then(Value::as_table);
        let platforms = platforms.into_iter().flat_map(Table::values);
        std::iter::once(self.table)
            .chain(platforms.filter_map(Value::as_table))
            .flat_map(|holder| {
                let table = |kind| Some((kind, holder.get(kind)?.as_table()?));
                DEPENDENCIES.into_iter().filter_map(table)
            })
            .flat_map(|(kind, table)| {
                let entry = move |(name, detail): (&'m String, _)| (kind, name.as_str(), detail);
                table.iter().map(entry)
            })
    }

    /// The dependencies of its code that it has on every platform, by the name they have here.
    pub fn dependencies_on_every_platform(
        &self,
    ) -> impl Iterator<Item = (&'m str, &'m Value)> + use<'m> {
        let table = self.table.get("dependencies").and_then(Value::as_table);
        let entries = table.into_iter().flatten();
        entries.map(|(name, detail)| (name.as_str(), detail))
    }

    /// Does it depend on a package that is not in a folder beside it?
    pub fn has_external_dependencies(&self, manifests: &Manifests) -> bool {
        self.every_dependency().any(|(_, alias, detail)| {
            let detail = match detail.get("workspace") {
                Some(_) => manifests
                    .shared_dependency(self.folder, alias)
                    .unwrap_or(detail),
                None => detail,
            };
            detail.get("path").is_none()
        })
    }

    /// Its `[features]`, with what each one switches on.
    pub fn features(&self) -> impl Iterator<Item = (&'m str, Vec<&'m str>)> + use<'m> {
        let table = self.table.get("features").and_then(Value::as_table);
        table.into_iter().flatten().map(|(name, needs)| {
            let needs = needs.as_array().into_iter().flatten();
            (name.as_str(), needs.filter_map(Value::as_str).collect())
        })
    }

    /// The `resolver` of its `[workspace]`.
    pub fn resolver(&self) -> Option<&'m str> {
        self.table.get("workspace")?.get("resolver")?.as_str()
    }

    /// The names of the packages it depends on, whatever it calls them.
    pub fn depends_on(&self) -> Result<Vec<&'m str>, Refusal> {
        let renamed = |detail: &'m Value| {
            detail
                .get("package")
                .and_then(Value::as_str)
                .filter(|name| !name.is_empty())
        };
        Ok(self
            .dependencies()?
            .iter()
            .map(|(name, detail)| renamed(detail).unwrap_or(name))
            .collect())
    }

    /// Does it have a dependency that it calls by this name?
    pub fn names_dependency(&self, name: &str) -> Result<bool, Refusal> {
        Ok(self.dependencies()?.contains_key(name))
    }

    /// Its `[lints]`.
    pub fn lints(&self) -> Result<&'m Table, Refusal> {
        self.section("lints", "lints must be a table")
    }

    /// Does it take its lints from its workspace?
    pub fn inherits_lints(&self) -> Result<bool, Refusal> {
        Ok(self.lints()?.get("workspace") == Some(&Value::Boolean(true)))
    }

    /// Its `[workspace.lints]`.
    pub fn workspace_lints(&self) -> Result<&'m Table, Refusal> {
        self.table_in(
            self.workspace()?,
            "lints",
            "workspace.lints must be a table",
        )
    }

    /// The patterns in `members` of its `[workspace]`.
    pub fn members(&self) -> Result<Vec<&'m str>, Refusal> {
        self.names_in_workspace("members", "workspace.members must be a list of folders")
    }

    /// The folders in `exclude` of its `[workspace]`.
    pub fn excluded(&self) -> Result<Vec<&'m str>, Refusal> {
        self.names_in_workspace("exclude", "workspace.exclude must be a list of folders")
    }

    fn workspace(&self) -> Result<&'m Table, Refusal> {
        self.section("workspace", "workspace must be a table")
    }

    fn dependencies(&self) -> Result<&'m Table, Refusal> {
        self.section("dependencies", "dependencies must be a table")
    }

    fn section(&self, key: &str, fault: &'static str) -> Result<&'m Table, Refusal> {
        self.table_in(self.table, key, fault)
    }

    fn table_in(
        &self,
        holder: &'m Table,
        key: &str,
        fault: &'static str,
    ) -> Result<&'m Table, Refusal> {
        match holder.get(key) {
            None => Ok(&NO_TABLE),
            Some(Value::Table(table)) => Ok(table),
            Some(_) => Err(self.fault(fault)),
        }
    }

    fn names_in_workspace(&self, key: &str, fault: &'static str) -> Result<Vec<&'m str>, Refusal> {
        let Some(list) = self.workspace()?.get(key) else {
            return Ok(Vec::new());
        };
        list.as_array()
            .and_then(|names| names.iter().map(Value::as_str).collect())
            .ok_or_else(|| self.fault(fault))
    }

    fn fault(&self, fault: &'static str) -> Refusal {
        Refusal::Manifest {
            folder: self.folder.to_string(),
            fault,
        }
    }
}

/// Which packages are part of a program, given each package and whether its own
/// files or its manifest build one.
///
/// A library of the workspace that a program depends on, directly or through another
/// one, is part of the program too.
pub fn packages_of_programs(
    manifests: &Manifests,
    packages: &[(&str, bool)],
) -> Result<BTreeSet<String>, Refusal> {
    let mut by_name = BTreeMap::new();
    for (package, _) in packages {
        if let Some(name) = manifests.of(package).package_name()? {
            by_name.insert(name, *package);
        }
    }
    let mut waiting: Vec<&str> = packages
        .iter()
        .filter(|(package, builds)| *builds || manifests.of(package).declares_a_program())
        .map(|(package, _)| *package)
        .collect();
    let mut found = BTreeSet::new();
    while let Some(package) = waiting.pop() {
        if found.insert(package.to_string()) {
            let needed = manifests.of(package).depends_on()?;
            waiting.extend(needed.iter().filter_map(|name| by_name.get(name).copied()));
        }
    }
    Ok(found)
}

#[cfg(test)]
mod tests {
    use std::collections::BTreeSet;

    use super::{Manifests, packages_of_programs};
    use crate::refusal::Refusal;

    fn manifests(texts: &[(&str, &str)]) -> Manifests {
        let mut manifests = Manifests::default();
        for (folder, text) in texts {
            manifests.add(folder, text);
        }
        manifests
    }

    #[test]
    fn a_library_that_a_program_uses_is_part_of_it() {
        let manifests = manifests(&[
            (
                "app",
                "[package]\nname = \"app\"\n[dependencies]\nshort = { package = \"core-lib\" }",
            ),
            (
                "core",
                "[package]\nname = \"core-lib\"\n[dependencies]\ndeep = \"1\"\nserde = \"1\"",
            ),
            (
                "deep",
                "[package]\nname = \"deep\"\n[dependencies]\ncore-lib = \"1\"",
            ),
            ("other", "[package]\nname = \"other\""),
            ("tool", "[package]\nname = \"tool\"\n[[bin]]\nname = \"t\""),
        ]);
        let packages = [
            ("app", true),
            ("core", false),
            ("deep", false),
            ("other", false),
            ("tool", false),
        ];
        let found = packages_of_programs(&manifests, &packages).unwrap();
        assert_eq!(Vec::from_iter(found), ["app", "core", "deep", "tool"]);
    }

    #[test]
    fn a_package_is_used_by_another_in_any_kind_of_dependency() {
        let is_used = |dependency: &str| {
            let user = format!("[package]\nname = \"user\"\n{dependency}");
            let manifests = manifests(&[
                (
                    ".",
                    "[workspace.dependencies]\nshared = { package = \"core-lib\", path = \"core\" }",
                ),
                ("core", "[package]\nname = \"core-lib\""),
                ("user", &user),
            ]);
            manifests.is_used_by_another("core", &BTreeSet::from(["core", "user"]))
        };
        for dependency in [
            "[dependencies]\ncore-lib = \"1\"",
            "[dependencies]\nc = { package = \"core-lib\" }",
            "[dependencies]\nshared.workspace = true",
            "[dev-dependencies]\ncore-lib = \"1\"",
            "[build-dependencies]\ncore-lib = \"1\"",
            "[target.'cfg(unix)'.dependencies]\ncore-lib = \"1\"",
        ] {
            assert!(is_used(dependency), "{dependency}");
        }
        for dependency in [
            "",
            "[dependencies]\nother = \"1\"",
            "[dependencies]\nshared = \"1\"",
        ] {
            assert!(!is_used(dependency), "{dependency}");
        }
    }

    #[test]
    fn a_package_that_names_itself_is_not_used_by_another() {
        let text = "[package]\nname = \"core\"\n[dev-dependencies]\ncore = { path = \".\" }";
        let manifests = manifests(&[("core", text)]);
        assert!(!manifests.is_used_by_another("core", &BTreeSet::from(["core"])));
    }

    #[test]
    fn a_crate_outside_the_workspace_states_lints_of_its_own() {
        let manifests = manifests(&[
            (".", "[lints.clippy]\nall = \"deny\""),
            ("own", "[lints.rust]\nunused = \"deny\""),
            ("none", ""),
            ("inherits/nothing", "[lints]\nworkspace = true"),
            ("group", "[workspace.lints.rust]\nunused = \"deny\""),
            ("group/one", "[lints]\nworkspace = true"),
        ]);
        let states = |folder| manifests.has_own_lint_policy(folder).unwrap();
        assert!(states("own"));
        assert!(!states("none"));
        assert!(!states("inherits/nothing"));
        assert!(states("group/one"));
    }

    #[test]
    fn text_that_is_not_toml_is_an_empty_manifest() {
        let manifests = manifests(&[
            ("broken", "[package"),
            ("marked", "\u{feff}[package]"),
            ("fine", "[package]"),
        ]);
        assert!(!manifests.of("broken").has_package());
        assert!(!manifests.of("marked").has_package());
        assert!(manifests.of("fine").has_package());
        assert!(!manifests.of("absent").has_package());
    }

    #[test]
    fn a_key_of_the_wrong_kind_is_refused() {
        let manifests = manifests(&[("odd", "workspace = 1\nlints = []")]);
        let fault = |fault| {
            Err(Refusal::Manifest {
                folder: "odd".to_string(),
                fault,
            })
        };
        assert_eq!(manifests.of("odd").lints(), fault("lints must be a table"));
        assert_eq!(
            manifests.of("odd").workspace_lints(),
            fault("workspace must be a table")
        );
    }
}
