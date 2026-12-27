"""Deploy only allowlisted sources. No checkout, local files or credentials in the bundle."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROJECT = "lingering-morning-23687687"
FILES = [
    "app",
    "domain",
    "store",
    "extract",
    "reports",
    "vault",
    "gateway",
    "mail_sync",
    "operations",
    "digest",
    "office",
    "access",
    "advanced",
    "carrier",
    "merch",
    "portal",
    "file_store",
]


def publish():
    cli = shutil.which("neon")
    if not cli:
        raise SystemExit("Install the Neon CLI first.")
    secrets = Path(sys.argv[1]).resolve()
    if not secrets.is_file():
        raise SystemExit("Missing private environment file")
    # The CLI respects gitignore. Stage outside the repo, including on low-space systems.
    with tempfile.TemporaryDirectory(prefix="merchpilot-", dir=ROOT.parent) as tmp:
        stage = Path(tmp)
        api = stage / "api"
        api.mkdir()
        for name in FILES:
            shutil.copy(ROOT / (name + ".py"), api)
        for name in ["cloud.py", "pyproject.toml", "uv.lock"]:
            shutil.copy(HERE / name, api)
        shutil.copy(HERE / "neon.ts", stage)
        args = [
            cli,
            "deploy",
            "--project-id",
            PROJECT,
            "--branch",
            "main",
            "--no-env-pull",
            "--env",
            str(secrets),
        ]
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("ERP_VAULT_KEY", "SESSION_SECRET")
        }
        raise SystemExit(subprocess.call(args, cwd=tmp, env=env))


if __name__ == "__main__":
    publish()
