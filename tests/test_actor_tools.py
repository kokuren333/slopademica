import pytest
from city import runner
from city.db import Problem, get
from city.actions import take
from city.research_tools import run_actions
from tests.test_city import Workspace


def test_scoped_runner_actions(tmp_path, monkeypatch):
    w = Workspace(tmp_path)
    w.do("autonomy", enabled=True)
    jid = w.request()["jobs"][0]
    with w.store.open(True) as db:
        j = take(db, w.project, get(db, "job", jid), "auto:fixture")
        s = get(db, "service", j["service"])
        person = get(db, "person", j["who"])
    with pytest.raises(Problem):
        run_actions(
            w.store,
            j,
            [{"op": "channel", "name": "rollback"}, {"op": "startup", "current": True}],
        )
    assert not any(c["name"] == "rollback" for c in w.view()["channel"])

    def first(*args):
        assert "CITY:" in args[-1]["tools"]
        return 'CITY: [{"op":"channel","name":"fixture"},{"op":"post","c":"#fixture","body":"Synthetic result"},{"op":"memory","body":"context"},{"op":"note","title":"Verification","body":"observed example"},{"op":"search","kind":"note","q":"Verification"}]'

    def last(*args):
        assert "observed example" in args[-1]["context"]
        return "Completed"

    monkeypatch.setattr(runner, "research", first)
    monkeypatch.setattr(runner, "run_model", last)
    runner.process(w.store, j, s, person, "tester")
    view = w.view()
    assert view["job"][-1]["result"] == "Completed"
    assert view["note"][-1]["who"] == w.agent
    assert view["memory"][-1]["who"] == w.agent
    assert view["message"][-2]["body"] == "Synthetic result"
    with pytest.raises(Problem):
        run_actions(w.store, j, [{"op": "channel", "name": "expired"}])
