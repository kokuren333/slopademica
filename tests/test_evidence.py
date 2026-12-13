from tests.test_city import Workspace, HEADERS


RESULT_KEYS = {
    "ref",
    "title",
    "project",
    "author",
    "channel",
    "created",
    "archived",
    "snippet",
}

ITEM_KEYS = {
    "ref",
    "id",
    "kind",
    "p",
    "version",
    "title",
    "body",
    "archived",
    "root",
}


def _ref(project, kind, item_id, version=0):
    return f"{project}/{kind}/{item_id}/{version}"


def _search(client, project, **params):
    response = client.post(
        "/api/search",
        json=dict(p=project, **params),
        headers=HEADERS,
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    data = response.get_json()
    assert isinstance(data, dict)
    assert "error" not in data, data
    return data


def _check_results(results):
    assert isinstance(results, list)
    for result in results:
        assert RESULT_KEYS <= result.keys()
        assert isinstance(result["ref"], str)
        assert isinstance(result["archived"], bool)
        assert isinstance(result["snippet"], str)
        assert isinstance(result["created"], (int, float))
        project, kind, item_id, version = result["ref"].split("/")
        assert project
        assert item_id
        assert kind in {
            "message",
            "note",
            "job",
            "judgment",
            "approval",
            "asset",
            "commit",
        }
        if kind == "note":
            assert int(version) >= 1
        else:
            assert version == "0"


def _page(client, project, **params):
    data = _search(client, project, **params)
    _check_results(data["results"])
    assert isinstance(data["more"], bool)
    assert len(data["results"]) <= 40
    return data


def _detail(client, project, ref):
    data = _search(client, project, ref=ref)
    item = data["item"]
    assert ITEM_KEYS <= item.keys()
    assert item["ref"] == ref
    assert _ref(item["p"], item["kind"], item["id"], item["version"]) == ref
    assert isinstance(item["archived"], bool)
    _check_results(data["sources"])
    _check_results(data["backlinks"])
    return data


def _refs(results):
    return [result["ref"] for result in results]


def _assert_denied(response):
    if response.status_code == 200:
        data = response.get_json()
        assert isinstance(data, dict)
        assert data.get("error"), data
        assert not data.get("item")
        assert not data.get("results")
        assert not data.get("sources")
        assert not data.get("backlinks")
        assert not data.get("id")
    else:
        assert 400 <= response.status_code < 500, response.get_data(as_text=True)


def _create_project_note(client, project, title, body):
    response = client.post(
        "/api/do",
        json=dict(op="note", p=project, title=title, body=body, refs=[]),
        headers=HEADERS,
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    data = response.get_json()
    assert "error" not in data, data
    return data["id"]


def test_references_pin_both_source_and_citing_note_revisions(tmp_path):
    w = Workspace(tmp_path)
    source_id = w.do(
        "note",
        title="Evidence source",
        body="Original evidence revision",
        refs=[],
    )["id"]
    source_v1 = _ref(w.project, "note", source_id, 1)

    citing_id = w.do(
        "note",
        title="Evidence review",
        body="First review revision",
        refs=[source_v1],
    )["id"]
    citing_v1 = _ref(w.project, "note", citing_id, 1)

    w.do(
        "note",
        id=source_id,
        version=1,
        title="Updated evidence source",
        body="Replacement evidence revision",
        refs=[],
    )
    source_v2 = _ref(w.project, "note", source_id, 2)

    first_review = _detail(w.owner, w.project, citing_v1)
    assert _refs(first_review["sources"]) == [source_v1]
    assert first_review["sources"][0]["title"] == "Evidence source"

    original = _detail(w.owner, w.project, source_v1)
    assert original["item"]["body"] == "Original evidence revision"
    assert original["item"]["title"] == "Evidence source"
    assert original["item"]["version"] == 1
    assert _refs(original["backlinks"]) == [citing_v1]

    replacement = _detail(w.owner, w.project, source_v2)
    assert replacement["item"]["body"] == "Replacement evidence revision"
    assert replacement["item"]["version"] == 2
    assert replacement["backlinks"] == []

    w.do(
        "note",
        id=citing_id,
        version=1,
        title="Updated evidence review",
        body="Second review revision",
        refs=[source_v2],
    )
    citing_v2 = _ref(w.project, "note", citing_id, 2)

    first_review = _detail(w.owner, w.project, citing_v1)
    second_review = _detail(w.owner, w.project, citing_v2)
    assert first_review["item"]["body"] == "First review revision"
    assert second_review["item"]["body"] == "Second review revision"
    assert _refs(first_review["sources"]) == [source_v1]
    assert _refs(second_review["sources"]) == [source_v2]

    original = _detail(w.owner, w.project, source_v1)
    replacement = _detail(w.owner, w.project, source_v2)
    assert _refs(original["backlinks"]) == [citing_v1]
    assert _refs(replacement["backlinks"]) == [citing_v2]


def test_message_sources_and_revision_specific_backlinks(tmp_path):
    w = Workspace(tmp_path)
    first_id = w.do("post", body="Evidence message alpha")["id"]
    second_id = w.do("post", body="Evidence message beta")["id"]
    first = _ref(w.project, "message", first_id)
    second = _ref(w.project, "message", second_id)

    note_id = w.do(
        "note",
        title="Message evidence",
        body="Review of both messages",
        refs=[first, second],
    )["id"]
    note_v1 = _ref(w.project, "note", note_id, 1)

    detail = _detail(w.owner, w.project, note_v1)
    assert sorted(_refs(detail["sources"])) == sorted([first, second])
    assert detail["backlinks"] == []

    for ref, body in (
        (first, "Evidence message alpha"),
        (second, "Evidence message beta"),
    ):
        message = _detail(w.owner, w.project, ref)
        assert message["item"]["kind"] == "message"
        assert message["item"]["version"] == 0
        assert message["item"]["body"] == body
        assert message["item"]["archived"] is False
        assert message["sources"] == []
        assert _refs(message["backlinks"]) == [note_v1]

    w.do(
        "note",
        id=note_id,
        version=1,
        title="Message evidence",
        body="Review of the second message",
        refs=[second],
    )
    note_v2 = _ref(w.project, "note", note_id, 2)

    assert sorted(_refs(_detail(w.owner, w.project, note_v1)["sources"])) == sorted(
        [first, second]
    )
    assert _refs(_detail(w.owner, w.project, note_v2)["sources"]) == [second]
    assert _refs(_detail(w.owner, w.project, first)["backlinks"]) == [note_v1]
    assert sorted(_refs(_detail(w.owner, w.project, second)["backlinks"])) == sorted(
        [note_v1, note_v2]
    )


def test_search_nfkc_casefold_and_terms_kind_and_channel(tmp_path):
    w = Workspace(tmp_path)
    matching_id = w.do(
        "post",
        body="Prefix ＥＶＩＤＥＮＣＥ Straße 確認済み suffix",
    )["id"]
    w.do("post", body="ＥＶＩＤＥＮＣＥ without the other terms")
    w.do("post", body="Straße 確認済み without the first term")
    note_id = w.do(
        "note",
        title="Normalized search",
        body="Evidence STRASSE 確認済み",
        refs=[],
    )["id"]

    message_ref = _ref(w.project, "message", matching_id)
    note_ref = _ref(w.project, "note", note_id, 1)
    query = "  strasse   evidENce\t確認  "

    for params in ({}, {"kind": ""}):
        page = _page(w.owner, w.project, q=query, **params)
        assert sorted(_refs(page["results"])) == sorted([message_ref, note_ref])
        assert page["more"] is False

    messages = _page(
        w.owner,
        w.project,
        q=query,
        kind="message",
        c=w.channel,
    )
    assert _refs(messages["results"]) == [message_ref]
    assert messages["results"][0]["archived"] is False
    assert messages["results"][0]["snippet"]
    assert messages["results"][0]["project"]
    assert messages["results"][0]["author"]
    assert messages["results"][0]["channel"]

    notes = _page(w.owner, w.project, q=query, kind="note")
    assert _refs(notes["results"]) == [note_ref]
    assert notes["results"][0]["title"] == "Normalized search"

    partial = _page(w.owner, w.project, q="ＶＩＤＥＮ strass", kind="message")
    assert _refs(partial["results"]) == [message_ref]

    missing = _page(w.owner, w.project, q="evidence strasse absentterm987")
    assert missing["results"] == []
    assert missing["more"] is False


def test_latest_filters_revisions_before_matching_and_keeps_messages(tmp_path):
    w = Workspace(tmp_path)
    note_id = w.do(
        "note",
        title="Revision history",
        body="revisionmarker731 obsoleteword731",
        refs=[],
    )["id"]
    w.do(
        "note",
        id=note_id,
        version=1,
        title="Revision history",
        body="revisionmarker731 currentword731",
        refs=[],
    )
    message_id = w.do("post", body="revisionmarker731 unchanged message")["id"]

    old_ref = _ref(w.project, "note", note_id, 1)
    new_ref = _ref(w.project, "note", note_id, 2)
    message_ref = _ref(w.project, "message", message_id)

    history = _page(w.owner, w.project, q="revisionmarker731", kind="note")
    assert sorted(_refs(history["results"])) == sorted([old_ref, new_ref])

    latest = _page(
        w.owner,
        w.project,
        q="revisionmarker731",
        kind="note",
        latest=True,
    )
    assert _refs(latest["results"]) == [new_ref]

    obsolete = _page(w.owner, w.project, q="obsoleteword731", latest=True)
    assert obsolete["results"] == []
    assert obsolete["more"] is False

    historical = _page(w.owner, w.project, q="obsoleteword731", latest=False)
    assert _refs(historical["results"]) == [old_ref]

    mixed = _page(w.owner, w.project, q="revisionmarker731", latest=True)
    assert sorted(_refs(mixed["results"])) == sorted([new_ref, message_ref])

    old = _detail(w.owner, w.project, old_ref)
    assert old["item"]["body"] == "revisionmarker731 obsoleteword731"


def test_owner_all_projects_and_worker_scope(tmp_path):
    w = Workspace(tmp_path)
    worker = w.login(w.token("worker"))
    local_id = w.do(
        "note",
        title="Local scope",
        body="scopeprobe842 local material",
        refs=[],
    )["id"]
    local_ref = _ref(w.project, "note", local_id, 1)

    other = w.do("project", name="Other evidence project")["id"]
    other_id = _create_project_note(
        w.owner,
        other,
        "Foreign scope",
        "scopeprobe842 foreignsecret842",
    )
    other_ref = _ref(other, "note", other_id, 1)

    local = _page(w.owner, w.project, q="scopeprobe842")
    assert _refs(local["results"]) == [local_ref]

    foreign = _page(w.owner, other, q="scopeprobe842")
    assert _refs(foreign["results"]) == [other_ref]
    assert foreign["results"][0]["project"] == "Other evidence project"

    combined = _page(w.owner, w.project, q="scopeprobe842", all=True)
    assert sorted(_refs(combined["results"])) == sorted([local_ref, other_ref])
    assert combined["more"] is False

    for params in ({}, {"all": False}, {"all": True}):
        visible = _page(worker, w.project, q="scopeprobe842", **params)
        assert _refs(visible["results"]) == [local_ref]
        assert visible["more"] is False

    hidden = _page(worker, w.project, q="foreignsecret842", all=True)
    assert hidden["results"] == []
    assert hidden["more"] is False

    accessible = _detail(worker, w.project, local_ref)
    assert accessible["item"]["body"] == "scopeprobe842 local material"

    for project in (w.project, other):
        response = worker.post(
            "/api/search",
            json=dict(p=project, ref=other_ref),
            headers=HEADERS,
        )
        _assert_denied(response)
        assert "foreignsecret842" not in response.get_data(as_text=True)

    response = worker.post(
        "/api/search",
        json=dict(p=other, q="scopeprobe842", all=True),
        headers=HEADERS,
    )
    if response.status_code == 200 and not response.get_json().get("error"):
        data = response.get_json()
        assert set(_refs(data["results"])) <= {local_ref}
        assert data["more"] is False
    else:
        _assert_denied(response)
    assert "foreignsecret842" not in response.get_data(as_text=True)


def test_worker_cannot_attach_foreign_evidence(tmp_path):
    w = Workspace(tmp_path)
    worker = w.login(w.token("worker"))
    message_id = w.do("post", body="Local evidence for worker")["id"]
    local_ref = _ref(w.project, "message", message_id)

    other = w.do("project", name="Private evidence project")["id"]
    other_id = _create_project_note(
        w.owner,
        other,
        "Private source",
        "privateevidence913",
    )
    other_ref = _ref(other, "note", other_id, 1)

    valid = worker.post(
        "/api/do",
        json=dict(
            op="note",
            p=w.project,
            c=w.channel,
            title="Worker review",
            body="validreview913",
            refs=[local_ref],
        ),
        headers=HEADERS,
    )
    assert valid.status_code == 200, valid.get_data(as_text=True)
    valid_data = valid.get_json()
    assert "error" not in valid_data, valid_data
    review_id = valid_data["id"]
    review_ref = _ref(w.project, "note", review_id, 1)
    assert _refs(_detail(worker, w.project, review_ref)["sources"]) == [local_ref]

    for revision in ({}, {"id": review_id, "version": 1}):
        response = worker.post(
            "/api/do",
            json=dict(
                op="note",
                p=w.project,
                c=w.channel,
                title="Unauthorized evidence",
                body="rejectedreview913",
                refs=[local_ref, other_ref],
                **revision,
            ),
            headers=HEADERS,
        )
        _assert_denied(response)
        assert "privateevidence913" not in response.get_data(as_text=True)

    rejected = _page(w.owner, w.project, q="rejectedreview913")
    assert rejected["results"] == []

    unchanged = _detail(w.owner, w.project, review_ref)
    assert unchanged["item"]["body"] == "validreview913"
    assert _refs(unchanged["sources"]) == [local_ref]
    assert _refs(_detail(w.owner, w.project, local_ref)["backlinks"]) == [review_ref]
    assert _detail(w.owner, other, other_ref)["backlinks"] == []


def test_pagination_is_stable_and_more_tracks_remaining_matches(tmp_path):
    w = Workspace(tmp_path)
    expected = set()
    for index in range(40):
        message_id = w.do("post", body=f"pageprobe619 entry {index:03d}")["id"]
        expected.add(_ref(w.project, "message", message_id))

    params = dict(q="pageprobe619", kind="message")
    exact = _page(w.owner, w.project, **params)
    assert len(exact["results"]) == 40
    assert set(_refs(exact["results"])) == expected
    assert exact["more"] is False

    for index in range(40, 81):
        message_id = w.do("post", body=f"pageprobe619 entry {index:03d}")["id"]
        expected.add(_ref(w.project, "message", message_id))

    w.do("post", body="Unrelated pagination control")
    w.do(
        "note",
        title="Pagination control",
        body="pageprobe619 excluded note",
        refs=[],
    )

    first = _page(w.owner, w.project, **params)
    repeated = _page(w.owner, w.project, offset=0, **params)
    second = _page(w.owner, w.project, offset=40, **params)
    third = _page(w.owner, w.project, offset=80, **params)
    exhausted = _page(w.owner, w.project, offset=81, **params)

    assert _refs(first["results"]) == _refs(repeated["results"])
    assert len(first["results"]) == 40
    assert len(second["results"]) == 40
    assert len(third["results"]) == 1
    assert first["more"] is True
    assert second["more"] is True
    assert third["more"] is False
    assert exhausted["results"] == []
    assert exhausted["more"] is False

    refs = _refs(first["results"]) + _refs(second["results"]) + _refs(third["results"])
    assert len(refs) == len(set(refs)) == 81
    assert set(refs) == expected

    shifted = _page(w.owner, w.project, offset=1, **params)
    assert _refs(shifted["results"]) == refs[1:41]
    assert shifted["more"] is True

    final_full_page = _page(w.owner, w.project, offset=41, **params)
    assert _refs(final_full_page["results"]) == refs[41:]
    assert final_full_page["more"] is False
