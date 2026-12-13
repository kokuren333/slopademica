"""Local operator worker. Opt-in Linux example for additive Lean regression tests."""

import base64
import hashlib
import json
import os
import re
import sqlite3
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from city.bridge import call
from city.db import Problem, require
from city.github import Repo, safe_content, validate_repo
from city.integrate import merge
from city.research_archive import configured

private_id = ""
first_job = 0
checkout = None


def configure():
    global home, root, project, name, archive, queue, db, channel, lean
    global private_id, first_job, checkout
    os.umask(0o077)
    home = Path(os.getenv("SLOP_HOME", Path.home() / ".slopademica"))
    project = os.environ["RESEARCH_PROJECT"]
    name = os.environ["RESEARCH_REPO"]
    validate_repo(name)
    lean = Path(os.environ["RESEARCH_LEAN"]).resolve(strict=True)
    private_id = os.getenv("RESEARCH_PRIVATE_ID", "")
    first_job = 0
    checkout = None
    source = name
    if private_id:
        require(private_id.isdecimal())
        first_job = int(os.environ["RESEARCH_PRIVATE_FROM"])
        require(first_job > 0)
        checkout = Path(os.environ["RESEARCH_PRIVATE_CHECKOUT"])
        require(checkout.is_absolute() and (checkout / ".git").is_dir())
        source = os.getenv("RESEARCH_ARCHIVE_SOURCE", name)
    archive = configured(project, source)
    if not archive:
        raise ValueError("Archive opt-in missing")
    root = archive / ("private-" + private_id) if private_id else archive
    root.mkdir(exist_ok=True)
    queue = root / "queue"
    queue.mkdir(exist_ok=True)
    db = sqlite3.connect((home / "city.db").resolve().as_uri() + "?mode=ro", uri=True)
    channel = db.execute("select c from mother where p=?", (project,)).fetchone()[0]
    os.environ.update(
        SLOP_URL="http://127.0.0.1:" + str(int(os.environ["RESEARCH_PORT"])),
        SLOP_TOKEN_FILE=str(home / "owner.key"),
    )


def check_target(repo):
    require(repo.default == "main" and repo.private == bool(private_id))
    if private_id:
        require(repo.repo_id == private_id)
    require(
        db.execute(
            "select 1 from mother m join project p on p.id=m.p join github_repo g on g.p=p.id "
            "where p.id=? and p.paused=0 and m.enabled=1 and g.repo=? and g.repo_id=? and g.private=?",
            (project, name, repo.repo_id, int(repo.private)),
        ).fetchone(),
        "Research target changed",
    )


def sync_private():
    """Keep the operator-provided clean main checkout current, fast-forward only."""
    reader = Repo(home / "github-app.json", name)
    check_target(reader)
    base = reader.head()

    def git(*args, **kw):
        return run("git", "-C", checkout, *args, **kw)

    require(git("symbolic-ref", "--short", "HEAD") == "main")
    require(not git("status", "--porcelain"))
    if git("rev-parse", "HEAD") != base:
        # Limit authentication to this HTTPS fetch. No credentials in URLs,
        # arguments, persistent remotes, verification trees or child test jobs.
        auth = base64.b64encode(("x-access-token:" + reader.token).encode()).decode()
        git(
            "--config-env=http.https://github.com/.extraHeader=RESEARCH_AUTH",
            "-c",
            "http.followRedirects=false",
            "-c",
            "credential.helper=",
            "fetch",
            "--no-tags",
            "--no-recurse-submodules",
            "https://github.com/" + name + ".git",
            "refs/heads/main",
            env={
                "PATH": os.defpath,
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_TERMINAL_PROMPT": "0",
                "RESEARCH_AUTH": "Authorization: Basic " + auth,
            },
        )
        require(git("rev-parse", "FETCH_HEAD") == base)
        git("merge", "--ff-only", base)
    require(git("rev-parse", "HEAD") == base)


def post(body):
    call(project, {"op": "post", "c": channel, "body": body})


def run(*args, **kw):
    return sp.check_output(args, stderr=sp.STDOUT, timeout=90, **kw).decode().strip()


def put(file, data):
    t = file.with_suffix(".tmp")
    t.write_text(json.dumps(data, indent=2))
    t.replace(file)


