from tests.test_city import Workspace
from city.actions import reserve_rate, continuity


def test_experience_and_acceptance(tmp_path):
    w = Workspace(tmp_path)
    w.set_service("manual")
    worker = w.login(w.token("research"))
    w.do("startup", current=True, default=True)
    w.do("rate", limit=-1, seconds=600)
    w.do("budget", limit=-1)
    w.do("briefing", body="Verify the synthetic fixture")
    with w.store.open(True) as db:
        reserve_rate(db, 100)
    for i in [*range(14), 13]:
        job = w.do(
            "post", body=f"試験{i}での違いを調べる", targets=[w.agent], mode="work"
        )["jobs"][0]
        claim = w.do("claim", worker, id=job)
        assert "synthetic" in claim["briefing"]
        w.do(
            "complete",
            worker,
            id=job,
            gen=claim["gen"],
            report=f"report-{job}",
            result="検証の結果、合成データを使うと再現しました。" * 30,
        )
    view = w.view()
    assert view["rate"]["limit"] == view["budget"]["limit"] == -1
    assert len(view["experience"]) == 12
    assert all(len(t["body"]) <= 220 for t in view["experience"])
    assert len(view["judgment"]) == 15 and view["judgment"][-1]["reason"].startswith(
        "--yolo"
    )
    assert view["experience"][0]["job"] == job
    with w.store.open() as db:
        assert "経験メモ" in continuity(db, view["job"][-1])
        assert not continuity(db, dict(view["job"][-1], origin="fork"))
    w.do("forget", worker, who=w.agent, id=job, status=403)
    w.do("forget", who=w.agent, id=job)
    assert len(w.view()["experience"]) == 11
    old = w.view()["experience"][0]["job"]
    w.do("judge", id=old, artifact="v1", verdict="fail", reason="invalid")
    assert len(w.view()["experience"]) == 10
    second = w.do("project", name="Separate")["id"]
    assert not w.view(p=second)["experience"]
