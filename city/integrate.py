"""Operator-only GitHub integration. Never expose these operations as agent tools."""

import argparse
import os
import re
import sqlite3
from pathlib import Path

from .db import require
from .github import Repo, api


def authorized(db, project, name, pr, head, base):
    row = db.execute(
        """select g.repo_id,m.status,s.sha,s.base from github_repo g
        join project p on p.id=g.p join mother h on h.p=g.p
        join mother_side s on s.p=g.p join mother_run m on m.id=s.id and m.p=s.p
        where g.p=? and g.repo=? and p.paused=0 and h.enabled=1 and s.pr=?
        order by s.rowid desc limit 1""",
        (project, name, pr),
    ).fetchone()
    require(
        row and row[1:] == ("統合承認", head, base),
        "統合審査の承認と検証対象が一致しません",
    )
    return str(row[0])


def verify(repo, name, number, head, base):
    data = repo.call(f"/pulls/{number}")
    require(
        data["state"] == "open"
        and not data["draft"]
        and data["user"]["login"] == repo.bot
        and data["base"]["repo"]["full_name"] == name
        and data["head"]["repo"]["full_name"] == name
        and data["head"]["ref"].startswith("research/")
        and data["base"]["ref"] == repo.default
        and data["head"]["sha"] == head
        and data["base"]["sha"] == base
        and data["mergeable"] is True
        and data["mergeable_state"] == "clean",
        "対象、検証版、またはマージ条件が一致しません",
    )
    require(repo.head() == base, "基準変更のため再検証が必要です")


def merge(db, home, project, name, number, head, base, *, private=None):
    require(number > 0 and all(re.fullmatch("[0-9a-f]{40}", x) for x in (head, base)))
    rid = authorized(db, project, name, number, head, base)
    repo = Repo(home / "github-app.json", name, True)
    require(repo.repo_id == rid)
    if private is not None:
        require(repo.private == private)
    verify(repo, name, number, head, base)
    require(authorized(db, project, name, number, head, base) == rid)
    result = api(
        repo.base + f"/pulls/{number}/merge",
        repo.token,
        {"sha": head, "merge_method": "merge"},
        method="PUT",
    )
    require(result.get("merged") is True, "GitHub did not merge")
    return result["sha"]


def main():
    parser = argparse.ArgumentParser(
        description="Merge a verified research PR after 135himiko approval"
    )
    for arg in ("project", "repo", "pr", "verified-head", "verified-base"):
        parser.add_argument("--" + arg, required=True, type=int if arg == "pr" else str)
    a = parser.parse_args()
    home = Path(os.getenv("SLOP_HOME", Path.home() / ".slopademica"))
    with sqlite3.connect(
        (home / "city.db").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        print(
            merge(db, home, a.project, a.repo, a.pr, a.verified_head, a.verified_base)
        )


if __name__ == "__main__":
    main()
