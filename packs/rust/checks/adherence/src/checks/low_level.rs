//! Which packages have unsafe code, and what kind.

use std::collections::BTreeSet;

use crate::module::Module;
use crate::verdict::Place;
use crate::workspace::Workspace;

/// The unsafe code of one package that ships.
pub struct LowLevel<'w> {
    /// The folder of the package.
    pub package: &'w str,
    /// Each unsafe block, `unsafe fn` and `unsafe impl`, and each function at the border
    /// with another language.
    pub places: Vec<Place>,
    /// Those that Miri can run: there is no native code in the package, and no instruction of
    /// one processor in the file.
    pub for_miri: Vec<Place>,
    /// Does it call code in another language, or offer some of its own?
    pub is_at_a_border: bool,
    /// Does a build script make native code, or read the headers of some?
    pub builds_native_code: bool,
    /// Does it have tests?
    pub has_tests: bool,
}

/// Packages that hold the functions of an operating system or a C library, or that load one.
const NATIVE: [&str; 11] = [
    "dlopen2",
    "libloading",
    "libc",
    "winapi",
    "windows",
    "nix",
    "rustix",
    "objc",
    "objc2",
    "jni",
    "pyo3",
];

/// What a build script uses to make native code or to read the headers of some.
const BUILDERS: [&str; 5] = ["bindgen", "cc", "cmake", "cxx-build", "nasm-rs"];

/// The packages with such code. Setting a variable of the environment is unsafe, and is not
/// what is meant here.
pub fn low_level(workspace: &Workspace) -> Vec<LowLevel<'_>> {
    let packages: BTreeSet<&str> = workspace
        .production()
        .map(|module| module.package.as_str())
        .collect();
    let found = packages
        .into_iter()
        .map(|package| of_package(workspace, package));
    found.filter(|found| !found.places.is_empty()).collect()
}

fn of_package<'w>(workspace: &'w Workspace, package: &'w str) -> LowLevel<'w> {
    let modules = || workspace.modules.iter().filter(|m| m.package == package);
    let mut places = Vec::new();
    let mut portable = Vec::new();
    let mut is_at_a_border = false;
    for module in modules().filter(|module| module.is_production()) {
        let unsafes = module.facts.unsafes.iter();
        let unsafes = unsafes.filter(|it| !it.in_test_scope && !it.is_about_environment);
        let foreign = module.facts.foreign.iter().filter(|it| !it.in_test_scope);
        is_at_a_border |= foreign.clone().next().is_some() || has_assembly(module);
        let lines: BTreeSet<usize> = unsafes
            .map(|it| it.line)
            .chain(foreign.map(|it| it.line))
            .collect();
        let found: Vec<Place> = lines.into_iter().map(|line| module.at(line)).collect();
        if !module.source.contains("::arch::") {
            portable.extend(found.iter().cloned());
        }
        places.extend(found);
    }
    let manifests = &workspace.manifests;
    let needs = |fits: &dyn Fn(&str) -> bool| manifests.packages_needed_by(package).any(fits);
    let is_at_a_border = is_at_a_border
        || needs(&|name| {
            NATIVE.contains(&name) || name.ends_with("-sys") || name.starts_with("objc2-")
        });
    if is_at_a_border {
        portable.clear();
    }
    LowLevel {
        package,
        places,
        for_miri: portable,
        is_at_a_border,
        builds_native_code: needs(&|name| BUILDERS.contains(&name)),
        has_tests: modules().any(|module| {
            let items = module.facts.items.iter();
            module.is_integration_test()
                || items
                    .flat_map(|item| &item.attrs)
                    .any(|attr| attr.trim_matches(['#', '[', ']', ' ']).ends_with("test"))
        }),
    }
}

fn has_assembly(module: &Module) -> bool {
    let macros = module.facts.macros.iter();
    macros
        .filter(|found| !found.in_test_scope)
        .any(|found| matches!(found.name.as_str(), "asm" | "global_asm" | "naked_asm"))
}

/// The first places, and how many more there are.
pub fn shown(places: &[Place]) -> String {
    let first: Vec<String> = places.iter().take(3).map(Place::label).collect();
    match places.len().saturating_sub(3) {
        0 => first.join(", "),
        more => format!("{} and {more} more", first.join(", ")),
    }
}
