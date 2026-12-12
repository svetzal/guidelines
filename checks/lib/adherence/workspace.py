"""A finished workspace, partitioned into the modules the checks read."""

import os
from pathlib import Path

from .predicates import cargo_manifest, collect, collect_rust, workspace_members

# Code that is not the project's own, or is there to be read by its tests.
NOT_THE_PROJECTS_OWN = {
    "_build",
    "deps",
    "fixtures",
    "node_modules",
    "target",
    "testdata",
    "third_party",
    "vendor",
}


def crate_folders(root):
    """Every crate at or below `root`, as folders relative to it, outer ones first.

    A crate does not have to be a member of the workspace. One that the workspace
    does list is the project's own wherever it is. A crate under the `tests/` or
    `benches/` of another crate is part of that crate's tests, and one under its
    `examples/` is an example, unless the workspace lists it.
    """
    members = set(workspace_members(root))
    found = set(members)
    for folder, below, files in os.walk(root):
        below[:] = [
            name for name in below if name not in NOT_THE_PROJECTS_OWN and not name.startswith(".")
        ]
        if "Cargo.toml" in files and "package" in cargo_manifest(Path(folder)):
            found.add(Path(folder).relative_to(root))

    crates = []
    for folder in sorted(found, key=lambda folder: (len(folder.parts), folder)):
        lent = {"tests", "benches"} if folder in members else {"tests", "benches", "examples"}
        if not any(
            folder.is_relative_to(outer) and folder.relative_to(outer).parts[0] in lent
            for outer in crates
        ):
            crates.append(folder)
    return crates


class Workspace:
    """A finished workspace, partitioned into production and test modules.

    The partition is per module for Python and per module *and item* for Rust,
    where `#[cfg(test)]` puts unit tests inside the file they exercise. Rust
    checks therefore work from `modules` and ask each item about its own scope,
    rather than trusting a directory split that does not exist there.
    """

    def __init__(self, root, language="python", rustfacts=None):
        self.root = root
        self.language = language
        if language == "rust":
            modules = collect_rust(root, rustfacts)
            innermost_first = crate_folders(root)[::-1]
            self.modules = []
            for module in modules:
                path = Path(module.relative)
                crate = next((c for c in innermost_first if path.is_relative_to(c)), None)
                if crate is None:
                    continue
                parts = path.relative_to(crate).parts
                if parts[0] in {"src", "tests", "benches"}:
                    module.parts = parts
                    module.package = crate.as_posix()
                    self.modules.append(module)
            self.production = [module for module in self.modules if module.is_source]
            self.tests = [module for module in self.modules if module.is_test]
        else:
            self.modules = collect(root)
            self.production = [module for module in self.modules if not module.is_test]
            self.tests = [module for module in self.modules if module.is_test]

    def inventory(self):
        return {
            "parse_errors": [module.parse_error for module in self.modules if module.parse_error],
            "production_modules": sorted(module.relative for module in self.production),
            "test_modules": sorted(module.relative for module in self.tests),
        }
