"""A finished workspace, partitioned into the modules the checks read."""

from .predicates import collect


class Workspace:
    """A finished workspace, partitioned into production and test modules."""

    def __init__(self, root):
        self.root = root
        self.modules = collect(root)
        self.production = [module for module in self.modules if not module.is_test]
        self.tests = [module for module in self.modules if module.is_test]
