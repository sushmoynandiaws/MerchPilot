"""Create a consistent SQLite backup and verify it by restoring a temporary copy."""

import argparse
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


def read_only(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)


def verify(backup):
    with TemporaryDirectory() as tmp:
        restored = Path(tmp) / "restore.db"
        with (
            closing(read_only(backup)) as source,
            closing(sqlite3.connect(restored)) as target,
        ):
            source.backup(target)
        with closing(read_only(restored)) as conn:
            if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Restored copy failed SQLite quick_check")
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_schema WHERE type='table'"
                )
            }
            if not {"orders", "settings"} <= tables:
                raise ValueError("Restored copy is missing MerchPilot workspace tables")


def backup(source, directory):
    if not source.is_file():
        raise ValueError("Choose an existing SQLite workspace database")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destination = directory / f"merchpilot-{stamp}-{uuid4().hex[:10]}.db"
    with TemporaryDirectory(dir=directory) as tmp:
        pending = Path(tmp) / "snapshot.db"
        pending.touch(mode=0o600)
        with (
            closing(read_only(source)) as original,
            closing(sqlite3.connect(pending)) as target,
        ):
            original.backup(target)
        verify(pending)
        os.replace(pending, destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--source", type=Path, help="Existing local SQLite workspace")
    action.add_argument(
        "--verify",
        type=Path,
        help="Restore and verify this backup in a disposable directory",
    )
    parser.add_argument("--backup-dir", type=Path, default=Path(".private/backups"))
    args = parser.parse_args()
    try:
        if args.verify:
            verify(args.verify)
            print("Temporary restore verified")
        else:
            print(backup(args.source, args.backup_dir))
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Backup check failed: {error}\n")


if __name__ == "__main__":
    main()
