"""Back up the local demo file before reseeding. Run only with the server stopped."""

import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

if __name__ == "__main__":
    if (
        sys.argv[1:] != ["--backup-and-reset"]
        or os.environ.get("DATABASE_URL")
        or os.environ.get("ERP_PASSWORDS")
        or os.environ.get("SEED_DEMO", "1") != "1"
    ):
        sys.exit(
            "Only the default local demo can be reset. Stop it first, then pass --backup-and-reset."
        )
    os.chdir(Path(__file__).parent)
    path = Path("merchtrack.db")
    if path.exists():
        connection = sqlite3.connect("file:merchtrack.db?mode=ro", uri=True)
        try:
            if (
                connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'"
                ).fetchone()
                and connection.execute(
                    "SELECT 1 FROM settings WHERE name IN ('access','account','routes','locked')"
                ).fetchone()
            ):
                sys.exit("This workspace has protected settings. Reset is disabled.")
        finally:
            connection.close()
        backup = path.with_name(datetime.now().strftime("backup-%Y%m%d-%H%M%S-%f.db"))
        path.rename(backup)
        print("Original preserved as", backup)
    import store

    store.init()
    print("Fresh demo ready.")
