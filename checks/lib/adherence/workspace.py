"""A finished workspace, partitioned into the modules the checks read."""

from pathlib import Path

from .predicates import cargo_manifest, collect, collect_rust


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
            manifest = cargo_manifest(root)
            members = manifest.get("workspace", {}).get("members", [])
            crate_roots = [Path(".")] if "package" in manifest else []
            crate_roots.extend(
                member.relative_to(root)
                for pattern in members
                for member in root.glob(pattern)
                if (member / "Cargo.toml").is_file()
            )
            self.modules = []
            for module in modules:
                path = Path(module.relative)
                for crate_root in crate_roots:
                    if not path.is_relative_to(crate_root):
                        continue
                    parts = path.relative_to(crate_root).parts
                    if parts and parts[0] in {"src", "tests", "benches"}:
                        module.parts = parts
                        module.package = crate_root.as_posix()
                        self.modules.append(module)
                        break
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
