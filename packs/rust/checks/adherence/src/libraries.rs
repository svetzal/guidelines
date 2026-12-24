//! The libraries of a workspace.

use std::collections::BTreeSet;

use crate::folder;
use crate::module::Module;
use crate::workspace::Workspace;

/// The library of one package.
#[derive(Clone, Copy)]
pub struct Library<'w> {
    /// The folder of its package.
    pub package: &'w str,
    /// The file it starts in.
    pub root: &'w Module,
    /// Does its package build a program too, and does no other package here depend on it?
    /// Then the library can be there for the program alone.
    pub is_beside_a_program: bool,
}

/// Each library that ships, in the order of the folders.
pub fn libraries(workspace: &Workspace) -> Vec<Library<'_>> {
    let modules = workspace.modules.iter();
    let packages: BTreeSet<&str> = modules.map(|module| module.package.as_str()).collect();
    let library = |package: &&'_ str| {
        let manifest = workspace.manifests.of(package);
        let root = folder::plain(manifest.library_path().unwrap_or("src/lib.rs"));
        let mut files = workspace
            .production()
            .filter(|module| module.package == *package);
        let root = files
            .clone()
            .find(|module| module.path_in_package == root)?;
        let has_a_program =
            manifest.declares_a_program() || files.any(Module::is_part_of_a_program);
        Some(Library {
            package: root.package.as_str(),
            root,
            is_beside_a_program: has_a_program
                && !workspace.manifests.is_used_by_another(package, &packages),
        })
    };
    packages.iter().filter_map(library).collect()
}
