from tests.test_city import Workspace, HEADERS
from tests.test_storage import Bucket
from city.archive import archive, warm
from city.db import now, Problem
from city.runner import cycle
from concurrent.futures import ThreadPoolExecutor
import pytest


class Files(Bucket):
    def put_object(self, Bucket, Key, Body):
        self.objects[Key] = Body


def old(city):
    with city.store.open(True) as db:
        db.execute("update message set created=?", (now() - 91 * 86400,))
        db.execute(
            "update job set created=?,finished=?",
            (now() - 91 * 86400, now() - 91 * 86400),
        )


def test_thread(tmp_path, monkeypatch):
    city = Workspace(tmp_path)
    files = Files()
    text = "初期案" * 200 + "末尾"
    root = city.do("post", body=text, mode="work", targets=[city.agent])["id"]
    old(city)
    assert not archive(city.store, files, "b")
    with ThreadPoolExecutor(1) as pool:
        for f in cycle(city.store, pool, 1):
            f.result()
    assert not archive(city.store, files, "b")
    old(city)
    assert archive(city.store, files, "b", dry=True) == 1 and not files.objects
    assert archive(city.store, files, "b") == 1
    assert archive(city.store, files, "b") == 0
    assert len(city.view()["job"][0]["request"]) == 161
    city.request(references=[root], status=409)
    key, body = next(iter(files.objects.items()))
    files.objects[key] = b"damaged"
    with pytest.raises(Problem):
        warm(city.store, city.project, root, files, "b")
    assert len(city.view()["archives"]) == 1
    files.objects[key] = body
    monkeypatch.setenv("SLOP_R2_BUCKET", "b")
    monkeypatch.setattr("city.web.remote_store", lambda: files)
    client = city.login(city.token("guest"))
    path = "/api/restore-thread"
    assert (
        client.post(
            path, json={"p": "other", "root": root}, headers=HEADERS
        ).status_code
        == 403
    )
    assert client.post(
        path, json={"p": city.project, "root": root}, headers=HEADERS
    ).json["restored"]
    assert city.view()["job"][0]["request"] == text
    assert not archive(city.store, files, "b")
    city.request(references=[root])


def test_failed_check_preserves_body(tmp_path):
    city = Workspace(tmp_path)
    files = Files()
    text = "test" * 400
    city.do("post", body=text)
    old(city)
    files.put_object = lambda **kw: None
    with pytest.raises(KeyError):
        archive(city.store, files, "b")
    assert city.view()["message"][-1]["body"] == text
    assert not city.view()["archives"]


def test_new_reply_during_upload(tmp_path):
    city = Workspace(tmp_path)
    files = Files()
    root = city.do("post", body="test" * 400)["id"]
    old(city)

    def upload(**kwargs):
        Files.put_object(files, **kwargs)
        city.do("post", body="reopened", parent=root)

    files.put_object = upload
    assert archive(city.store, files, "b") == 0
    assert len(city.view()["message"][-2]["body"]) == 1600


def test_pending_decision(tmp_path):
    city = Workspace(tmp_path)
    city.set_service("manual")
    job = city.request()["jobs"][0]
    worker = city.login(city.token("worker"))
    gen = city.do("claim", worker, id=job)["gen"]
    city.do(
        "approval",
        worker,
        id=job,
        gen=gen,
        question="Proceed?",
        proposal="a",
        resume="b",
    )
    city.do("complete", worker, id=job, gen=gen, result="ready", report="demo")
    old(city)
    assert archive(city.store, Files(), "b") == 0
