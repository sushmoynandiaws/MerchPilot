"""Provision one independently secured MerchPilot instance per company."""

import argparse
import getpass
import json
import os
import re
import secrets
from pathlib import Path

from cryptography.fernet import Fernet

ROOT = Path(os.getenv("MERCH_COMPANY_ROOT", ".private/companies")).resolve()


def company_dir(root, slug):
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,39}", slug):
        raise ValueError("Use a lowercase company slug (2-40 characters).")
    target = (root / slug).resolve()
    if target.parent != root.resolve():
        raise ValueError("Invalid company location.")
    return target


def workspace_env(folder, config):
    return {
        "DATABASE_URL": "sqlite:///" + (folder / "workspace.db").as_posix(),
        "ERP_VAULT_KEY": config["vault_key"],
        "SESSION_SECRET": config["session_secret"],
        "ERP_SESSION_COOKIE": "merchpilot_" + config["slug"].replace("-", "_"),
        "MERCH_COMPANY_SLUG": config["slug"],
        "MERCH_COMPANY_NAME": config["name"],
        "SEED_DEMO": "0",
        "ERP_HOSTS": "localhost,127.0.0.1",
    }


def create(root, slug, name, passwords):
    from domain import ROLES

    if (
        set(passwords) != set(ROLES)
        or len(set(passwords.values())) != 3
        or any(not (12 <= len(x) <= 160 and x.strip() == x) for x in passwords.values())
    ):
        raise ValueError("Use three different passwords of 12-160 characters.")
    folder = company_dir(root, slug)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.mkdir(mode=0o700)
    cfg = {
        "slug": slug,
        "name": name,
        "vault_key": Fernet.generate_key().decode(),
        "session_secret": secrets.token_hex(32),
    }
    # Secrets are separate from the exported source and scoped to each instance.
    with os.fdopen(
        os.open(folder / "instance.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
        "w",
        encoding="utf-8",
    ) as f:
        json.dump(cfg, f)
    return folder, cfg


def activate(folder, cfg):
    os.environ.update(workspace_env(folder, cfg))
    os.environ.pop("ERP_PASSWORDS", None)
    os.environ.pop("ERP_KEY_FILE", None)
    for key in (
        "MERCH_CARRIER_EVENTS_URL",
        "MERCH_CARRIER_TOKEN",
        "MERCH_CARRIER_AUTH_HEADER",
        "MERCH_CARRIER_PROVIDERS",
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "ERP_BUCKET",
        "MERCH_BANK_FEEDS",
    ):
        os.environ.pop(key, None)
    for key in (
        "MERCH_CARRIER_EVENTS_URL",
        "MERCH_CARRIER_TOKEN",
        "MERCH_CARRIER_AUTH_HEADER",
        "MERCH_CARRIER_PROVIDERS",
    ):
        if cfg.get("carrier", {}).get(key):
            value = cfg["carrier"][key]
            os.environ[key] = value if isinstance(value, str) else json.dumps(value)


def main():
    parser = argparse.ArgumentParser(
        description="MerchPilot separate-company workspaces"
    )
    parser.add_argument("action", choices=["create", "serve", "list"])
    parser.add_argument("slug", nargs="?")
    parser.add_argument("--name")
    parser.add_argument("--port", type=int, default=8129)
    args = parser.parse_args()
    if args.action == "list":
        for f in ROOT.glob("*/instance.json"):
            cfg = json.loads(f.read_text(encoding="utf-8"))
            print(cfg["slug"], cfg["name"])
        return
    if not args.slug:
        parser.error("Company slug required")
    folder = company_dir(ROOT, args.slug)
    if args.action == "create":
        passwords = {
            role: getpass.getpass(role + " password: ")
            for role in ("assistant", "reviewer", "manager")
        }
        folder, cfg = create(ROOT, args.slug, args.name or args.slug, passwords)
        activate(folder, cfg)
        import app
        import vault

        app.db.init()
        vault.protect(passwords)
        app.db.engine.dispose()
        print("Created isolated protected company:", cfg["slug"])
    else:
        cfg = json.loads((folder / "instance.json").read_text(encoding="utf-8"))
        if cfg["slug"] != args.slug:
            raise ValueError("Company configuration mismatch")
        activate(folder, cfg)
        import uvicorn

        uvicorn.run("app:app", host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
