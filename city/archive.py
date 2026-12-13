"""Archive immutable thread payloads, retaining local IDs, metadata and short previews."""

import gzip
import os
import json
import logging
import threading
from .db import one, rows, now, digest, require, Problem


def candidates(db, cutoff, limit):
    return rows(
        db,
        """
    SELECT m.id,m.p FROM message m
    WHERE m.parent='' AND m.created<? AND m.session!='guide'
    AND NOT EXISTS(SELECT 1 FROM archive WHERE root=m.id)
    AND NOT EXISTS(SELECT 1 FROM warmed WHERE root=m.id AND until>?)
    AND NOT EXISTS(SELECT 1 FROM message WHERE parent=m.id AND created>=?)
    AND NOT EXISTS(SELECT 1 FROM job WHERE root=m.id AND
        (state IN ('queued','running') OR coalesce(finished,created)>=?))
    AND NOT EXISTS(SELECT 1 FROM approval WHERE root=m.id AND state='pending')
    ORDER BY m.created LIMIT ?""",
        cutoff,
        now(),
        cutoff,
        cutoff,
        limit,
    )


def payload(db, p, root):
    msgs = rows(
        db,
        "SELECT id,body FROM message WHERE p=? AND (id=? OR parent=?) ORDER BY rowid",
        p,
        root,
        root,
    )
    jobs = rows(
        db,
        """SELECT j.id,j.request,j.result,b.context FROM job j
        LEFT JOIN branch b ON b.job=j.id WHERE j.p=? AND j.root=? ORDER BY j.rowid""",
        p,
        root,
    )
    return dict(root=root, p=p, messages=msgs, jobs=jobs)


def preview(value):
    return value[:160] + "…" if len(value) > 160 else value


def replace(db, data, full):
    def val(x):
        return x if full else preview(x)

    p = data["p"]
    for m in data["messages"]:
        db.execute(
            "UPDATE message SET body=? WHERE id=? AND p=?", (val(m["body"]), m["id"], p)
        )
    for j in data["jobs"]:
        db.execute(
            "UPDATE job SET request=?,result=? WHERE id=? AND p=?",
            (val(j["request"]), val(j["result"]), j["id"], p),
        )
        if j["context"] is not None:
            db.execute(
                "UPDATE branch SET context=? WHERE job=?",
                (j["context"] if full else "", j["id"]),
            )


def download(client, bucket, key, checksum):
    stream = client.get_object(Bucket=bucket, Key=key)["Body"]
    try:
        content = gzip.decompress(stream.read()).decode("utf8")
    finally:
        stream.close()
    require(digest(content) == checksum, "R2 の検証に失敗しました", 502)
    return json.loads(content)


def archive(store, client, bucket, days=90, limit=100, dry=False):
    require(
        1 <= days <= 36500 and 1 <= limit <= 10000, "Invalid retention or batch size"
    )
    cutoff = now() - days * 86400
    with store.open() as db:
        batch = candidates(db, cutoff, limit)
    if dry:
        return len(batch)
    count = 0
    for item in batch:
        p, root = item["p"], item["id"]
        with store.open() as db:
            db.execute("BEGIN")
            if one(db, "SELECT 1 FROM archive WHERE root=?", root):
                continue
            data = payload(db, p, root)
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        checksum = digest(raw)
        key = f"archives/{p}/{root}/{checksum}.json.gz"
        blob = gzip.compress(raw.encode(), mtime=0)
        client.put_object(Bucket=bucket, Key=key, Body=blob)
        require(download(client, bucket, key, checksum) == data, "R2 mismatch", 502)
        with store.open(True) as db:
            if (
                item not in candidates(db, cutoff, limit)
                or payload(db, p, root) != data
            ):
                continue
            db.execute(
                "INSERT INTO archive VALUES(?,?,?,?,?,?)",
                (root, p, key, checksum, now(), len(blob)),
            )
            replace(db, data, False)
            count += 1
    return count


def warm(store, p, root, client=None, bucket=None):
    with store.open() as db:
        item = one(db, "SELECT * FROM archive WHERE p=? AND root=?", p, root)
    if not item:
        return False
    try:
        if client is None:
            from .web import remote_store

            client = remote_store()
        data = download(
            client,
            bucket or os.environ["SLOP_R2_BUCKET"],
            item["object_key"],
            item["checksum"],
        )
        require(data["p"] == p and data["root"] == root, "R2 archive mismatch", 502)
    except Exception as exc:
        raise Problem(
            "R2 からの復元に失敗しました。設定と保存先を確認してください", 502
        ) from exc
    with store.open(True) as db:
        if not db.execute(
            "DELETE FROM archive WHERE root=? AND p=? AND checksum=?",
            (root, p, item["checksum"]),
        ).rowcount:
            return False
        replace(db, data, True)
        db.execute(
            "INSERT OR REPLACE INTO warmed VALUES(?,?)", (root, now() + 7 * 86400)
        )
    return True


def daemon(store):
    days = int(os.getenv("SLOP_ARCHIVE_DAYS", "0"))
    if not days:
        return
    require(
        1 <= days <= 36500 and os.getenv("SLOP_R2_BUCKET"),
        "Set R2 and valid SLOP_ARCHIVE_DAYS",
    )

    def run():
        from .web import remote_store
        import time

        while True:
            try:
                archive(store, remote_store(), os.environ["SLOP_R2_BUCKET"], days)
            except Exception as exc:
                logging.error("Archive deferred: %s", type(exc).__name__)
            time.sleep(86400)

    threading.Thread(target=run, daemon=True, name="archive").start()
