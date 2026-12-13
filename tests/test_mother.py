import json
import pytest
from tests.test_city import Workspace
from city import mother, runner, forge
from city.db import now, Problem, one, record, uid
from city.github import manifest


@pytest.fixture
def w(tmp_path):
    workspace = Workspace(tmp_path)
    with workspace.store.open(True) as db:
        db.execute("UPDATE service SET enabled=1 WHERE id='codex'")
    workspace.set_service("codex")
    return workspace


def pull(w, delta=0):
    with w.store.open(True) as db:
        return mother.claim(db, now() + delta)


def patrol(w, monkeypatch, tasks=(), note=None):
    r = pull(w)
    assert r

    def fake(service, *args):
        assert service["model"] == "gpt-6.3-astra" and service["effort"] == "high"
        return json.dumps(dict(summary="Synthetic progress", tasks=tasks, note=note))

    monkeypatch.setattr(runner, "run_model", fake)
    mother.run(w.store, r)


def test_idle_and_new_message(w, monkeypatch):
    assert pull(w) is None
    w.do("mother", enabled=True, minutes=3)
    patrol(w, monkeypatch, note=dict(title="fixture", body="observation"))
    v = w.view()
    assert v["mother"]["used"] == 1
    assert v["note"][-1]["who"] == v["message"][-1]["who"] == mother.BOT
    assert not pull(w, 185)
    w.do("post", body="New question")
    assert not pull(w, 190)
    assert pull(w, 400)
    assert not pull(w, 401)


def test_project_authority(w):
    guest = w.login(w.token("guest"))
    w.do("autonomy", enabled=True)
    w.do("mother", guest, status=403, enabled=True)
    assert "mother" not in w.view(guest)
    w.do("mother", minutes=0, status=400)
    w.do("mother", fanout=500, status=400)
    w.do("mother", cap=-2, status=400)
    assert not w.view()["mother"]["enabled"]


def test_late_result_after_stop(w, monkeypatch):
    w.do("mother", enabled=True)

    def cancel(*args):
        w.do("mother", stop=True)
        return '{"summary":"discard me"}'

    monkeypatch.setattr(runner, "run_model", cancel)
    mother.run(w.store, pull(w))
    v = w.view()
    assert not v["mother"]["enabled"]
    assert not any(m["who"] == mother.BOT for m in v["message"])


def test_budget_includes_coordinator(w, monkeypatch):
    w.do("mother", enabled=True, cap=1)
    patrol(w, monkeypatch, [dict(who=w.agent, task="check", why="skill")])
    assert not w.view()["job"]
    w.do("post", body="new request")
    assert not pull(w, 1000)
    assert w.view()["mother"]["used"] == 1


def test_one_wave_and_stop(w, monkeypatch):
    w.do("mother", enabled=True, fanout=1)
    task = dict(who=w.agent, task="check", why="expertise")
    patrol(w, monkeypatch, [task, task])
    assert len(w.view()["job"]) == 1
    assert not pull(w, 1000)
    w.do("mother", stop=True)
    assert w.view()["job"][0]["state"] == "cancelled"


def test_managed_result_no_recursive_delegation(w, monkeypatch):
    w.do("mother", enabled=True)
    w.do("startup", current=True, default=False)
    task = dict(who=w.agent, task="check", why="expertise")
    patrol(w, monkeypatch, [task])
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setattr(
        runner, "run_model", lambda *args: "report\nCONSULT: @ミオ extra"
    )
    with ThreadPoolExecutor(1) as pool:
        runner.cycle(w.store, pool, 1)[0].result()
    assert w.view()["mother"]["used"] == 2
    assert len(w.view()["job"]) == 1
    assert w.view()["job"][0]["state"] == "done"
    w.do("mother", enabled=True, minutes=2)
    r = pull(w, 180)
    assert r
    monkeypatch.setattr(
        runner,
        "run_model",
        lambda *a: json.dumps(
            {"summary": "summary", "tasks": [dict(task, task="do not repeat")]}
        ),
    )
    mother.run(w.store, r)
    assert len(w.view()["job"]) == 1


def test_invalid_response_halts(w, monkeypatch):
    w.do("mother", enabled=True)
    monkeypatch.setattr(runner, "run_model", lambda *a: "not JSON")
    mother.run(w.store, pull(w))
    assert not w.view()["mother"]["enabled"]
    assert not pull(w, 2000)


