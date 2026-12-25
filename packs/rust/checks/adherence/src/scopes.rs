//! The modules of one crate, and what a path stands for in each.
//!
//! The names of every module are worked out first, with what each `use` brings in. A name
//! that the source does not settle, such as one that a macro makes, leads nowhere.

use std::collections::{BTreeMap, BTreeSet};

use crate::facts::{Home, Item, Kind, Use, Visibility};
use crate::module::Module;

/// Which definitions and imports are named.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Reading {
    /// Those that ship.
    Shipped,
    /// All of them, test code too.
    Everything,
}

/// Every module of one crate: a library, a program or a test target. The crate root is the
/// first.
pub struct Scopes<'w> {
    /// The modules. The other types here name one by its place in this list.
    pub all: Vec<Scope<'w>>,
    reading: Reading,
}

/// One module: a whole file, or an inline module in one.
pub struct Scope<'w> {
    /// The file it is in.
    pub file: &'w Module,
    /// What its own items are directly inside of.
    pub home: Home,
    parent: Option<usize>,
    /// Is it, or a module around it, marked `#[doc(hidden)]`?
    pub hidden: bool,
    /// What it defines, and what it imports by name.
    named: Bindings<'w>,
    /// What its glob imports bring in.
    globbed: Bindings<'w>,
    /// The names of imports that lead to nothing here, as those from another crate do.
    /// Such a name still comes before the same one from a glob.
    unknown: BTreeSet<&'w str>,
}

type Bindings<'w> = BTreeMap<&'w str, BTreeSet<Binding>>;

/// What a name stands for in one module.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Binding {
    /// The module or the item.
    pub target: Target,
    /// Can a caller outside the crate use the name, where the module can be reached?
    pub is_public: bool,
}

/// The module or the item behind a name.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Target {
    /// A module, by its place in [`Scopes::all`].
    Scope(usize),
    /// An item of a module, by the places of both.
    Item {
        /// The place of the module.
        scope: usize,
        /// The place of the item in the facts of its file.
        item: usize,
    },
}

impl<'w> Scopes<'w> {
    /// Follow the module declarations from the crate root, and name what each module
    /// defines and imports.
    pub fn declared_from(modules: &'w [Module], root: &'w Module, reading: Reading) -> Self {
        let files: BTreeMap<&str, &Module> = modules
            .iter()
            .map(|module| (module.path.as_str(), module))
            .collect();
        let mut scopes = Self {
            all: vec![Scope::new(root, Home::File, None, root.facts.hidden)],
            reading,
        };
        let mut next = 0;
        while next < scopes.all.len() {
            scopes.define(next, &files);
            next += 1;
        }
        scopes.import();
        scopes
    }

    fn define(&mut self, at: usize, files: &BTreeMap<&str, &'w Module>) {
        let (file, hidden) = (self.all[at].file, self.all[at].hidden);
        for (place, item) in self.all[at].items(self.reading) {
            let target = match &item.kind {
                Kind::Module { file: loaded } => {
                    let inner = match loaded {
                        None => {
                            Scope::new(file, Home::Item(place), Some(at), hidden || item.hidden)
                        }
                        Some(path) => {
                            let Some(loaded) = files.get(path.as_str()) else {
                                continue;
                            };
                            if self.is_inside(at, loaded) {
                                continue;
                            }
                            let hidden = hidden || item.hidden || loaded.facts.hidden;
                            Scope::new(loaded, Home::File, Some(at), hidden)
                        }
                    };
                    self.all.push(inner);
                    Target::Scope(self.all.len() - 1)
                }
                Kind::Function { .. } | Kind::Struct | Kind::Enum | Kind::Trait => Target::Item {
                    scope: at,
                    item: place,
                },
                Kind::TraitFunction { .. } | Kind::Impl { .. } => continue,
            };
            let is_public = item.visibility == Visibility::Public;
            let binding = Binding { target, is_public };
            let named = &mut self.all[at].named;
            named.entry(&item.name).or_default().insert(binding);
        }
    }

    /// Is this module in that file, or declared from it? Files can declare each other.
    fn is_inside(&self, at: usize, file: &Module) -> bool {
        std::iter::successors(Some(at), |at| self.all[*at].parent)
            .any(|at| self.all[at].file.path == file.path)
    }

    /// Bring in what each `use` names, until nothing new comes in. One `use` can lead to
    /// what another brings in.
    fn import(&mut self) {
        let reading = self.reading;
        for scope in &mut self.all {
            let named = scope.imports(reading).filter(|import| import.name != "*");
            scope.unknown = named.map(|import| import.name.as_str()).collect();
        }
        let mut is_new = true;
        while is_new {
            is_new = false;
            for at in 0..self.all.len() {
                let imports: Vec<&Use> = self.all[at].imports(self.reading).collect();
                for import in imports {
                    is_new |= self.bring_in(at, import);
                }
            }
        }
    }

