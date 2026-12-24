//! The facts of Rust source: item shapes, call sites, macro invocations, and the
//! test scope each one sits in.
//!
//! These are facts and not judgements: nothing here says whether an `expect` is
//! acceptable. The checks say that.

mod asserted;
mod collector;
mod docs;
mod modules;
mod origin;
mod scope;
mod unsafety;

pub use asserted::AssertedError;
pub use collector::file_facts;
pub use docs::Doctest;
pub use modules::{resolve, Files, Modules};
pub use origin::Origin;

/// Everything one source file contributes.
#[derive(Default)]
pub struct FileFacts {
    /// Only test, benchmark or example code loads this file. Every record in it
    /// is then in test scope too.
    pub in_test_scope: bool,
    /// First and last line of each test-gated item, attributes included, in a
    /// file that is not in test scope itself.
    pub test_spans: Vec<[usize; 2]>,
    /// The `//!` text at the top of the file.
    pub crate_doc: String,
    /// The `#![..]` attributes at the top of the file, without the documentation.
    pub crate_attrs: Vec<String>,
    /// Does the file hide its module with `#![doc(hidden)]`?
    pub hidden: bool,
    /// What the file imports.
    pub uses: Vec<Use>,
    /// What the file defines.
    pub items: Vec<Item>,
    /// The functions and methods the file calls.
    pub calls: Vec<Call>,
    /// The names that the functions in test scope give to values, in the order of the
    /// source. A parameter is one.
    pub locals: Vec<Local>,
    /// The macros the file invokes or defines.
    pub macros: Vec<MacroCall>,
    /// The item around each `?` in test scope.
    pub tries: Vec<String>,
    /// The unsafe code of the file, apart from foreign blocks.
    pub unsafes: Vec<UnsafeCode>,
    /// The functions at the border with another language.
    pub foreign: Vec<ForeignFunction>,
    /// The names of what is shared and can change: each `static mut`.
    pub mutable_statics: Vec<MutableStatic>,
    /// Each assertion in test scope that claims only that a result is an error.
    pub asserted_errors: Vec<AssertedError>,
}

/// One item definition.
pub struct Item {
    /// What it is, with what only an item of that kind has.
    pub kind: Kind,
    /// Its name. An `impl` block is named by its header: `impl Clock for Fixed`.
    pub name: String,
    /// Its name after the names of the items around it, joined by `::`.
    pub path: String,
    /// The line of its name, or of the word `impl`.
    pub line: usize,
    /// Who can name it.
    pub visibility: Visibility,
    /// Its documentation, one line for each `///`.
    pub doc: String,
    /// Does that have an example that rustdoc compiles?
    pub doctest: Doctest,
    /// Does it have `#[doc(hidden)]`?
    pub hidden: bool,
    /// Where it is in its file.
    pub home: Home,
    /// Its other attributes, as token text.
    pub attrs: Vec<String>,
    /// Is it compiled only for tests?
    pub in_test_scope: bool,
}

/// What a definition is directly inside of.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Home {
    /// The file.
    File,
    /// The inline module, trait or `impl` at this place in [`FileFacts::items`].
    Item(usize),
    /// A block of code. Nothing outside that block can name the definition.
    Block,
}

/// What an item is.
pub enum Kind {
    /// `mod name;` or `mod name { .. }`.
    Module {
        /// For `mod name;`, the file it loads.
        file: Option<String>,
    },
    /// A free function or one in an `impl` block.
    Function {
        /// The type it returns, as token text.
        returns: Option<String>,
        /// Is it an `unsafe fn`?
        is_unsafe: bool,
        /// What its body shows.
        body: Body,
    },
    /// A function that a trait declares.
    TraitFunction {
        /// The type it returns, as token text.
        returns: Option<String>,
    },
    /// A struct.
    Struct,
    /// An enum.
    Enum,
    /// A trait.
    Trait,
    /// An `impl` block.
    Impl {
        /// The trait it implements, as token text.
        of: Option<String>,
        /// The type it is for, as token text.
        target: String,
    },
}

