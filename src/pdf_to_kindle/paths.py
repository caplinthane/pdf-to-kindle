# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Helpers for choosing non-overwriting output paths."""

from pathlib import Path


def unique_output_path(directory, stem, suffix):
    """Return a path in *directory* that does not exist yet."""
    directory = Path(directory)
    candidate = directory / f"{stem}{suffix}"
    version = 2
    while candidate.exists():
        candidate = directory / f"{stem}_{version}{suffix}"
        version += 1
    return candidate
