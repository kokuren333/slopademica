import hashlib
import json

import pytest

from city import github as gh
from city.db import Problem
from tests.test_city import HEADERS, Workspace


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    w = Workspace(tmp_path)
    w.set_service("manual")
    w.calls = []
    w.tip = "a" * 40
    w.repo = "example/demo"
    w.slug = "research-example"

    def request(path, token="", body=None, missing=False):
        w.calls.append((path, body))
        if path.startswith("/app-manifests/"):
            return dict(
                id=12,
                slug=w.slug,
                owner={"login": "example"},
                permissions=gh.PERMS,
                pem="fixture",
            )
        if path.endswith("/installation"):
            return {"id": 42}
        if path.endswith("access_tokens"):
            assert body["repositories"] == ["demo"]
            return {"token": "test-token"}
        if path == "/repos/" + w.repo:
            return dict(
                full_name=w.repo,
                archived=False,
                default_branch="main",
                private=True,
                id=7,
            )
        if path.endswith("/heads/main"):
            return {"object": {"sha": w.tip}}
        if "/git/commits/" in path:
            return {"tree": {"sha": "old"}}
        if path.endswith("/git/trees/old"):
            return {"tree": [dict(path="hello.py", mode="100644", size=10, sha="abc")]}
        if path.endswith("/git/blobs/abc"):
            return {"content": "cHJpbnQoMSkK"}
        if "/heads/slopademica/" in path:
            return None
        if path.endswith("/git/trees"):
            return {"sha": "newtree"}
        if path.startswith("/users/"):
            return {"id": 15}
        if path.endswith("/git/commits"):
            return {"sha": "newcommit"}
        if path.endswith("/git/refs"):
            return {}
        if "/pulls?" in path:
            return []
        if path.endswith("/pulls"):
            return {"number": 123}
        raise AssertionError(path)

    monkeypatch.setattr(gh, "api", request)
    monkeypatch.setattr(gh.jwt, "encode", lambda *a, **kw: "fake")

    def call(op, status=200, client=None, **kw):
        r = (client or w.owner).post(
            "/api/github", headers=HEADERS, json=dict(op=op, p=w.project, **kw)
        )
        assert r.status_code == status, r.json
        return r.json

    w.gh = call
    conf = call("register")
    assert "hook_attributes" not in conf["manifest"]
    assert (
        conf["manifest"]["public"] is False
        and conf["manifest"]["default_permissions"] == gh.PERMS
    )
    call("exchange", state="wrong", code="abcde", status=403)
    call("exchange", state=conf["state"], code="abcde")
    call("exchange", state=conf["state"], code="abcde", status=403)
    call("link", repo=w.repo)
    return w


def finished(w):
    response = w.gh(
        "work",
        who=w.agent,
        c=w.channel,
        request="update",
        path="hello.py",
        title="Update hello",
        confirm_repo=w.repo,
    )
    job = response["jobs"][0]
    worker = w.login(w.token("author"))
    claim = w.do("claim", worker, id=job)
    assert "print(1)" in claim["context"]
    w.do(
        "complete",
        worker,
        id=job,
        gen=claim["gen"],
        result="ok\n```python\nprint(2)\n```",
        report="done",
    )
    return job


def test_private_pr_review_permissions(workspace, monkeypatch):
    from city import lean_queue as queue

    w = workspace
    home = w.store.home
    receipts = home / "queue"
    receipts.mkdir()
    log = b"verify: OK"
    (home / "gate.log").write_bytes(log)
    head = "b" * 40
    receipt = {
        "head": head,
        "base": w.tip,
        "log": "gate.log",
        "digest": hashlib.sha256(log).hexdigest(),
    }
    (receipts / "1.json").write_text(json.dumps(receipt))
    api = gh.api
    reads = []

    def request(path, token="", body=None, missing=False):
        if "/pulls/" in path:
            reads.append(path)
            if path.endswith("/files?per_page=100"):
                return []
            return {
                "state": "open",
                "draft": False,
                "mergeable": True,
                "mergeable_state": "clean",
                "user": {"login": w.slug + "[bot]"},
                "head": {
                    "repo": {"full_name": w.repo},
                    "ref": "research/test",
                    "sha": head,
                },
                "base": {"repo": {"full_name": w.repo}, "ref": "main", "sha": w.tip},
            }
        return api(path, token, body, missing)

    monkeypatch.setattr(gh, "api", request)
    with w.store.open() as db:
        for key, value in {
            "home": home,
            "root": home,
            "queue": receipts,
            "db": db,
            "project": w.project,
            "name": w.repo,
        }.items():
            monkeypatch.setattr(queue, key, value, raising=False)
        queue.decide()
    assert reads == [
        "/repos/example/demo/pulls/1",
        "/repos/example/demo/pulls/1/files?per_page=100",
    ]
    assert [
        b["permissions"] for path, b in w.calls if path.endswith("/access_tokens")
    ] == [
        {"contents": "read"},
        {"contents": "read", "pull_requests": "read"},
    ]


def test_publish(workspace):
    w = workspace
    job = finished(w)
    preview = w.gh("preview", job=job)
    assert "+print(2)" in preview["diff"]
    w.gh("publish", job=job, signature="wrong", status=409)
    for _ in range(2):
        assert w.gh("publish", job=job, signature=preview["signature"])["pr"] == 123
    commits = [body for path, body in w.calls if path.endswith("/git/commits")]
    assert (
        len(commits) == 1
        and commits[0]["author"]["email"] == w.agent + "@slopademica.invalid"
    )
    assert commits[0]["committer"]["name"] == w.slug + "[bot]"
    assert next(body for path, body in w.calls if path.endswith("/git/refs"))[
        "ref"
    ].startswith("refs/heads/slopademica/")
    assert next(body for path, body in w.calls if path.endswith("/pulls"))["draft"]
    assert "fixture" not in json.dumps(w.gh("status"))


def test_conflict_and_access(workspace):
    w = workspace
    w.gh("status", client=w.login(w.token("outsider")), status=403)
    job = finished(w)
    preview = w.gh("preview", job=job)
    w.tip = "b" * 40
    w.gh("publish", job=job, signature=preview["signature"], status=409)
    assert not any(path.endswith("/git/refs") for path, body in w.calls)
    w.gh("unlink")
    w.gh("preview", job=job, status=400)


@pytest.mark.parametrize(
    "path",
    [
        "../foo",
        ".env",
        ".git/config",
        ".github/workflows/a.yml",
        "sub/key.pem",
        "a//b",
        "github-app.json",
    ],
)
def test_invalid_path(path):
    with pytest.raises(Problem):
        gh.validate_file(path)


def test_multiple_files(workspace):
    w = workspace
    job = w.gh(
        "work",
        who=w.agent,
        c=w.channel,
        request="update",
        paths=["hello.py", "tests/test_hello.py"],
        title="Update hello and tests",
        confirm_repo=w.repo,
    )["jobs"][0]
    worker = w.login(w.token("editor"))
    claim = w.do("claim", worker, id=job)
    w.do(
        "complete",
        worker,
        id=job,
        gen=claim["gen"],
        result="```file:hello.py\nprint(2)\n```\n```file:tests/test_hello.py\nassert True\n```",
        report="done",
    )
    preview = w.gh("preview", job=job)
    assert "tests/test_hello.py" in preview["diff"]
    w.gh("publish", job=job, signature=preview["signature"])
    tree = next(body for path, body in w.calls if path.endswith("/git/trees"))
    assert [e["path"] for e in tree["tree"]] == ["hello.py", "tests/test_hello.py"]