/// What the body of a function shows.
pub struct Body {
    /// Its last line.
    pub end_line: usize,
    /// In test scope, the expression that gives its value.
    pub tail: Option<String>,
    /// In test scope and with nothing in the body, the signature. Only the
    /// compiler gets anything from a call to such a function.
    pub empty_signature: Option<String>,
}

/// Who can name an item.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Visibility {
    /// `pub`.
    Public,
    /// `pub(crate)`, `pub(super)` or `pub(in path)`.
    Restricted,
    /// No visibility of its own.
    Inherited,
}

/// One call site.
///
/// In test scope the calls in a macro's arguments are here too, because most of
/// what a test does sits inside `assert!`. Elsewhere they are not.
pub struct Call {
    /// The method or the final path segment.
    pub name: String,
    /// The receiver and the method, or the whole path, without spaces.
    pub full: String,
    /// Is it `receiver.method(..)`, and not `path(..)`?
    pub is_method: bool,
    /// The line of its name.
    pub line: usize,
    /// The path of the item around it.
    pub in_item: String,
    /// Does it run as a part of an async function or block? The code of a closure that is
    /// not async does not, because it can run elsewhere.
    pub in_async: bool,
    /// Is it compiled only for tests?
    pub in_test_scope: bool,
    /// In test scope and for a method, where its receiver comes from.
    pub receiver: Origin,
    /// How many of [`FileFacts::locals`] come before it.
    pub locals_before: usize,
    /// For `.expect(..)`, what is between the brackets, as token text.
    pub message: Option<String>,
}

/// An unsafe block, an `unsafe fn` or an `unsafe impl`.
pub struct UnsafeCode {
    /// The line of the word `unsafe`.
    pub line: usize,
    /// Does it only change the variables of the environment? That is unsafe because of
    /// other threads, and touches no memory of its own.
    pub is_about_environment: bool,
    /// Is it compiled only for tests?
    pub in_test_scope: bool,
}

/// A function in an `extern` block, or one here that other languages call.
pub struct ForeignFunction {
    /// Its name.
    pub name: String,
    /// The line of its name.
    pub line: usize,
    /// Is it offered to other languages, and not taken from one?
    pub is_offered: bool,
    /// Does its signature have a raw pointer?
    pub has_pointers: bool,
    /// Does it, or the `extern` block around it, have documentation?
    pub is_documented: bool,
    /// The line where its attributes start, and that of the block around it.
    pub starts: [usize; 2],
    /// Who can name it.
    pub visibility: Visibility,
    /// Where it is in its file. For one in an `extern` block, where that is.
    pub home: Home,
    /// Is it compiled only for tests?
    pub in_test_scope: bool,
}

/// One `static mut`.
pub struct MutableStatic {
    /// Its name.
    pub name: String,
    /// The line of its name.
    pub line: usize,
    /// Who can name it.
    pub visibility: Visibility,
    /// Where it is in its file.
    pub home: Home,
    /// Is it compiled only for tests?
    pub in_test_scope: bool,
}

/// A name that a function gives to a value.
pub struct Local {
    /// The name.
    pub name: String,
    /// The path of the function.
    pub in_item: String,
    /// Where the value comes from.
    pub origin: Origin,
}

/// One macro invocation, which in Rust is where `panic!` and `println!` live.
pub struct MacroCall {
    /// The final path segment.
    pub name: String,
    /// The line of its name.
    pub line: usize,
    /// The path of the item around it.
    pub in_item: String,
    /// Is it compiled only for tests?
    pub in_test_scope: bool,
    /// What is between the brackets, as token text.
    pub arguments: String,
    /// For `macro_rules!`, the macro it defines.
    pub defines: Option<String>,
}

/// One path a `use` declaration imports. `use std::{env, fs};` gives two.
pub struct Use {
    /// The full path.
    pub path: String,
    /// The name the path has in this file.
    pub name: String,
    /// Does it start with `::`, so that it names another crate?
    pub from_outside: bool,
    /// Who can use that name.
    pub visibility: Visibility,
    /// Does it have `#[doc(hidden)]`?
    pub hidden: bool,
    /// Where it is in its file.
    pub home: Home,
    /// Is it compiled only for tests?
    pub in_test_scope: bool,
}
