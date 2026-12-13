"""Off-site snapshots. Object keys are content-addressed within each project."""

import hashlib
import os
import sqlite3
import tempfile
from pathlib import Path
from .db import now, rows, require
from .web import remote_store


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sync(store, client, bucket, local=False):
    """Copy and verify before changing the pointer. Never delete the original."""
    source, target = ("r2", "local") if local else ("local", "r2")
    with store.open() as db:
        assets = rows(db, "SELECT * FROM asset WHERE storage=?", source)
    for item in assets:
        digest = item["sha"]
        obj = item["p"] + "/" + digest
        path = store.home / "assets" / digest
        if local:
            if not path.exists():
                with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                    staging = Path(tmp) / "download"
                    client.download_file(bucket, obj, str(staging))
                    require(sha(staging) == digest, "R2 content mismatch")
                    staging.replace(path)
            require(sha(path) == digest, "Local content mismatch")
        else:
            require(sha(path) == digest, "Local content mismatch")
            client.upload_file(str(path), bucket, obj)
            response = client.get_object(Bucket=bucket, Key=obj)
            h = hashlib.sha256()
            try:
                for chunk in response["Body"].iter_chunks(chunk_size=1024**2):
                    h.update(chunk)
            finally:
                response["Body"].close()
            require(h.hexdigest() == digest, "R2 content mismatch")
        with store.open(True) as db:
            db.execute(
                "UPDATE asset SET storage=? WHERE id=? AND storage=?",
                (target, item["id"], source),
            )
    return len(assets)


def snapshot(store, client, bucket):
    with tempfile.TemporaryDirectory() as folder, store.open() as db:
        file = Path(folder) / "city.db"
        dst = sqlite3.connect(file)
        try:
            db.backup(dst)
            require(
                not dst.execute("SELECT 1 FROM asset WHERE storage='local'").fetchone(),
                "Run sync-r2 first",
            )
            dst.execute("PRAGMA journal_mode=DELETE")
            dst.execute("UPDATE startup SET default_mode=0,current_mode=0")
            dst.execute("UPDATE project SET paused=1")
            if dst.execute(
                "SELECT 1 FROM sqlite_master WHERE name='mother'"
            ).fetchone():
                dst.execute(
                    "UPDATE mother SET enabled=0,force=0,ticket='',dev='',status='停止中'"
                )
            dst.execute("UPDATE passport SET revoked=1")
            dst.execute("UPDATE schedule SET enabled=0")
            dst.execute(
                "UPDATE job SET state='cancelled' WHERE state IN ('queued','running')"
            )
            dst.commit()
        finally:
            dst.close()
        key = f"snapshots/{now()}-{sha(file)}.db"
        client.upload_file(str(file), bucket, key)
        return key


def restore(client, bucket, key, output):
    import re

    match = re.fullmatch(r"snapshots/[0-9]+-([a-f0-9]{64})\.db", key)
    require(
        match and output, "Specify --snapshot snapshots/...db --output NEW_DIRECTORY"
    )
    folder = Path(output)
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        file = Path(tmp) / "download"
        client.download_file(bucket, key, str(file))
        require(sha(file) == match[1], "Snapshot checksum mismatch")
        db = sqlite3.connect(file)
        try:
            require(
                db.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "Database error",
            )
        finally:
            db.close()
        file.replace(folder / "city.db")


def command(args, home):
    from .db import DB

    bucket = os.environ["SLOP_R2_BUCKET"]
    client = remote_store()
    if args.command == "restore-r2":
        restore(client, bucket, args.snapshot, args.output)
        return
    require((Path(home) / "city.db").is_file(), "No existing database")
    store = DB(home)
    if args.command == "sync-local":
        from .archive import warm

        with store.open() as db:
            archived = rows(db, "SELECT p,root FROM archive")
        for t in archived:
            warm(store, t["p"], t["root"], client, bucket)
    if args.command == "backup-r2":
        print(snapshot(store, client, bucket))
    else:
        print(
            "Verified copies:",
            sync(store, client, bucket, args.command == "sync-local"),
        )