def gate(d, log):
    cmd = [
        "bwrap",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--ro-bind",
        str(lean),
        "/lean",
        "--bind",
        str(d),
        "/src",
        "--chdir",
        "/src",
        "--clearenv",
        "--setenv",
        "PATH",
        "/lean/bin:/usr/bin:/bin",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--setenv",
        "LEAN_NUM_THREADS",
        "4",
        "--setenv",
        "VERIFY_NO_CACHE",
        "1",
        "--setenv",
        "VERIFY_JOBS",
        "8",
        "bash",
        "scripts/verify.sh",
    ]
    with log.open("wb") as f:
        sp.run(cmd, check=True, stdout=f, stderr=sp.STDOUT, timeout=2700)
    if not log.read_text().rstrip().endswith("verify: OK"):
        raise ValueError("incomplete verification")


def decide():
    from city.db import DB
    from city.mother_side import enqueue

    store = DB(home)
    for f in sorted(queue.glob("*.json")):
        if not f.stem.isdecimal():
            continue
        number = int(f.stem)
        receipt = json.loads(f.read_text())
        if receipt.get("merged") or receipt.get("held"):
            continue
        head, base = receipt["head"], receipt["base"]
        content = (root / receipt["log"]).read_bytes()
        if hashlib.sha256(content).hexdigest() != receipt[
            "digest"
        ] or not content.rstrip().endswith(b"verify: OK"):
            continue
        row = db.execute(
            "select m.status from mother_side s join mother_run m on s.id=m.id where s.p=? and s.pr=? and s.sha=? and s.base=? order by s.rowid desc limit 1",
            (project, number, head, base),
        ).fetchone()
        if not row:
            if db.execute(
                "select 1 from mother_side where p=? and pr=? and sha=? and state in ('queued','running')",
                (project, number, head),
            ).fetchone():
                continue
            repo = Repo(home / "github-app.json", name, read_pulls=True)
            check_target(repo)
            from city.integrate import verify

            verify(repo, name, number, head, base)
            diff = repo.call(f"/pulls/{number}/files?per_page=100")
            if (
                not diff
                or len(diff) > 3
                or not all(
                    x.get("patch")
                    and x["deletions"] == 0
                    and re.fullmatch(r"tests/[A-Za-z0-9_]+\.lean", x["filename"])
                    and sum(l.startswith("+") for l in x["patch"].splitlines())
                    == x["additions"]
                    for x in diff
                )
            ):
                continue
            summary = [
                l
                for l in content.decode().splitlines()
                if l.startswith(
                    (
                        "Ran ",
                        "status:",
                        "Build completed",
                        "cache: tests",
                        "axiom audit:",
                        "verify: OK",
                    )
                )
            ]
            data = {
                "repo": name,
                "pr": number,
                "head": head,
                "base": base,
                "verification": "clean checkout, VERIFY_NO_CACHE=1 bash scripts/verify.sh exit 0",
                "digest": receipt["digest"],
                "log": summary,
                "diff": [(x["filename"], x["patch"]) for x in diff],
            }
            with store.open(True) as con:
                enqueue(
                    con,
                    project,
                    channel,
                    "",
                    json.dumps(data, ensure_ascii=False),
                    number,
                    head,
                    base,
                )
            return
        if row[0] in ("統合保留", "停止", "失敗", "期限切れ"):
            receipt["held"] = row[0]
            put(f, receipt)
            continue
        if row[0] != "統合承認":
            continue
        check_target(Repo(home / "github-app.json", name))
        result = merge(
            db, home, project, name, number, head, base, private=bool(private_id)
        )
        receipt["merged"] = result
        put(f, receipt)
        post(
            f"PR #{number} を135himiko判定で統合済み。main {result}。次回は最新mainを基準にする。"
        )
        return


