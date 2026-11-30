"""
conftest.py — shared pytest setup for backend tests.

Every test gets its own empty temp data folder via VIOLINIST_DATA_DIR,
so tests never read or write your real ~/Violinist (project.md §1.4).
The fixture is autouse: it applies to all tests without being named.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend import storage


@pytest.fixture(autouse=True)
def temp_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the app at ``<tmp>/Violinist`` for one test; return that path."""
    folder = tmp_path / "Violinist"
    monkeypatch.setenv(storage.DATA_DIR_ENV, str(folder))
    # Safety net: fail loudly if the override somehow did not take effect.
    assert storage.data_dir() == folder
    assert storage.data_dir() != storage.DEFAULT_DATA_DIR
    return folder
