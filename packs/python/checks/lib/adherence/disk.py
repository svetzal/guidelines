"""The only code of the checks that reads the disk."""

import pathlib

# Installed, copied, built or written to test with, so not the code of the project. The
# first eight are the ones that Alloy leaves out when it looks for ecosystems.
NOT_ITS_OWN = {
    "node_modules",
    "vendor",
    "third_party",
    "deps",
    "target",
    "_build",
    "fixtures",
    "testdata",
    "build",
    "dist",
    "site-packages",
    "venv",
    "env",
    "__pycache__",
}


def is_own_folder(name: str) -> bool:
    """Whether the folder with this name can hold code of the project."""
    return not name.startswith(".") and name not in NOT_ITS_OWN


class Disk:
    """Files by their absolute path. What cannot be read counts as absent."""

    def read(self, path: str) -> str | None:
        try:
            return pathlib.Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    def names(self, folder: str) -> list[str]:
        """The names in a folder, sorted, or none when it cannot be read."""
        try:
            return sorted(entry.name for entry in pathlib.Path(folder).iterdir())
        except OSError:
            return []

    def exists(self, path: str) -> bool:
        return pathlib.Path(path).exists()

    def is_folder(self, path: str) -> bool:
        """A link to a folder does not count, so that no walk goes round in a circle."""
        place = pathlib.Path(path)
        return place.is_dir() and not place.is_symlink()