def test_development_order(w, monkeypatch):
    with w.store.open(True) as db:
        record(
            db, "github_repo", p=w.project, repo="sample/repo", repo_id="9", private=1
        )
    spec = dict(repo="sample/repo", task="Fix example", paths=["a.py"])
    w.do("mother", development=dict(spec, paths=["../bad.py"]), status=400)
    w.do("mother", development=spec)

    class Fake:
        repo_id = "9"
        private = True
        default = "main"

        def __init__(self, *args):
            pass

        def head(self):
            return "a" * 40

        def call(self, path):
            return {"tree": {"sha": "b" * 40}}

        def push(self, draft, author, others, guard):
            assert draft["branch"].startswith("slopademica/135himiko-")
            assert author is None
            guard()
            return "c" * 40, 7

    monkeypatch.setattr(forge, "Repo", Fake)
    monkeypatch.setattr(forge, "checkout", lambda *a: None)
    monkeypatch.setattr(
        forge,
        "test_tree",
        lambda root: 3 if (root / "a.py").read_text() == "x=1" else 0,
    )
    monkeypatch.setattr(runner, "run_model", lambda *a: '{"a.py":"x=1"}')
    mother.run(w.store, pull(w))
    assert w.view()["mother"]["history"][0]["pr"] == 7
    assert not pull(w, 1000)


def test_manifest_brand():
    name = manifest("http://localhost")["manifest"]["name"]
    assert "135himiko" in name and len(name) <= 34


def test_project_unlimited_still_obeys_shared_rate(w):
    w.do("budget", limit=-1, seconds=600)
    w.do("mother", cap=-1, enabled=True)
    assert w.view()["mother"]["cap"] == -1
    with w.store.open(True) as db:
        r = {"p": w.project, "cap": -1}
        assert mother.available(db, r) == float("inf")
        assert mother.available(db, {**r, "cap": 12}) == 12
    w.do("budget", limit=0, seconds=600)
    assert pull(w) is None


def test_command_parallel_with_patrol(w, monkeypatch):
    from city import mother_side

    w.do("mother", enabled=True)
    active = pull(w)
    assert active
    msg = w.do("post", body="@アマテラス 実験を割り振って")
    with w.store.open(True) as db:
        r = mother_side.claim(db, now())
        assert r and r["parent"] == msg["id"]
    plan = {
        "summary": "依頼します",
        "tasks": [{"who": w.agent, "task": "検算", "why": "条件を照合"}],
    }
    monkeypatch.setattr(runner, "run_model", lambda *args: json.dumps(plan))
    mother_side.run(w.store, r)
    with w.store.open() as db:
        assert (
            one(db, "SELECT ticket FROM mother WHERE p=?", w.project)["ticket"]
            == active["ticket"]
        )
        assert (
            one(db, "SELECT * FROM job WHERE origin LIKE 'himiko:command:%'")["who"]
            == w.agent
        )
        assert (
            one(db, "SELECT * FROM message WHERE parent=?", msg["id"])["who"]
            == mother.BOT
        )


def test_side_review_does_not_take_instructions(w, monkeypatch):
    from city import mother_side

    w.do("mother", enabled=True)
    w.do("post", body="確認", targets=[mother.BOT])
    with w.store.open(True) as db:
        mother_side.enqueue(
            db, w.project, w.channel, "", "trusted diff", 3, "b" * 40, "a" * 40
        )
        a = mother_side.claim(db, now())
        b = mother_side.claim(db, now())
        assert a["pr"] == 0 and b["pr"] == 3
        assert mother_side.claim(db, now()) is None
    monkeypatch.setattr(
        runner,
        "run_model",
        lambda *args: json.dumps({"approve": False, "reason": "保留"}),
    )
    mother_side.run(w.store, b)
    w.do("mother", stop=True)
    mother_side.run(w.store, a)
    with w.store.open() as db:
        assert (
            one(db, "SELECT status FROM mother_run WHERE id=?", b["id"])["status"]
            == "統合保留"
        )
        assert (
            one(db, "SELECT state FROM mother_side WHERE id=?", a["id"])["state"]
            == "cancelled"
        )


def test_followup_does_not_repeat(w, tmp_path):
    from city import mother_side

    w.do("mother", enabled=True)
    w.do("post", mode="ask", targets=[w.agent], body="研究")
    with w.store.open(True) as db:
        db.execute(
            "UPDATE job SET state='done', origin='himiko:origin',result=?",
            ("```lean\n" + "x" * 220 + "\n```",),
        )
    assert mother_side.remind(w.store, w.project, 1, tmp_path)
    with w.store.open(True) as db:
        db.execute("UPDATE job SET state='done' WHERE origin LIKE 'himiko:remind:%'")
    assert not mother_side.remind(w.store, w.project, 1, tmp_path)
