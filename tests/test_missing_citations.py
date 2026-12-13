"""Regression tests for citations outside the gitlog sync window."""

from city.knowledge import ref
from tests.test_city import Workspace


def test_missing_commit_preserves_note_and_other_sources(tmp_path):
    w = Workspace(tmp_path)
    p = w.project
    repo = "fictional/research"
    missing_sha = "a" * 40
    retained_sha = "b" * 40
    missing_ref = ref(p, "commit", missing_sha)
    retained_ref = ref(p, "commit", retained_sha)

    with w.store.open(True) as db:
        db.executemany(
            "INSERT INTO gitlog(p,repo,sha,subject,created) VALUES(?,?,?,?,?)",
            [
                (p, repo, missing_sha, "Fictional earlier result", 1700000000),
                (p, repo, retained_sha, "Fictional retained result", 1700000001),
            ],
        )

    note_id = w.do(
        "note",
        title="Fictional research note",
        body="Both results support this observation.",
        refs=[missing_ref, retained_ref],
    )["id"]

    with w.store.open(True) as db:
        version = db.execute(
            "SELECT max(version) AS version FROM note WHERE p=? AND id=?",
            (p, note_id),
        ).fetchone()["version"]

    note_ref = ref(p, "note", note_id, version)

    def search(path):
        return w.owner.post(
            "/api/search",
            json=dict(p=p, ref=path),
            headers={"X-City": "1"},
        )

    def response_json(response):
        data = response.json
        return data() if callable(data) else data

    before = search(note_ref)
    assert before.status_code == 200
    original = response_json(before)
    original_sources = {row["ref"]: row for row in original["sources"]}
    assert set(original_sources) == {missing_ref, retained_ref}
    assert not original_sources[missing_ref].get("missing", False)

    with w.store.open(True) as db:
        db.execute(
            "DELETE FROM gitlog WHERE p=? AND repo=? AND sha=?",
            (p, repo, missing_sha),
        )

    # The old implementation propagates the missing source's 404 here.
    after = search(note_ref)
    assert after.status_code == 200
    result = response_json(after)
    assert result["item"] == original["item"]
    assert result["backlinks"] == original["backlinks"]
    assert len(result["sources"]) == 2

    sources = {row["ref"]: row for row in result["sources"]}
    assert set(sources) == {missing_ref, retained_ref}
    assert sources[retained_ref] == original_sources[retained_ref]

    missing = sources[missing_ref]
    assert missing["missing"] is True
    assert missing["ref"] == missing_ref
    assert "参照切れ" in missing["title"]
    assert missing["snippet"]
    assert missing["archived"] is False
    assert set(original_sources[missing_ref]).issubset(missing)
    assert "Fictional earlier result" not in missing["title"]
    assert "Fictional earlier result" not in missing["snippet"]

    assert search(missing_ref).status_code == 404
    assert search(retained_ref).status_code == 200

    # A later sync can restore the evidence without rewriting the note.
    with w.store.open(True) as db:
        db.execute(
            "INSERT INTO gitlog(p,repo,sha,subject,created) VALUES(?,?,?,?,?)",
            (p, repo, missing_sha, "Fictional earlier result", 1700000000),
        )

    restored = search(note_ref)
    assert restored.status_code == 200
    restored_sources = {
        row["ref"]: row for row in response_json(restored)["sources"]
    }
    assert restored_sources == original_sources
