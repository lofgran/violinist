"""
scripts/backup.py — make a backup zip of the Violinist data folder.

Same as Settings → "Back up now", but from Terminal (works while the app
is running or not).

Usage (from the repo root):
    uv run python scripts/backup.py                 # -> ~/Violinist/backups/
    uv run python scripts/backup.py --dest ~/Desktop # zip somewhere else

The data folder can be overridden with VIOLINIST_DATA_DIR (see backend/storage.py).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow "from backend import ..." when run as a plain script from any folder.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import storage  # noqa: E402  (import after sys.path change, on purpose)


def main() -> int:
    """Parse arguments, make the backup, print where it went. Returns exit code."""
    parser = argparse.ArgumentParser(description="Back up the Violinist data folder to a zip.")
    parser.add_argument(
        "--dest",
        type=Path,
        default=None,
        help="folder to write the zip into (default: <data folder>/backups)",
    )
    args = parser.parse_args()

    if not storage.data_dir().exists():
        print(f"No data folder at {storage.data_dir()} yet. Start the app once first.")
        return 1

    info = storage.make_backup(args.dest.expanduser() if args.dest else None)
    size = info.size_bytes
    nice = f"{size / 1_000_000:.1f} MB" if size >= 1_000_000 else f"{max(1, size // 1000)} KB"
    print(f"Backup written: {info.path} ({nice})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
