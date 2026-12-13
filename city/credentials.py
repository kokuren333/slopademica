"""Interactive R2 configuration for the service account, outside worktrees and backups."""

import getpass
import json
import os
import re
import sys
import tempfile
from pathlib import Path

NAMES = ("SLOP_R2_ACCOUNT", "SLOP_R2_BUCKET", "SLOP_R2_KEY", "SLOP_R2_SECRET")


def path():
    return Path.home() / ".config" / "slopademica" / "r2.json"


def load():
    file = path()
    if not file.exists() or any(k in os.environ for k in NAMES):
        return
    if os.name == "posix" and (
        file.stat().st_mode & 0o077 or file.stat().st_uid != os.getuid()
    ):
        raise PermissionError("Check r2.json owner and mode (0600)")
    data = json.loads(file.read_text(encoding="utf-8"))
    for k in NAMES:
        os.environ[k] = data[k]


def setup():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("Use a private interactive terminal, e.g. ssh -t")
    file = path()
    if file.exists() and input("Replace existing R2 settings? [y/N] ").lower() != "y":
        return
    account = input("Cloudflare Account ID: ").strip()
    bucket = input("Private R2 bucket: ").strip()
    if not re.fullmatch("[a-f0-9]{32}", account) or not re.fullmatch(
        "[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket
    ):
        raise SystemExit("Invalid account ID or bucket name")
    import warnings

    warnings.simplefilter("error", getpass.GetPassWarning)
    key = getpass.getpass("R2 Access Key ID (hidden): ").strip()
    secret = getpass.getpass("R2 Secret Access Key (hidden): ").strip()
    if not key or not secret:
        raise SystemExit("Empty key")
    data = dict(zip(NAMES, [account, bucket, key, secret]))
    os.environ.update(data)
    from .web import remote_store

    try:
        remote_store().list_objects_v2(Bucket=bucket, MaxKeys=1)
    except Exception:
        raise SystemExit(
            "Read check failed. Check R2 S3 credentials and bucket. Nothing saved."
        ) from None
    file.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=file.parent, delete=False, encoding="utf-8"
    ) as f:
        json.dump(data, f)
    os.replace(f.name, file)
    print("R2 read check passed. Saved. Restart Slopademica to use R2.")


if __name__ == "__main__":
    setup()
