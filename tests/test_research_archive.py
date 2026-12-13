import hashlib
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from city.db import Problem
from city.integrate import authorized, verify
from city.research_archive import configured, workspace


def test_archive(tmp_path, monkeypatch):
    p = "a" * 16
    job = "b" * 16
    monkeypatch.setenv("SLOP_RESEARCH_ARCHIVE", str(tmp_path))
    root = tmp_path / p
    root.mkdir()
    assert configured(p, "org/lab") is None
    (root / "repository").write_text("org/lab\n")
    assert configured(p, "org/other") is None
    assert configured(p, "org/lab") == root
    with pytest.raises(RuntimeError), workspace(job, root) as d:
        out = Path(d) / "deliverables"
        out.mkdir()
        (out / "test.lean").write_text("example : True := trivial")
        (out / ".git").mkdir()
        (out / ".git" / "config").write_text("ignored")
        if hasattr(Path, "symlink_to"):
            try:
                (out / "skip").symlink_to(root / "repository")
            except OSError:
                pass
        raise RuntimeError
    manifest = next((root / "runs" / job).glob("*/sha256.json"))
    assert json.loads(manifest.read_text()) == {
        str(Path("deliverables/test.lean")): hashlib.sha256(
            b"example : True := trivial"
        ).hexdigest()
    }
    assert not Path(d).exists()
    with workspace(job, None) as untracked:
        assert Path(untracked).exists()
    assert not Path(untracked).exists()


def test_decision():
    db = sqlite3.connect(":memory:")
    db.executescript("""
    CREATE TABLE github_repo(p,repo,repo_id);
    CREATE TABLE project(id,paused);
    CREATE TABLE mother(p,enabled);
    CREATE TABLE mother_run(p,id,status);
    CREATE TABLE mother_side(p,id,pr,sha,base);
    INSERT INTO mother_side VALUES ('p','k',1,'abc','b');
    INSERT INTO github_repo VALUES ('p','o/r','42');
    INSERT INTO project VALUES ('p',0);
    INSERT INTO mother VALUES ('p',1);
    INSERT INTO mother_run VALUES ('p','k','統合承認');
    """)
    assert authorized(db, "p", "o/r", 1, "abc", "b") == "42"
    with pytest.raises(Problem):
        authorized(db, "p", "o/r", 1, "other", "b")
    db.execute("update mother_run set status='統合保留'")
    with pytest.raises(Problem):
        authorized(db, "p", "o/r", 1, "abc", "b")


def test_pr_checks():
    data = {
        "state": "open",
        "draft": False,
        "user": {"login": "app[bot]"},
        "head": {"repo": {"full_name": "o/r"}, "ref": "research/test", "sha": "h"},
        "base": {"repo": {"full_name": "o/r"}, "ref": "main", "sha": "b"},
        "mergeable": True,
        "mergeable_state": "clean",
    }
    repo = SimpleNamespace(
        bot="app[bot]", default="main", call=lambda _: data, head=lambda: "b"
    )
    verify(repo, "o/r", 1, "h", "b")
    for key, bad in [
        ("draft", True),
        ("mergeable", None),
        ("mergeable_state", "blocked"),
        ("user", {"login": "other"}),
    ]:
        old = data[key]
        data[key] = bad
        with pytest.raises(Problem):
            verify(repo, "o/r", 1, "h", "b")
        data[key] = old
    with pytest.raises(Problem):
        verify(repo, "o/r", 1, "h", "moved")


def test_serial_review(tmp_path, monkeypatch):
    from city import lean_queue

    monkeypatch.setattr(lean_queue, "queue", tmp_path, raising=False)
    assert not lean_queue.awaiting_review()
    record = tmp_path / "1.json"
    record.write_text("{}")
    assert lean_queue.awaiting_review()
    for key in ("held", "merged"):
        record.write_text(json.dumps({key: True}))
        assert not lean_queue.awaiting_review()