def candidate(job, path):
    src = path.read_bytes()
    key = hashlib.sha256(src).hexdigest()
    marker = queue / (key + ".state")
    if marker.exists() or len(src) > 60000:
        return
    if not db.execute(
        "select 1 from job where p=? and id=? and origin like 'himiko:%' and state='done' and rowid>=?",
        (project, job, first_job),
    ).fetchone():
        return
    manifest = json.loads((path.parents[2] / "sha256.json").read_text())
    if manifest.get("deliverables/candidate.patch") != key:
        return
    if (
        key
        not in db.execute(
            "select result from job where p=? and id=?", (project, job)
        ).fetchone()[0]
    ):
        return
    repo = Repo(home / "github-app.json", name)
    check_target(repo)
    base = repo.head()
    log = queue / (key + ".log")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        d = Path(tmp) / "checkout"
        run(
            "git",
            "clone",
            "--depth=1",
            "--no-tags",
            "--no-local",
            str(checkout) if private_id else "https://github.com/" + name + ".git",
            str(d),
        )

        def git(*args, **kw):
            return run("git", "-C", d, *args, **kw)

        if git("rev-parse", "HEAD") != base:
            return
        try:
            git("apply", "--index", "--whitespace=error", "-", input=src)
            changes = []
            for line in git("diff", "--cached", "--numstat").splitlines():
                _added, removed, file = line.split("\t")
                if removed != "0" or not re.fullmatch(
                    r"tests/[A-Za-z0-9_]+\.lean", file
                ):
                    raise ValueError("only additive Lean tests")
                if (
                    not git("ls-files", "-s", file).startswith("100644 ")
                    or (d / file).is_symlink()
                ):
                    raise ValueError("mode")
                text = safe_content((d / file).read_text())
                if re.search(
                    r"(/home/|/tmp/|PRIVATE KEY|@\w+\.|https?://(?!github.com/))", text
                ):
                    raise ValueError("private data check")
                if private_id and re.search(
                    r"(?i)(?:[\w.+-]+@[\w.-]+\.[a-z]{2,}|~/|/users/|[a-z]:\\users\\|https?://)",
                    text,
                ):
                    raise ValueError("private data check")
                changes.append(
                    {"path": file, "mode": "100644", "type": "blob", "content": text}
                )
            if not 1 <= len(changes) <= 3:
                raise ValueError("file count")
            gate(d, log)
        except (sp.SubprocessError, ValueError, Problem) as e:
            marker.write_text("review required " + type(e).__name__)
            post(f"候補 {key} は自動検証対象外または検証失敗。PR作成を保留。")
            return
    if repo.head() != base:
        return
    branch = "research/lean-" + key[:16]
    title = "Add verified Lean regression coverage for " + changes[0]["path"]
    repo = Repo(home / "github-app.json", name, True)
    check_target(repo)
    tree = repo.call("/git/commits/" + base)["tree"]["sha"]
    sha, num = repo.push(
        {
            "repo": name,
            "base": base,
            "branch": branch,
            "title": title,
            "tree": tree,
            "changes": changes,
            "created": int(path.stat().st_mtime),
            "default_branch": "main",
        },
        None,
        [],
        guard=lambda: check_target(repo),
        review_ready=True,
    )
    put(
        queue / f"{num}.json",
        {
            "head": sha,
            "base": base,
            "log": str(log.relative_to(root)),
            "digest": hashlib.sha256(log.read_bytes()).hexdigest(),
        },
    )
    post(
        f"クリーン検証済み https://github.com/{name}/pull/{num} base {base} head {sha}。統合審査担当が差分と検証記録を確認します。"
    )
    marker.write_text(str(num))


def awaiting_review():
    for receipt in queue.glob("*.json"):
        if receipt.stem.isdecimal():
            data = json.loads(receipt.read_text())
            if not data.get("merged") and not data.get("held"):
                return True
    return False


def main():
    configure()
    if not db.execute(
        "select 1 from mother m join project p on p.id=m.p join github_repo g on g.p=p.id where p.id=? and p.paused=0 and m.enabled=1 and g.repo=?",
        (project, name),
    ).fetchone():
        sys.exit()
    decide()
    if private_id:
        sync_private()
    if os.getenv("RESEARCH_REMIND_FROM"):
        from city.db import DB
        from city.mother_side import remind

        remind(
            DB(home),
            project,
            max(first_job, int(os.environ["RESEARCH_REMIND_FROM"])),
            archive,
            checkout=checkout,
        )
    if awaiting_review():
        return
    for path in sorted(
        (archive / "runs").glob("*/*/files/deliverables/candidate.patch")
    ):
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 60000:
            candidate(path.parents[3].name, path)
            if awaiting_review():
                break


if __name__ == "__main__":
    main()
