"""Deploy only allowlisted sources. No checkout, local files or credentials in the bundle."""

import json
import os
import re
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
    "export_docs",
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
    "lab",
    "lab_assessment",
    "lab_calculators",
    "lab_career",
    "lab_market",
    "lab_market_feed",
    "lab_cv",
    "lab_calculator_content",
    "lab_content",
    "lab_institute",
    "lab_journey",
    "lab_journey_content",
    "lab_learning",
    "lab_pilot",
    "lab_studio",
    "lab_styles",
    "lab_track_content",
    "lab_tracks",
    "portal",
    "file_store",
    "ledger",
    "finance_ops",
    "floor",
    "shift_ops",
    "shift_closing",
    "line_balance",
    "industrial",
    "bundle_flow",
    "floor_sync",
    "traceability",
    "warehouse",
    "saas",
    "demo",
]


def publish():
    cli = shutil.which("neon")
    if not cli:
        raise SystemExit("Install the Neon CLI first.")
    if len(sys.argv) != 2:
        raise SystemExit("Usage: publish.py <private-env-file> | --ci")
    ci = sys.argv[1] == "--ci"
    target = ["--project-id", PROJECT, "--branch", "main"]
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("ERP_VAULT_KEY", "SESSION_SECRET", "MERCH_RELEASE")
    }
    if ci:
        sha = env.get("GITHUB_SHA", "")
        if (
            env.get("GITHUB_REF") != "refs/heads/main"
            or not re.fullmatch("[0-9a-f]{40}", sha)
            or not env.get("NEON_API_KEY")
        ):
            raise SystemExit(
                "Production deployment requires a main commit and Neon API key"
            )
        live = json.loads(
            subprocess.check_output(
                [
                    cli,
                    "functions",
                    "get",
                    "merchapi",
                    *target,
                    "--list-env-variables",
                    "-o",
                    "json",
                ],
                env=env,
            )
        )
        if not {"ERP_VAULT_KEY", "SESSION_SECRET"}.issubset(
            live["active_deployment"]["secrets"]
        ):
            raise SystemExit("Restore the original Neon secrets before deploying")
        env["MERCH_RELEASE"] = sha
    else:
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
        fonts = api / "public" / "about" / "media"
        fonts.mkdir(parents=True)
        for name in ("bengali.ttf", "bengali-license.txt"):
            shutil.copy(ROOT / "public" / "about" / "media" / name, fonts)
        for name in ["cloud.py", "pyproject.toml", "uv.lock"]:
            shutil.copy(HERE / name, api)
        shutil.copy(HERE / "neon.ts", stage)
        args = [cli, "deploy", *target, "--no-env-pull"]
        if not ci:
            args.extend(["--env", str(secrets)])
        raise SystemExit(subprocess.call(args, cwd=tmp, env=env))


if __name__ == "__main__":
    publish()