    fn bring_in(&mut self, at: usize, import: &'w Use) -> bool {
        if import.from_outside {
            return false;
        }
        let offers = import.visibility == Visibility::Public && !import.hidden;
        let brought = |found: Binding| Binding {
            is_public: found.is_public && offers,
            ..found
        };
        let mut is_new = false;
        if import.name == "*" {
            let Some(path) = import.path.strip_suffix("::*") else {
                return false;
            };
            for inner in self.find(at, path).into_iter().filter_map(Binding::scope) {
                for name in self.all[inner].names() {
                    for found in self.look_up(inner, name) {
                        let known = self.all[at].globbed.entry(name).or_default();
                        is_new |= known.insert(brought(found));
                    }
                }
            }
        } else {
            for found in self.find(at, &import.path) {
                let scope = &mut self.all[at];
                scope.unknown.remove(import.name.as_str());
                let known = scope.named.entry(&import.name).or_default();
                is_new |= known.insert(brought(found));
            }
        }
        is_new
    }

    /// What a path stands for in a module.
    pub fn find(&self, at: usize, path: &str) -> Vec<Binding> {
        let mut here = Some(at);
        let mut segments = path.split("::").peekable();
        while let Some(word) = segments.next_if(|word| matches!(*word, "crate" | "self" | "super"))
        {
            here = match word {
                "crate" => Some(0),
                "super" => here.and_then(|at| self.all[at].parent),
                _ => here,
            };
        }
        // Who can use a path from here is for the compiler to say.
        let start = here.map(|at| Binding {
            target: Target::Scope(at),
            is_public: true,
        });
        segments.fold(Vec::from_iter(start), |found, name| {
            let scopes = found.into_iter().filter_map(Binding::scope);
            scopes.flat_map(|at| self.look_up(at, name)).collect()
        })
    }

    /// What a name stands for in a module. A name that the module defines or imports by
    /// name comes before the same one from a glob.
    pub fn look_up(&self, at: usize, name: &str) -> Vec<Binding> {
        let scope = &self.all[at];
        let named = scope.named.get(name).into_iter().flatten().copied();
        let named: Vec<Binding> = named.collect();
        if scope.unknown.contains(name) {
            return named;
        }
        let is_function = |binding: &Binding| self.is_function(binding.target);
        let globbed = scope.globbed.get(name).into_iter().flatten().copied();
        // A function and a type can have the same name.
        let globbed = globbed.filter(|found| {
            !named
                .iter()
                .any(|known| is_function(known) == is_function(found))
        });
        let globbed: Vec<Binding> = globbed.collect();
        [named, globbed].concat()
    }

    /// Is it a function?
    pub fn is_function(&self, target: Target) -> bool {
        match target {
            Target::Scope(_) => false,
            Target::Item { scope, item } => matches!(
                self.all[scope].file.facts.items[item].kind,
                Kind::Function { .. }
            ),
        }
    }
}

impl<'w> Scope<'w> {
    fn new(file: &'w Module, home: Home, parent: Option<usize>, hidden: bool) -> Self {
        Self {
            file,
            home,
            parent,
            hidden,
            named: BTreeMap::new(),
            globbed: BTreeMap::new(),
            unknown: BTreeSet::new(),
        }
    }

    /// The items directly in it, each with its place in the file.
    pub fn items(&self, reading: Reading) -> Vec<(usize, &'w Item)> {
        let items = self.file.facts.items.iter().enumerate();
        let is_read = |item: &Item| reading == Reading::Everything || !self.file.has_in_tests(item);
        items
            .filter(|(_, item)| item.home == self.home && is_read(item))
            .collect()
    }

    /// The imports directly in it.
    fn imports(&self, reading: Reading) -> impl Iterator<Item = &'w Use> + use<'w> {
        let home = self.home;
        let uses = self.file.facts.uses.iter();
        uses.filter(move |import| {
            import.home == home && (reading == Reading::Everything || !import.in_test_scope)
        })
    }

    /// Every name that means something in it.
    pub fn names(&self) -> BTreeSet<&'w str> {
        self.named
            .keys()
            .chain(self.globbed.keys())
            .copied()
            .collect()
    }
}

impl Binding {
    /// The module, when it is one.
    pub fn scope(self) -> Option<usize> {
        match self.target {
            Target::Scope(at) => Some(at),
            Target::Item { .. } => None,
        }
    }
}
