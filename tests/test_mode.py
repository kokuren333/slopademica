from tests.test_city import Workspace
from city.runner import directives
from city.db import get


def test_auto_and_manual(tmp_path):
    city = Workspace(tmp_path)
    city.set_service("manual")
    city.do("startup", current=True, default=False)
    assert city.view()["yolo"] and not city.view()["default_yolo"]
    city.do("rate", limit=1, seconds=60)
    worker = city.login(city.token("worker"))
    city.do("startup", worker, status=403, current=True, default=True)
    job = city.request()["jobs"][0]
    city.do("claim", worker, id=job)
    with city.store.open(True) as db:
        directives(
            db,
            get(db, "job", job),
            {},
            'progress\nAPPROVAL: {"question":"ok?","proposal":"plan","resume":"continue"}',
        )
    item = city.view()["approval"][0]
    assert item["state"] == "approved" and item["followup"]
    city.do("cancel", id=job)
    nextjob = item["followup"]
    claim = city.do("claim", worker, id=nextjob)
    city.do(
        "approval",
        worker,
        id=nextjob,
        gen=claim["gen"],
        question="?",
        proposal="b",
        resume="c",
    )
    assert city.view()["approval"][-1]["state"] == "pending"
