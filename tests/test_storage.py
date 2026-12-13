from city.storage import restore, snapshot, sync
from city.db import DB, Problem
from tests.test_city import Workspace, HEADERS
from pathlib import Path
import pytest
from io import BytesIO
from botocore.response import StreamingBody


class Bucket:
    def __init__(self):
        self.objects = {}

    def upload_file(self, file, bucket, key):
        self.objects[key] = Path(file).read_bytes()

    def download_file(self, bucket, key, file):
        Path(file).write_bytes(self.objects[key])

    def get_object(self, Bucket, Key):
        data = self.objects[Key]
        return {"Body": StreamingBody(BytesIO(data), len(data))}


def test_roundtrip(tmp_path, monkeypatch):
    monkeypatch.delenv("SLOP_R2_BUCKET", raising=False)
    city = Workspace(tmp_path / "home")
    city.do("startup", current=True, default=True)
    city.token("test")
    res = city.owner.post(
        "/api/upload?p=" + city.project,
        headers=HEADERS,
        data={"file": (BytesIO(b"notes"), "memo.txt")},
    )
    assert res.status_code == 200
    bucket = Bucket()
    with pytest.raises(Problem):
        snapshot(city.store, bucket, "b")
    assert sync(city.store, bucket, "b") == 1
    key = snapshot(city.store, bucket, "b")
    out = tmp_path / "restored"
    restore(bucket, "b", key, out)
    db = DB(out)
    with db.open() as con:
        assert con.execute("select revoked from passport").fetchone()["revoked"] == 1
        assert (
            con.execute("select default_mode from startup").fetchone()["default_mode"]
            == 0
        )
    assert sync(db, bucket, "b", True) == 1
    assert next((out / "assets").iterdir()).read_bytes() == b"notes"
    bucket.objects[key] = b"bad"
    with pytest.raises(Problem):
        restore(bucket, "b", key, tmp_path / "bad")
    assert not (tmp_path / "bad" / "city.db").exists()
