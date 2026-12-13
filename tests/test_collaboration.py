"""Manual workers can consult peers and request bounded, non-blocking decisions."""

import pytest

from city import actions
from tests import test_city

city = test_city.city

QUESTION = {
    "question": "新版の集計を追加しますか？",
    "proposal": "元の計測値を保持したまま別表を作ります。",
    "resume": "新版の計測値を集計して別表にまとめてください。",
}


@pytest.fixture
def team(city: test_city.Workspace):
    city.set_service("manual")
    peers = [
        m["who"] for m in city.view()["member"] if m["who"] not in ("owner", city.agent)
    ][:4]
    city.do("member", who=peers[0], role="計測担当", service="manual", active=True)
    worker = city.login(city.token("lead"))
    job = city.request(fork=True)["jobs"][0]
    claim = city.do("claim", worker, id=job)
    return worker, {"id": job, "gen": claim["gen"]}, peers


def test_consults_chain_and_decisions_bypass_the_shared_rate_limit(city, team):
    worker, parent, peers = team
    city.do("rate", limit=2, seconds=60)
    task = "前月との差分だけを数えてください。"
    child = city.do("consult", worker, **parent, who=peers[0], request=task)["id"]
    city.do("claim", worker, id=child, status=403)
    token = city.do("passport", who=peers[0], session="reviewer")["token"]
    peer = city.login(token)
    claim = city.do("claim", peer, id=child)
    assert claim["who"] == peers[0]
    assert task in claim["request"]
    child_claim = {"id": child, "gen": claim["gen"]}
    grandchild = city.do(
        "consult", peer, **child_claim, who=peers[1], request="検算してください"
    )["id"]
    city.do("consult", worker, **parent, who=peers[2], request="追加調査", status=429)
    ticket = city.do("approval", peer, **child_claim, **QUESTION)["id"]
    followup = city.do(
        "decide", id=ticket, verdict="approved", reason="集計を進めてください。"
    )["id"]
    city.do(
        "complete",
        peer,
        **child_claim,
        report="peer-report",
        result="前月差は三件です。",
    )
    jobs = {j["id"]: j for j in city.view()["job"]}
    assert set(jobs) == {child, parent["id"], grandchild, followup}
    assert jobs[followup]["who"] == peers[0]
    assert jobs[grandchild]["who"] == peers[1]
    assert jobs[child]["state"] == "done"
    assert jobs[parent["id"]]["state"] == "running"


def test_four_distinct_peers_can_be_consulted_but_not_self(city, team):
    worker, parent, peers = team
    city.do("rate", limit=4, seconds=60)
    city.do(
        "consult",
        worker,
        **parent,
        who=city.agent,
        request="自分自身への依頼",
        status=400,
    )
    children = [
        city.do("consult", worker, **parent, who=who, request=f"試料{i}を確認")["id"]
        for i, who in enumerate(peers)
    ]
    assert len(set(children)) == 4
    assert {j["id"] for j in city.view()["job"]} == {parent["id"], *children}


def test_forks_share_quota_with_consults_and_rejected_batches_are_atomic(city, team):
    worker, parent, peers = team
    city.do("rate", worker, limit=999, seconds=60, status=403)
    city.do("rate", limit=2, seconds=60)
    city.do("consult", worker, **parent, who=peers[0], request="比較")
    city.do("fork", worker, **parent, parts=["分類", "照合"], status=429)
    assert len(city.view()["job"]) == 2
    child = city.do("fork", worker, **parent, parts=["分類"])
    assert len(child["jobs"]) == 1
    city.do("consult", worker, **parent, who=peers[1], request="追加比較", status=429)
    assert len(city.view()["job"]) == 3


@pytest.mark.parametrize("op", ["consult", "approval"])
def test_only_the_current_claim_holder_can_request_help(city, team, op):
    worker, parent, peers = team
    args = {"who": peers[0], "request": "差分を確認"} if op == "consult" else QUESTION
    other = city.login(city.token("other-lane"))
    city.do(op, other, **parent, **args, status=403)
    city.do(op, worker, id=parent["id"], gen=parent["gen"] + 1, **args, status=403)
    view = city.view()
    assert len(view["job"]) == 1
    assert not view["approval"]


@pytest.mark.parametrize("verdict", ["approved", "rejected"])
def test_owner_decision_resumes_only_approved_work_once(city, team, verdict):
    worker, parent, _ = team
    ticket = city.do("approval", worker, **parent, **QUESTION)["id"]
    city.do("approval", worker, **parent, **QUESTION, status=409)
    decision = {"id": ticket, "verdict": verdict, "reason": "実験計画を確認しました。"}
    city.do("decide", worker, **decision, status=403)
    # Pending approval must not occupy this persona after its current report.
    city.do(
        "complete",
        worker,
        **parent,
        report="progress",
        result="既存分の集計が完了しました。",
    )
    independent = city.request()["jobs"][0]
    claim = city.do("claim", worker, id=independent)
    city.do(
        "complete",
        worker,
        id=independent,
        gen=claim["gen"],
        report="second",
        result="別件完了",
    )
    (pending,) = city.view()["approval"]
    assert pending["id"] == ticket and pending["state"] == "pending"
    followup = city.do("decide", **decision)["id"]
    city.do("decide", **decision, status=409)
    current = city.view()
    assert [item["state"] for item in current["approval"]] == [verdict]
    new = [j for j in current["job"] if j["id"] not in (independent, parent["id"])]
    if verdict == "approved":
        (job,) = new
        assert job["id"] == followup
        assert job["who"] == city.agent and job["state"] == "queued"
        assert QUESTION["resume"] in job["request"]
    else:
        assert followup == ""
        assert not new


def test_project_switch_does_not_reset_rolling_dispatch_limit(city, team, monkeypatch):
    worker, parent, peers = team
    other = city.do("project", name="別の研究")["id"]
    channel = city.view(p=other)["channel"][0]["id"]
    city.do(
        "member", p=other, who=city.agent, role="再現", service="manual", active=True
    )
    token = city.do("passport", p=other, who=city.agent, session="alternate")["token"]
    second = city.login(token)
    request = city.request(p=other, c=channel)
    job = request["jobs"][0]
    claim = city.do("claim", second, p=other, id=job)
    help_args = {
        "p": other,
        "c": channel,
        "id": job,
        "gen": claim["gen"],
        "who": peers[2],
        "request": "条件を照合",
    }
    now = actions.now()
    monkeypatch.setattr(actions, "now", lambda: now)
    city.do("rate", limit=2, seconds=60)
    city.do("consult", worker, **parent, who=peers[0], request="入力の確認")
    now += 30
    city.do("consult", worker, **parent, who=peers[1], request="出力の確認")
    now += 29
    city.do("consult", second, **help_args, status=429)
    now += 1
    city.do("consult", second, **help_args)
    city.do("consult", worker, **parent, who=peers[3], request="対照の確認", status=429)


def test_forks_can_themselves_delegate(city, team):
    worker, parent, _ = team
    city.do("rate", limit=5, seconds=60)
    children = city.do(
        "fork", worker, **parent, parts=["計測", "再現", "整理", "比較"]
    )["jobs"]
    assert len(children) == 4
    child = city.do("claim", worker, id=children[0])
    grandchild = city.do(
        "fork", worker, id=child["id"], gen=child["gen"], parts=["計器を選定"]
    )["jobs"]
    assert len(grandchild) == 1
    assert city.view()["rate"]["used"] == 5
