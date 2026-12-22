"""Deterministic adherence validators for Python and Rust code.

Every validator under `checks/python/` and `checks/rust/` is a thin entry point into
this package: `runner.main` builds a `Workspace` from the finished code, runs the one
check its language and intent name from `checks.CHECKS`, and prints the verdict a
verifier (assay) reads. The traversals the checks share live in `predicates`; the Rust
facts come from the `rustfacts` helper binary.

Standard library only. Nothing here asks a model, reads a transcript, touches
the network, or reads the clock.
"""
