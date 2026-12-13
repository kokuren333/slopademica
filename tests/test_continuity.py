import pytest
from city import runner
from tests.test_city import Workspace
from concurrent.futures import ThreadPoolExecutor


@pytest.fixture
def city(tmp_path):
    return Workspace(tmp_path)


def drain(city, free=8):
    with ThreadPoolExecutor(free) as pool:
        jobs = runner.cycle(city.store, pool, free)
        for job in jobs:
            job.result()
        return len(jobs)


def test_project_guest_continuity_and_parallel_forks(city, monkeypatch):
    answers = {}

    def reply(s, who, role, request, b):
        answers[request] = b["memory"]
        return request + " result"

    monkeypatch.setattr(runner, "run_model", reply)
    city.do("memory", who=city.agent, body="main only")

    def request(body, **kw):
        return city.do("post", body=body, targets=[city.agent], mode="ask", **kw)

    request("before")
    request("after")
    city.do("split", who=city.agent, parts=["fork A", "fork B"])
    assert drain(city) == 3
    assert answers == {"before": "main only", "fork A": "", "fork B": ""}
    assert (
        drain(city) == 1
        and "before result" in answers["after"]
        and "fork A" not in answers["after"]
    )
    a = [t["session"] for t in city.view()["job"] if t["origin"] != "fork"]
    assert a[0] == a[1]
    p = city.do("project", name="Demo")["id"]
    alt = city.view(p=p)
    assert len(alt["member"]) == 1
    request("outside", p=p, c=alt["channel"][0]["id"])
    assert drain(city) == 1 and answers["outside"] == ""
    assert len(city.view(p=p)["member"]) == 1


@pytest.mark.parametrize("valid", [True, False])
def test_delegation(city, monkeypatch, valid):
    calls = []

    def reply(s, who, role, request, b):
        calls.append(s["id"])
        if b.get("plan"):
            return 'LUNA: [{"task":"extract","goal":"names","text":"apples"}]'
        if s["id"] == "luna":
            assert "hidden" not in request
            return (
                '[{"quote":"apples","label":"fruit"}]'
                if valid
                else '[{"quote":"pears","label":"fruit"}]'
            )
        assert ("fruit" in b["review"]) == valid
        return "final"

    monkeypatch.setattr(runner, "run_model", reply)
    with city.store.open(True) as db:
        db.execute("UPDATE service SET enabled=1 WHERE id IN ('codex','luna')")
    city.set_service("codex")
    city.do("post", body="hidden apples", mode="work", targets=[city.agent])
    drain(city)
    state = city.view()
    assert calls == ["codex", "luna", "codex"]
    assert state["job"][0]["result"] == "final"
    assert state["budget"]["used"] == 3 and len(state["delegation"]) == 1


def test_split_replay_and_restrictions(city):
    d = dict(parts=["a", "b"], who=city.agent, nonce="split")
    city.do("split", city.login(city.token("read")), status=403, **d)
    r = city.do("split", **d)
    assert r == city.do("split", **d)
    assert drain(city) == 2
    assert all(t["msg"] and t["parent"] == r["id"] for t in city.view()["branch"])
    city.do("split", status=429, who=city.agent, parts=["x"] * 11)
