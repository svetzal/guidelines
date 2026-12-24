//! Judges from source alone whether a Rust project holds an intent.
//!
//! The validators under `packs/rust/checks/` run this program, one intent at a time. The
//! README of `checks/` specifies the arguments and the verdict.
//!
//! [`facts`] reads what the source holds, with `syn`. [`workspace::Workspace`] puts the
//! facts of every crate together. Each module in [`checks`] is a function from a
//! workspace to a [`verdict::Verdict`]. Only [`tree::Disk`] touches the disk, and only
//! the program itself reads its arguments and prints. The code of the project is never
//! built or run.

pub mod assertions;
pub mod build_suite;
pub mod checks;
pub mod config;
pub mod crates;
pub mod facts;
pub mod folder;
pub mod functions;
pub mod gates;
pub mod helpers;
pub mod imports;
pub mod json;
pub mod libraries;
pub mod literals;
pub mod manifest;
pub mod module;
pub mod prints;
pub mod protocol;
pub mod public_api;
pub mod reach;
pub mod reasons;
pub mod refusal;
pub mod repository;
pub mod scopes;
#[cfg(test)]
mod testing;
pub mod tree;
pub mod verdict;
pub mod words;
pub mod workspace;
