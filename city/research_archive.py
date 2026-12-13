"""Keep private, per-attempt research files outside the disposable checkout."""

import hashlib
import json
import logging
import os
import re
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path


def configured(project, repo):
    """Only an operator can opt a specific project and repository in."""
    root = os.environ.get("SLOP_RESEARCH_ARCHIVE")
    if not root or not Path(root).is_absolute() or not project or not repo:
        return None
    if not re.fullmatch(r"[a-f0-9]{16}", project):
        return None
    folder = Path(root) / project
    marker = folder / "repository"
    if marker.is_file() and marker.read_text(encoding="utf8").strip() == repo:
        return folder
    return None


def snapshot(folder, job, root):
    if not re.fullmatch(r"[a-f0-9]{16}", job):
        raise ValueError("invalid job")
    dest = root / job / str(time.time_ns())
    dest.mkdir(parents=True, mode=0o700)
    manifest = {}
    for dirname, dirs, names in os.walk(folder, followlinks=False):
        dirs[:] = [
            x
            for x in dirs
            if x
            not in {".git", ".lake", "__pycache__", ".venv", "node_modules", ".cache"}
        ]
        for name in names:
            src = Path(dirname) / name
            rel = src.relative_to(folder)
            st = src.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                continue
            dst = dest / "files" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            with (
                os.fdopen(
                    os.open(
                        src,
                        os.O_RDONLY
                        | getattr(os, "O_NOFOLLOW", 0)
                        | getattr(os, "O_BINARY", 0),
                    ),
                    "rb",
                ) as a,
                dst.open("xb") as b,
            ):
                for block in iter(lambda: a.read(1024 * 1024), b""):
                    digest.update(block)
                    b.write(block)
            manifest[str(rel)] = digest.hexdigest()
    (dest / "sha256.json").write_text(
        json.dumps(manifest, sort_keys=True), encoding="utf8"
    )
    return dest


@contextmanager
def workspace(job, root):
    if not job or not root:
        with tempfile.TemporaryDirectory() as d:
            yield d
        return
    # Keep the original private directory on interruption or archive failure.
    if not re.fullmatch(r"[a-f0-9]{16}", job):
        raise ValueError("invalid job")
    pending = root / "pending"
    pending.mkdir(mode=0o700, exist_ok=True)
    d = tempfile.mkdtemp(prefix=job + "-", dir=pending)
    try:
        yield d
    finally:
        try:
            snapshot(d, job, root / "runs")
        except Exception:
            logging.getLogger(__name__).exception(
                "Research archive failed, retained %s", d
            )
        else:
            import shutil

            shutil.rmtree(d, ignore_errors=True)
