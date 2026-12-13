"""Exercise the actual HTTP boundary and SQLite transactions without a live server."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier

import pytest

from city.db import DB
from city.runner import cycle, tick
from city.web import create

OWNER = "local-test-only"
HEADERS = {"X-City": "1"}


class Workspace:
    def __init__(self, path):
        self.store = DB(path)
        self.app = create(self.store, OWNER)
        self.app.config.update(TESTING=True, SERVER_NAME="localhost:7310")
        self.owner = self.login(OWNER)
        home = self.view()
        self.project = home["p"]
        self.channel = home["channel"][0]["id"]
        self.agent = next(m["who"] for m in home["member"] if m["who"] != "owner")

    def login(self, token):
        client = self.app.test_client()
        r = client.post("/api/login", headers=HEADERS, json={"token": token})
        assert r.status_code == 200, r.json
        return client

    def view(self, client=None, **params):
        r = (client or self.owner).get("/api/view", query_string=params)
        assert r.status_code == 200, r.json
        return r.json

    def do(self, op, client=None, status=200, **fields):
        payload = {"p": self.project, "c": self.channel, "op": op, **fields}
        r = (client or self.owner).post("/api/do", headers=HEADERS, json=payload)
        assert r.status_code == status, r.json
        return r.json

    def token(self, name):
        return self.do("passport", who=self.agent, session=name, days=1)["token"]

    def set_service(self, service):
        self.do("member", who=self.agent, role="研究員", service=service, active=True)

    def request(self, **fields):
        return self.do(
            "post", body="検証してください", mode="work", targets=[self.agent], **fields
        )


@pytest.fixture
def city(tmp_path, monkeypatch):
    for key in (
        "SLOP_CF_TEAM",
        "SLOP_CF_AUD",
        "SLOP_ORIGIN",
        "SLOP_R2_BUCKET",
        "SLOP_WORKERS",
    ):
        monkeypatch.delenv(key, raising=False)
    return Workspace(tmp_path)


def test_post_replay_persists_exactly_once(city):
    payload = {"body": "計測記録", "nonce": "post-01"}
    saved = city.do("post", **payload)
    assert city.do("post", city.login(OWNER), **payload) == saved
    city.do("post", status=409, body="書き換え", nonce="post-01")
    with city.store.open() as db:
        assert db.execute(
            "SELECT id,body FROM message WHERE body IN (?,?)", ("計測記録", "書き換え")
        ).fetchall() == [{"id": saved["id"], "body": "計測記録"}]


def test_passport_revoke_invalidates_cookie_and_bearer(city):
    token = city.token("worker")
    worker = city.login(token)
    visible = city.view(worker)
    assert visible["me"]["session"] == "worker"
    assert not visible["me"]["owner"]
    assert not {
        "passport",
        "service",
        "audit",
        "schedule",
        "system",
        "budget",
    }.intersection(visible)
    assert token not in str(city.view())
    city.do("post", worker, body="共有しました")
    city.do(
        "post", worker, status=403, body="他者の起動", mode="ask", targets=[city.agent]
    )
    city.do("passport", worker, status=403, who=city.agent, session="intruder")
    city.do("passport", status=400, who=city.agent, session="worker")
    city.do("revoke", id=city.view()["passport"][0]["id"])
    assert worker.get("/api/view").status_code == 401
    r = city.app.test_client().get(
        "/api/view", headers={"Authorization": "Bearer " + token}
    )
    assert r.status_code == 401


def test_other_project_data_and_files_are_scoped(city):
    worker = city.login(city.token("worker"))
    other = city.do("project", name="other-project")["id"]
    channel = city.view(p=other)["channel"][0]["id"]
    foreign = city.do("post", p=other, c=channel, body="sealed-result")["id"]
    upload = city.owner.post(
        "/api/upload",
        query_string={"p": other},
        headers=HEADERS,
        data={"file": (BytesIO(b"file contents"), "private.txt")},
    )
    assert upload.status_code == 200
    asset = upload.json["id"]
    path = f"/files/{asset}"
    with city.owner.get(path) as response:
        assert response.data == b"file contents"
    assert worker.get(path).status_code == 403
    visible = city.view(worker)
    assert [p["id"] for p in visible["projects"]] == [city.project]
    assert all(
        value not in str(visible) for value in (other, foreign, "sealed-result", asset)
    )
    assert worker.get("/api/view", query_string={"p": other}).status_code == 403
    city.do("post", worker, p=other, c=channel, body="cross-project", status=403)
    city.do("post", worker, blob=asset, body="cross-project asset", status=404)
    city.request(references=[foreign], status=404)
    assert not city.view()["job"]


def test_manual_claim_receives_full_selected_text_only(city):
    city.set_service("manual")
    worker = city.login(city.token("reader"))
    body = "始" + "実" * 59998 + "終"
    ref = city.do("post", body=body)["id"]
    extra = city.do("post", body="別")["id"]
    city.do("post", body=body + "超", status=400)
    before = city.view()["message"]
    city.request(references=[ref, extra], status=400)
    assert city.view()["message"] == before
    job = city.request(references=[ref, ref])["jobs"][0]
    context = city.do("claim", worker, id=job)["context"]
    assert context.count(body) == 1
    assert "別" not in context
    blind = city.request()["jobs"][0]
    city.do("claim",worker,id=blind,status=409)
    city.do("cancel",id=job)
    assert city.do("claim", worker, id=blind)["context"] == ""


def test_sessions_race_to_claim_then_complete_once(city):
    city.set_service("manual")
    sessions = [city.login(city.token(name)) for name in ("one", "two")]
    request = city.request()
    job = request["jobs"][0]
    start = Barrier(2)

    def claim(client):
        start.wait(timeout=10)
        return client.post(
            "/api/do",
            headers=HEADERS,
            json={"op": "claim", "p": city.project, "id": job},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(claim, sessions))
    codes = [r.status_code for r in responses]
    assert sorted(codes) == [200, 409]
    i = codes.index(200)
    winner, other = sessions[i], sessions[1 - i]
    report = {
        "id": job,
        "gen": responses[i].json["gen"],
        "result": "確認済み",
        "report": "report-1",
    }
    city.do("complete", other, status=409, **report)
    assert not city.do("complete", winner, **report)["duplicate"]
    assert city.do("complete", winner, **report)["duplicate"]
    city.do("complete", winner, status=409, **{**report, "result": "改変"})
    replies = [m for m in city.view()["message"] if m["parent"] == request["id"]]
    assert [m["body"] for m in replies] == ["確認済み"]


def test_expired_generation_rejects_late_completion(city):
    city.set_service("manual")
    worker = city.login(city.token("worker"))
    job = city.request()["jobs"][0]
    first = city.do("claim", worker, id=job)
    with city.store.open(True) as db:
        db.execute("UPDATE job SET deadline=0 WHERE id=?", (job,))
    second = city.do("claim", worker, id=job)
    assert second["gen"] == first["gen"] + 1
    city.do(
        "complete",
        worker,
        id=job,
        gen=first["gen"],
        result="stale",
        report="stale",
        status=409,
    )
    city.do(
        "complete",
        worker,
        id=job,
        gen=second["gen"],
        result="current",
        report="current",
    )


def test_schedule_skips_active_runs_and_resumes(city):
    city.set_service("manual")
    city.do(
        "schedule",
        who=city.agent,
        expr="* * * * *",
        zone="Asia/Tokyo",
        request="定期集計",
        artifact="v1",
        enabled=True,
    )
    due = city.view()["schedule"][0]["due"]
    with city.store.open(True) as db:
        tick(db, due - 1)
        assert not db.execute("SELECT id FROM job").fetchall()
        tick(db, due)
        tick(db, due + 60)
    (job,) = city.view()["job"]
    assert job["state"] == "queued"
    claim = city.do("claim", id=job["id"])
    with city.store.open(True) as db:
        tick(db, due + 120)
    assert len(city.view()["job"]) == 1
    city.do("complete", id=job["id"], gen=claim["gen"], result="完了", report="r1")
    with city.store.open(True) as db:
        tick(db, due + 180)
    view = city.view()
    assert [j["state"] for j in view["job"]] == ["done", "queued"]
    assert sum(m["session"] == "cron" for m in view["message"]) == 2
    assert view["schedule"][0]["due"] == due + 240


def test_demo_forks_once_and_posts_in_original_thread(city):
    city.set_service("local")
    request = city.request(fork=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for expected in (1, 2, 0):
            pending = cycle(city.store, pool, 2)
            assert len(pending) == expected
            for future in pending:
                future.result(timeout=10)
    view = city.view()
    assert len(view["job"]) == 3
    assert {j["state"] for j in view["job"]} == {"done"}
    assert len({j["session"] for j in view["job"]}) == 3
    children = [b for b in view["branch"] if b["parent"] == request["jobs"][0]]
    assert len(children) == 2 and all(b["allow_fork"] for b in children)
    assert sum(m["parent"] == request["id"] for m in view["message"]) == 3
    assert view["budget"]["used"] == 0


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {**HEADERS, "Origin": "https://untrusted.example"},
        {**HEADERS, "Sec-Fetch-Site": "cross-site"},
        {**HEADERS, "Sec-Fetch-Site": "same-site"},
        {**HEADERS, "Host": "invalid.example"},
    ],
)
def test_cookie_post_requires_local_origin_and_city_header(city, headers):
    payload = {"op": "post", "p": city.project, "c": city.channel, "body": "untrusted"}
    r = city.owner.post("/api/do", headers=headers, json=payload)
    assert r.status_code == 403
    assert all(m["body"] != "untrusted" for m in city.view()["message"])


def test_passport_expiration_and_seen_are_session_specific(city):
    a, b = [city.login(city.token(label)) for label in ("lane-a", "lane-b")]
    city.do("post", body="unread")
    city.do("seen", a)
    assert city.view(a)["seen"][0]["last"] > 0
    assert not city.view(b)["seen"]
    with city.store.open(True) as db:
        db.execute("UPDATE passport SET expires=0 WHERE session=?", ("lane-a",))
    assert a.get("/api/view").status_code == 401
    assert city.view(b)["me"]["session"] == "lane-b"


def test_pause_cancels_running_and_pending_reports(city):
    city.set_service("manual")
    worker = city.login(city.token("worker"))
    running = city.request()["jobs"][0]
    claim = city.do("claim", worker, id=running)
    city.request()
    city.do("settings", name="paused", slots=1, paused=True)
    assert [j["state"] for j in city.view()["job"]] == ["cancelled", "cancelled"]
    city.do(
        "complete",
        worker,
        id=running,
        gen=claim["gen"],
        report="late",
        result="old",
        status=409,
    )
    city.request(status=400)
