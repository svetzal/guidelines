"""Deterministic adherence validators for Python code.

Every validator under `packs/python/checks/` is a thin entry point into this package:
`runner.main` builds a `Workspace` from the finished code, runs the one check its
intent names from `checks.CHECKS`, and prints the verdict a verifier (assay) reads.
The traversals the checks share live in `predicates`.

Standard library only. Nothing here asks a model, reads a transcript, touches
the network, or reads the clock.
"""
