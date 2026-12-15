"""Shared setup for the tests.

The modules of the model sit at the repository root, and the other code sits in
`source/` and its folders. This file puts the root, `source/`, and each folder
in `source/` on the import path, so that every module can be imported by its
bare name. It also makes pytest run the tests in every file that loads when
another file cannot be loaded, with the same effect as the option
`--continue-on-collection-errors`.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "source"

for folder in [ROOT, SOURCE, *sorted(p for p in SOURCE.iterdir() if p.is_dir())]:
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))


def pytest_configure(config: pytest.Config) -> None:
    """Keep running the tests that load when a test file cannot be loaded.

    Args:
        config: The pytest configuration.
    """
    config.option.continue_on_collection_errors = True
