"""Public API regression and acceptance tests for research quests."""

import json
from collections import Counter

import pytest

from tests.test_city import Workspace


HEADERS = {"X-City": "1"}
SOURCES = "https://example.org/studies/a\nhttp://example.org/data/b"
REOPEN_SOURCES = "https://example.org/studies/follow-up"

QUEST = {
    "title": "架空の格子モデルにおける境界条件の比較",
    "body": "合成格子の境界条件を変え、集計値の変化を調べる。",
    "criteria": "同一の入力で二種類の境界条件を比較し、反例を検討する。",
    "novelty": "境界に限定した差分と全体の差分を分けて評価する。",
    "prior": "架空の基準モデルでは全体の集計値だけを比較する。",
    "sources": SOURCES,
}

NOTE = {
    "title": "合成格子の比較結果",
    "body": "境界条件によって端のセルの集計値が変化するという仮説。",
    "source": "",
    "refs": [],
    "status": "hypothesis",
    "confidence": 50,
    "evidence": "固定した合成入力の端と中央を別々に集計した比較表。",
    "novelty": "端のセルに限定した差分を独立に評価する。",
    "prior": "基準モデルは端と中央を区別せずに集計する。",
    "sources": SOURCES,
}

REVIEW = {
    "body": "端のセルを除外した場合にも同じ傾向が残るか確認する。",
    "method": "架空の四行四列の格子から外周を除いて再集計する。",
    "outcome": "中央部分だけでは境界条件による差を確認できない。",
    "sources": SOURCES,
}

REVISION = {
    "title": "境界に限定した合成格子の比較結果",
    "body": "差が生じる範囲を外周に限定し、中央部分の反例を明記した。",
    "status": "supported",
    "confidence": 75,
    "evidence": "外周と中央の集計表を分離し、中央部分の差がない例を記録した。",
    "novelty": "差分の発生範囲を外周と中央に分けて示す。",
    "prior": "全体集計だけでは差分の発生範囲を特定できなかった。",
    "sources": "https://example.org/data/revised",
    "reason": "中央部分の反例を考慮して仮説の適用範囲を限定した。",
}

SUMMARY = (
    "架空の合成格子について、固定境界と周期境界を同一の入力で比較した。"
    "根拠はノートに記録した外周と中央の集計表、および反証レビューの手順である。"
    "全体の集計値だけでは差の発生位置を特定できないため、外周と中央を分離した。"
    "外周を除外すると差が残らないという反例を検討し、改訂版では主張を外周に限定した。"
    "この結果は指定した合成入力と境界条件の組み合わせに限られ、"
    "異なる格子サイズや入力分布への一般化は確認していない。"
    "次の検証では格子サイズを変更し、同じ比較手順で適用範囲を確認する。"
    "比較表の参照先は https://example.org/data/revised である。"
)

VIEW_FIELDS = {
    "quests": {
        "id",
        "p",
        "c",
        "title",
        "body",
        "criteria",
        "novelty",
        "prior",
        "sources",
        "who",
        "state",
        "created",
    },
    "participants": {"quest", "who"},
    "reviews": {
        "id",
        "quest",
        "note",
        "version",
        "who",
        "kind",
        "body",
        "method",
        "outcome",
        "sources",
        "created",
        "answered",
    },
    "events": {
        "quest",
        "who",
        "kind",
        "body",
        "sources",
        "created",
        "note",
        "version",
    },
    "quality": {
        "note",
        "version",
        "quest",
        "status",
        "confidence",
        "evidence",
        "novelty",
        "prior",
        "sources",
        "reason",
    },
    "note": {"id", "version", "title", "body", "who", "source", "created"},
}

INVALID_SOURCES = [
    "not-a-url",
    "https://",
    "https:///missing-host",
    "ftp://example.org/data",
    "file:///fictional/data",
    "javascript:void(0)",
    "https://example.org/valid\nnot-a-url",
    "https://example.org/valid\nftp://example.org/invalid",
]


def _view(w):
    view = w.view()
    for name, fields in VIEW_FIELDS.items():
        assert name in view, name
        assert isinstance(view[name], list), name
        for row in view[name]:
            assert isinstance(row, dict), (name, row)
            assert fields <= row.keys(), (name, fields - row.keys())
    return view


def _matching(rows, **fields):
    return [
        row for row in rows if all(row[key] == value for key, value in fields.items())
    ]


def _one(rows, **fields):
    matches = _matching(rows, **fields)
    assert len(matches) == 1, (fields, matches)
    return matches[0]


def _assert_fields(row, expected):
    for key, value in expected.items():
        assert row[key] == value, (key, row[key], value)


def _rows_snapshot(rows):
    return Counter(json.dumps(row, sort_keys=True, ensure_ascii=False) for row in rows)


def _snapshot(w):
    view = _view(w)
    return {name: _rows_snapshot(view[name]) for name in VIEW_FIELDS}


def _do(w, op, client=None, expected=200, **fields):
    before = _snapshot(w) if expected != 200 else None
    if client is None:
        result = w.do(op, status=expected, **fields)
    else:
        result = w.do(op, client, status=expected, **fields)
    if before is not None:
        assert _snapshot(w) == before
    return result


def _note(w, client=None, expected=200, **fields):
    before = _snapshot(w) if expected != 200 else None
    if client is None:
        client = w.owner
    response = client.post(
        "/api/do",
        json=dict(op="note", p=w.project, c=w.channel, **fields),
        headers=HEADERS,
    )
    assert response.status_code == expected, response.get_data(as_text=True)
    data = response.get_json()
    assert isinstance(data, dict), data
    if expected == 200:
        assert "error" not in data, data
    else:
        assert _snapshot(w) == before
    return data


def _quest_row(w, quest):
    return _one(_view(w)["quests"], id=quest)


def _create_quest(w, **changes):
    fields = {**QUEST, **changes}
    result = _do(w, "quest", **fields)
    quest = result["id"]
    assert quest
    row = _quest_row(w, quest)
    _assert_fields(
        row,
        {
            **fields,
            "id": quest,
            "p": w.project,
            "c": w.channel,
            "state": "open",
        },
    )
    assert row["who"]
    return quest


def _ensure_creator_joined(w, quest):
    creator = _quest_row(w, quest)["who"]
    participants = _view(w)["participants"]
    if not _matching(participants, quest=quest, who=creator):
        _do(w, "join_quest", id=quest)
    _one(_view(w)["participants"], quest=quest, who=creator)
    return creator


def _join_member(w, quest, member):
    before = {row["who"] for row in _matching(_view(w)["participants"], quest=quest)}
    _do(w, "join_quest", member, id=quest)
    participants = _matching(_view(w)["participants"], quest=quest)
    after = {row["who"] for row in participants}
    assert before <= after
    added = after - before
    assert len(added) == 1, (before, after)
    member_id = added.pop()
    assert member_id
    assert member_id != _quest_row(w, quest)["who"]
    _one(participants, quest=quest, who=member_id)
    return member_id


def _setup_quest(w):
    quest = _create_quest(w)
    creator = _ensure_creator_joined(w, quest)
    member = w.login(w.token("research"))
    member_id = _join_member(w, quest, member)
    return quest, creator, member, member_id


def _quality(view, quest, note, version):
    return _one(view["quality"], quest=quest, note=note, version=version)


def _assert_revision(view, quest, note, version, fields, who):
    row = _one(view["note"], id=note, version=version)
    _assert_fields(
        row,
        {
            "title": fields["title"],
            "body": fields["body"],
            "source": fields["source"],
            "who": who,
        },
    )
    quality = _quality(view, quest, note, version)
    _assert_fields(
        quality,
        {
            key: fields[key]
            for key in (
                "status",
                "confidence",
                "evidence",
                "novelty",
                "prior",
                "sources",
            )
        },
    )
    assert type(quality["confidence"]) is int
    if version > 1:
        assert quality["reason"] == fields["reason"]
    return row, quality


def _create_note(w, quest, **changes):
    fields = {**NOTE, "quest": quest, **changes}
    before = {row["id"] for row in _view(w)["note"]}
    _note(w, **fields)
    view = _view(w)
    added = {row["id"] for row in view["note"]} - before
    assert len(added) == 1, added
    note = added.pop()
    assert note
    creator = _one(view["quests"], id=quest)["who"]
    _assert_revision(view, quest, note, 1, fields, creator)
    return note


def _revision_fields(quest, note, version, responses=(), **changes):
    return {
        **NOTE,
        **REVISION,
        "quest": quest,
        "id": note,
        "version": version,
        "responses": list(responses),
        **changes,
    }


def _revise(
    w,
    quest,
    note,
    version,
    responses=(),
    client=None,
    who=None,
    **changes,
):
    fields = _revision_fields(quest, note, version, responses, **changes)
    before = _view(w)
    old_notes = _matching(before["note"], id=note)
    old_quality = _matching(before["quality"], note=note)
    if who is None:
        assert client is None
        who = _one(before["quests"], id=quest)["who"]
    _note(w, client, **fields)
    view = _view(w)
    _assert_revision(view, quest, note, version + 1, fields, who)
    assert len(_matching(view["note"], id=note)) == len(old_notes) + 1
    assert len(_matching(view["quality"], note=note)) == len(old_quality) + 1
    for row in old_notes:
        assert _one(view["note"], id=note, version=row["version"]) == row
    for row in old_quality:
        assert _quality(view, quest, note, row["version"]) == row
    for review_id in responses:
        review = _one(view["reviews"], id=review_id)
        assert review["quest"] == quest
        assert review["note"] == note
        assert review["version"] < version + 1
        assert review["answered"] == version + 1
    return version + 1


def _review_fields(quest, note, version, kind, **changes):
    return {
        **REVIEW,
        "id": quest,
        "note": note,
        "version": version,
        "kind": kind,
        **changes,
    }


def _review(w, quest, note, version, kind, client=None, who=None, **changes):
    fields = _review_fields(quest, note, version, kind, **changes)
    before = _view(w)
    existing = {row["id"] for row in before["reviews"]}
    if who is None:
        assert client is None
        who = _one(before["quests"], id=quest)["who"]
    _do(w, "review", client, **fields)
    view = _view(w)
    added = [row for row in view["reviews"] if row["id"] not in existing]
    assert len(added) == 1, added
    row = added[0]
    assert row["id"]
    _assert_fields(
        row,
        {
            "quest": quest,
            "note": note,
            "version": version,
            "who": who,
            "kind": kind,
            "body": fields["body"],
            "method": fields["method"],
            "outcome": fields["outcome"],
            "sources": fields["sources"],
            "answered": 0,
        },
    )
    assert type(row["answered"]) is int
    return row["id"]


def _challenge(w, quest, note, version, member, member_id, **changes):
    return _review(
        w,
        quest,
        note,
        version,
        "challenge",
        member,
        member_id,
        **changes,
    )


def _replicate(w, quest, note, version, member, member_id):
    return _review(
        w,
        quest,
        note,
        version,
        "replicate",
        member,
        member_id,
        body="別の実装で合成格子の外周と中央の差分を独立に再現する。",
        method="同じ合成入力を用い、別の集計手順で外周と中央を比較する。",
        outcome="外周だけに差分が生じるという限定した主張を再現した。",
        sources="https://example.org/replications/grid",
    )


def _complete(w, quest, note, version, body=SUMMARY, expected=200, client=None):
    _do(
        w,
        "complete_quest",
        client,
        expected=expected,
        id=quest,
        note=note,
        version=version,
        body=body,
    )
    assert _quest_row(w, quest)["state"] == ("done" if expected == 200 else "open")


def _answered_note(w, status="supported"):
    quest, creator, member, member_id = _setup_quest(w)
    note = _create_note(w, quest)
    review = _challenge(w, quest, note, 1, member, member_id)
    _revise(w, quest, note, 1, [review], status=status)
    return quest, note, review, creator, member, member_id


def _events(w, quest):
    return _matching(_view(w)["events"], quest=quest)


def _new_events(before, after):
    remaining = _rows_snapshot(after)
    previous = _rows_snapshot(before)
    assert not (previous - remaining)
    added = remaining - previous
    assert added
    return [
        json.loads(encoded) for encoded, count in added.items() for _ in range(count)
    ]


def test_create_quest_join_and_project_history(tmp_path):
    w = Workspace(tmp_path)
    initial = _view(w)
    quest = _create_quest(w)
    assert not _matching(initial["quests"], id=quest)
    creator = _ensure_creator_joined(w, quest)
    member = w.login(w.token("research"))
    member_id = _join_member(w, quest, member)

    view = _view(w)
    _one(view["participants"], quest=quest, who=creator)
    _one(view["participants"], quest=quest, who=member_id)
    row = _one(view["quests"], id=quest)
    assert row["sources"].splitlines() == SOURCES.splitlines()
    assert row["p"] == w.project
    assert row["c"] == w.channel
    assert row["state"] == "open"

    history = _matching(view["events"], quest=quest)
    assert history
    assert any(event["who"] == creator for event in history)
    assert any(event["who"] == member_id for event in history)
    for event in history:
        assert event["kind"]


@pytest.mark.parametrize(
    "field",
    ["title", "body", "criteria", "novelty", "prior", "sources"],
)
def test_quest_rejects_missing_required_field(tmp_path, field):
    w = Workspace(tmp_path)
    fields = dict(QUEST)
    del fields[field]
    _do(w, "quest", expected=400, **fields)


def test_quest_requires_channel(tmp_path):
    w = Workspace(tmp_path)
    before = _snapshot(w)
    response = w.owner.post(
        "/api/do",
        json=dict(op="quest", p=w.project, **QUEST),
        headers=HEADERS,
    )
    assert response.status_code == 400, response.get_data(as_text=True)
    assert isinstance(response.get_json(), dict)
    assert _snapshot(w) == before


@pytest.mark.parametrize("sources", INVALID_SOURCES)
def test_quest_rejects_invalid_sources(tmp_path, sources):
    w = Workspace(tmp_path)
    fields = {**QUEST, "sources": sources}
    _do(w, "quest", expected=400, **fields)


def test_legacy_note_creation_and_revision_without_quest(tmp_path):
    w = Workspace(tmp_path)
    before = {row["id"] for row in _view(w)["note"]}
    fields = {
        "title": "従来形式の合成データノート",
        "body": "研究クエストに紐付けない作業メモ。",
        "source": "",
        "refs": [],
    }
    _note(w, **fields)
    view = _view(w)
    added = {row["id"] for row in view["note"]} - before
    assert len(added) == 1
    note = added.pop()
    first = _one(view["note"], id=note, version=1)
    assert first["body"] == fields["body"]
    assert first["title"] == fields["title"]

    revised = {
        **fields,
        "id": note,
        "version": 1,
        "body": "合成データの入力条件を追記した作業メモ。",
    }
    _note(w, **revised)
    view = _view(w)
    assert _one(view["note"], id=note, version=1) == first
    assert _one(view["note"], id=note, version=2)["body"] == revised["body"]


def test_collaborative_revision_preserves_note_and_quality_versions(tmp_path):
    w = Workspace(tmp_path)
    quest, creator, member, member_id = _setup_quest(w)
    note = _create_note(w, quest, confidence=0)
    first = _view(w)
    assert _one(first["note"], id=note, version=1)["who"] == creator
    assert _quality(first, quest, note, 1)["confidence"] == 0

    _revise(
        w,
        quest,
        note,
        1,
        client=member,
        who=member_id,
        confidence=100,
    )
    view = _view(w)
    assert _one(view["note"], id=note, version=2)["who"] == member_id
    assert _quality(view, quest, note, 2)["confidence"] == 100
    assert _quality(view, quest, note, 1)["status"] == "hypothesis"
    assert _quality(view, quest, note, 2)["status"] == "supported"
    assert _quality(view, quest, note, 1)["sources"] == SOURCES
    assert _quality(view, quest, note, 2)["sources"] == REVISION["sources"]


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_quest_note_revision_requires_reason(tmp_path, reason):
    w = Workspace(tmp_path)
    quest, _, member, member_id = _setup_quest(w)
    note = _create_note(w, quest)
    fields = _revision_fields(quest, note, 1)
    if reason is None:
        del fields["reason"]
    else:
        fields["reason"] = reason
    _note(w, member, expected=400, **fields)
    _revise(w, quest, note, 1, client=member, who=member_id)


@pytest.mark.parametrize("confidence", [0, 100])
def test_confidence_inclusive_boundaries(tmp_path, confidence):
    w = Workspace(tmp_path)
    quest = _create_quest(w)
    _ensure_creator_joined(w, quest)
    note = _create_note(w, quest, confidence=confidence)
    quality = _quality(_view(w), quest, note, 1)
    assert quality["confidence"] == confidence


@pytest.mark.parametrize("confidence", [-1, 101])
def test_confidence_out_of_range_is_rejected(tmp_path, confidence):
    w = Workspace(tmp_path)
    quest = _create_quest(w)
    _ensure_creator_joined(w, quest)
    fields = {**NOTE, "quest": quest, "confidence": confidence}
    _note(w, expected=400, **fields)


@pytest.mark.parametrize(
    "field",
    ["confidence", "evidence", "novelty", "prior", "sources"],
)
def test_quest_note_requires_quality_fields(tmp_path, field):
    w = Workspace(tmp_path)
    quest = _create_quest(w)
    _ensure_creator_joined(w, quest)
    fields = {**NOTE, "quest": quest}
    del fields[field]
    _note(w, expected=400, **fields)


@pytest.mark.parametrize("status", ["hypothesis", "supported", "disputed", "refuted"])
def test_supported_note_status_values_are_preserved(tmp_path, status):
    w = Workspace(tmp_path)
    quest = _create_quest(w)
    _ensure_creator_joined(w, quest)
    note = _create_note(w, quest, status=status)
    assert _quality(_view(w), quest, note, 1)["status"] == status


def test_invalid_note_status_is_rejected_on_creation_and_revision(tmp_path):
    w = Workspace(tmp_path)
    quest = _create_quest(w)
    _ensure_creator_joined(w, quest)
    fields = {**NOTE, "quest": quest, "status": "unrecognized"}
    _note(w, expected=400, **fields)
    note = _create_note(w, quest)
    revised = _revision_fields(quest, note, 1, status="unrecognized")
    _note(w, expected=400, **revised)


@pytest.mark.parametrize("sources", INVALID_SOURCES)
def test_quest_note_rejects_invalid_sources(tmp_path, sources):
    w = Workspace(tmp_path)
    quest = _create_quest(w)
    _ensure_creator_joined(w, quest)
    fields = {**NOTE, "quest": quest, "sources": sources}
    _note(w, expected=400, **fields)


def test_review_kinds_and_authors_are_visible(tmp_path):
    w = Workspace(tmp_path)
    quest, creator, member, member_id = _setup_quest(w)
    note = _create_note(w, quest)
    challenge = _challenge(w, quest, note, 1, member, member_id)
    self_review = _review(
        w,
        quest,
        note,
        1,
        "self",
        body="自身の仮説が中央部分にも成立するか検討する。",
    )
    replicate = _replicate(w, quest, note, 1, member, member_id)

    assert len({challenge, self_review, replicate}) == 3
    reviews = _matching(_view(w)["reviews"], quest=quest, note=note)
    assert {row["id"] for row in reviews} == {
        challenge,
        self_review,
        replicate,
    }
    assert _one(reviews, id=challenge)["who"] == member_id
    assert _one(reviews, id=self_review)["who"] == creator
    assert _one(reviews, id=replicate)["who"] == member_id
    assert _one(reviews, id=challenge)["sources"].splitlines() == (SOURCES.splitlines())


@pytest.mark.parametrize("field", ["body", "method", "outcome", "sources"])
def test_review_requires_content_method_outcome_and_sources(tmp_path, field):
    w = Workspace(tmp_path)
    quest, _, member, _ = _setup_quest(w)
    note = _create_note(w, quest)
    fields = _review_fields(quest, note, 1, "challenge")
    del fields[field]
    _do(w, "review", member, expected=400, **fields)


@pytest.mark.parametrize("sources", INVALID_SOURCES)
def test_review_rejects_invalid_sources(tmp_path, sources):
    w = Workspace(tmp_path)
    quest, _, member, _ = _setup_quest(w)
    note = _create_note(w, quest)
    fields = _review_fields(quest, note, 1, "challenge", sources=sources)
    _do(w, "review", member, expected=400, **fields)


def test_review_rejects_unknown_kind(tmp_path):
    w = Workspace(tmp_path)
    quest, _, member, _ = _setup_quest(w)
    note = _create_note(w, quest)
    fields = _review_fields(quest, note, 1, "unknown")
    _do(w, "review", member, expected=400, **fields)


@pytest.mark.parametrize("version", [1, 3])
def test_review_requires_current_note_version(tmp_path, version):
    w = Workspace(tmp_path)
    quest, _, member, member_id = _setup_quest(w)
    note = _create_note(w, quest)
    _revise(w, quest, note, 1)
    fields = _review_fields(quest, note, version, "challenge")
    _do(w, "review", member, expected=400, **fields)
    _challenge(w, quest, note, 2, member, member_id)


def test_first_version_cannot_complete_quest(tmp_path):
    w = Workspace(tmp_path)
    quest = _create_quest(w)
    _ensure_creator_joined(w, quest)
    note = _create_note(w, quest, status="supported")
    assert len(SUMMARY) >= 200
    _complete(w, quest, note, 1, expected=400)


def test_two_versions_without_counterargument_cannot_complete(tmp_path):
    w = Workspace(tmp_path)
    quest, _, member, member_id = _setup_quest(w)
    note = _create_note(w, quest)
    _revise(w, quest, note, 1)
    _complete(w, quest, note, 2, expected=400)

    _replicate(w, quest, note, 2, member, member_id)
    _complete(w, quest, note, 2, expected=400)


@pytest.mark.parametrize("kind", ["challenge", "self"])
def test_unanswered_counterargument_blocks_until_later_revision(tmp_path, kind):
    w = Workspace(tmp_path)
    quest, _, member, member_id = _setup_quest(w)
    note = _create_note(w, quest)
    if kind == "challenge":
        review = _challenge(w, quest, note, 1, member, member_id)
    else:
        review = _review(w, quest, note, 1, "self")

    _revise(w, quest, note, 1, responses=[])
    assert _one(_view(w)["reviews"], id=review)["answered"] == 0
    _complete(w, quest, note, 2, expected=400)

    _revise(
        w,
        quest,
        note,
        2,
        [review],
        body="外周を除いた反例を追記し、主張の範囲を訂正した。",
        reason="前版で未回答だった反証に対する検討結果を記録した。",
    )
    assert _one(_view(w)["reviews"], id=review)["answered"] == 3
    _complete(w, quest, note, 3)


def test_partial_responses_do_not_satisfy_completion(tmp_path):
    w = Workspace(tmp_path)
    quest, _, member, member_id = _setup_quest(w)
    note = _create_note(w, quest)
    first = _challenge(w, quest, note, 1, member, member_id)
    second = _review(
        w,
        quest,
        note,
        1,
        "self",
        body="格子サイズを変えると外周の寄与が低下する可能性を検討する。",
        method="架空の八行八列の格子でも同じ集計を行う。",
        outcome="外周の相対的な寄与は格子サイズに依存する。",
    )

    _revise(w, quest, note, 1, [first])
    reviews = _view(w)["reviews"]
    assert _one(reviews, id=first)["answered"] == 2
    assert _one(reviews, id=second)["answered"] == 0
    _complete(w, quest, note, 2, expected=400)

    _revise(
        w,
        quest,
        note,
        2,
        [second],
        body="格子サイズによる外周の寄与の違いを追記した。",
        reason="自己反証で確認した格子サイズへの依存性に回答した。",
    )
    reviews = _view(w)["reviews"]
    assert _one(reviews, id=first)["answered"] == 2
    assert _one(reviews, id=second)["answered"] == 3
    _complete(w, quest, note, 3)


def test_new_challenge_blocks_completion_after_prior_answer(tmp_path):
    w = Workspace(tmp_path)
    quest, note, first, _, member, member_id = _answered_note(w)
    second = _challenge(
        w,
        quest,
        note,
        2,
        member,
        member_id,
        body="更新された主張が別の合成入力でも成立するか確認する。",
        outcome="入力を一様にすると外周の差が消える例がある。",
    )
    assert _one(_view(w)["reviews"], id=first)["answered"] == 2
    assert _one(_view(w)["reviews"], id=second)["answered"] == 0
    _complete(w, quest, note, 2, expected=400)

    _revise(
        w,
        quest,
        note,
        2,
        [second],
        body="一様な入力を適用範囲から除き、反例を明示した。",
        reason="追加の反証で示された一様入力の例に回答した。",
    )
    _complete(w, quest, note, 3)


def test_completion_summary_boundary_counts_characters(tmp_path):
    w = Workspace(tmp_path)
    quest, note, _, _, _, _ = _answered_note(w)
    assert len(SUMMARY) >= 200
    short = SUMMARY[:199]
    minimum = SUMMARY[:200]
    assert len(short) == 199
    assert len(minimum) == 200
    assert len(short.encode("utf-8")) > 200
    _complete(w, quest, note, 2, body=short, expected=400)
    _complete(w, quest, note, 2, body=minimum)


def test_verified_completion_requires_independent_replication(tmp_path):
    w = Workspace(tmp_path)
    quest, note, review, creator, member, member_id = _answered_note(
        w, status="verified"
    )
    view = _view(w)
    assert _quality(view, quest, note, 2)["status"] == "verified"
    assert _one(view["reviews"], id=review)["answered"] == 2
    assert _one(view["note"], id=note, version=2)["who"] == creator
    assert not _matching(view["reviews"], note=note, kind="replicate")

    # The independent replication requirement is evaluated at completion.
    _complete(w, quest, note, 2, expected=400)
    replication = _replicate(w, quest, note, 2, member, member_id)
    row = _one(_view(w)["reviews"], id=replication)
    assert row["who"] != creator
    assert row["version"] == 2
    _complete(w, quest, note, 2)


def test_answered_self_review_alone_cannot_verify_quest(tmp_path):
    w = Workspace(tmp_path)
    quest, creator, member, member_id = _setup_quest(w)
    note = _create_note(w, quest)
    self_review = _review(w, quest, note, 1, "self")
    _revise(w, quest, note, 1, [self_review], status="verified")
    review = _one(_view(w)["reviews"], id=self_review)
    assert review["who"] == creator
    assert review["answered"] == 2
    _complete(w, quest, note, 2, expected=400)

    _replicate(w, quest, note, 2, member, member_id)
    _complete(w, quest, note, 2)


def test_completion_and_reopening_preserve_research_history(tmp_path):
    w = Workspace(tmp_path)
    quest, note, review, creator, member, member_id = _answered_note(w)
    before = _view(w)
    prior_events = _matching(before["events"], quest=quest)
    preserved = {
        name: _rows_snapshot(before[name])
        for name in ("note", "quality", "reviews", "participants")
    }

    _complete(w, quest, note, 2, client=member)
    done = _view(w)
    assert _one(done["quests"], id=quest)["state"] == "done"
    done_events = _matching(done["events"], quest=quest)
    completion_events = _new_events(prior_events, done_events)
    assert any(
        event["who"] == member_id
        and event["note"] == note
        and event["version"] == 2
        and event["body"] == SUMMARY
        for event in completion_events
    )
    for name, snapshot in preserved.items():
        assert _rows_snapshot(done[name]) == snapshot

    reason = "追加の合成入力で境界の例外が見つかったため再検討する。"
    _do(
        w,
        "reopen_quest",
        id=quest,
        body=reason,
        sources=REOPEN_SOURCES,
    )
    reopened = _view(w)
    assert _one(reopened["quests"], id=quest)["state"] == "open"
    reopened_events = _matching(reopened["events"], quest=quest)
    new_events = _new_events(done_events, reopened_events)
    assert any(
        event["who"] == creator
        and event["body"] == reason
        and event["sources"] == REOPEN_SOURCES
        for event in new_events
    )
    for name, snapshot in preserved.items():
        assert _rows_snapshot(reopened[name]) == snapshot
    assert _one(reopened["reviews"], id=review)["answered"] == 2
    assert _one(reopened["note"], id=note, version=1)["body"] == NOTE["body"]
    assert _one(reopened["note"], id=note, version=2)["body"] == (REVISION["body"])


@pytest.mark.parametrize(
    "changes",
    [
        {"body": ""},
        {"sources": ""},
        {"sources": "ftp://example.org/reopening"},
        {"sources": "https://example.org/valid\ninvalid"},
    ],
)
def test_invalid_reopening_preserves_done_state_and_history(tmp_path, changes):
    w = Workspace(tmp_path)
    quest, note, _, _, _, _ = _answered_note(w)
    _complete(w, quest, note, 2)
    fields = {
        "id": quest,
        "body": "別の合成入力で例外が見つかったため再開する。",
        "sources": REOPEN_SOURCES,
        **changes,
    }
    _do(w, "reopen_quest", expected=400, **fields)
    assert _quest_row(w, quest)["state"] == "done"


def test_review_cannot_target_note_from_a_different_quest(tmp_path):
    w = Workspace(tmp_path)
    quest, _, member, member_id = _setup_quest(w)
    note = _create_note(w, quest)
    other = _create_quest(w, title="別の架空格子の研究")
    _ensure_creator_joined(w, other)
    _join_member(w, other, member)

    fields = _review_fields(other, note, 1, "challenge")
    _do(w, "review", member, expected=400, **fields)
    _challenge(w, quest, note, 1, member, member_id)


@pytest.mark.parametrize("different_quest", [False, True])
def test_foreign_review_cannot_answer_or_partially_modify_note(
    tmp_path, different_quest
):
    w = Workspace(tmp_path)
    quest, _, member, member_id = _setup_quest(w)
    note = _create_note(w, quest)
    local_review = _challenge(w, quest, note, 1, member, member_id)

    other_quest = quest
    if different_quest:
        other_quest = _create_quest(w, title="独立した架空の境界研究")
        _ensure_creator_joined(w, other_quest)
        _join_member(w, other_quest, member)
    other_note = _create_note(
        w,
        other_quest,
        title="別の合成入力に関するノート",
        body="異なる入力条件に対する境界の寄与を調べる。",
    )
    foreign_review = _challenge(
        w,
        other_quest,
        other_note,
        1,
        member,
        member_id,
    )

    for responses in ([foreign_review], [local_review, foreign_review]):
        fields = _revision_fields(quest, note, 1, responses)
        _note(w, expected=400, **fields)
        view = _view(w)
        assert _one(view["reviews"], id=local_review)["answered"] == 0
        assert _one(view["reviews"], id=foreign_review)["answered"] == 0
        assert not _matching(view["note"], id=note, version=2)
        assert not _matching(view["quality"], note=note, version=2)

    _revise(w, quest, note, 1, [local_review])
    assert _one(_view(w)["reviews"], id=foreign_review)["answered"] == 0


def test_answered_review_on_another_note_cannot_enable_completion(tmp_path):
    w = Workspace(tmp_path)
    quest, note, review, _, _, _ = _answered_note(w)
    other_note = _create_note(
        w,
        quest,
        title="反証を受けていない別の合成格子ノート",
    )
    _revise(w, quest, other_note, 1)
    assert _one(_view(w)["reviews"], id=review)["answered"] == 2
    _complete(w, quest, other_note, 2, expected=400)
    _complete(w, quest, note, 2)


def test_independent_replication_must_belong_to_completed_note(tmp_path):
    w = Workspace(tmp_path)
    quest, note, _, _, member, member_id = _answered_note(w, status="verified")
    other_note = _create_note(
        w,
        quest,
        title="別の合成格子の独立再現対象",
    )
    _revise(w, quest, other_note, 1)
    _replicate(w, quest, other_note, 2, member, member_id)
    _complete(w, quest, note, 2, expected=400)
    _replicate(w, quest, note, 2, member, member_id)
    _complete(w, quest, note, 2)


def test_completion_cannot_use_answered_note_from_another_quest(tmp_path):
    w = Workspace(tmp_path)
    quest, note, _, _, member, _ = _answered_note(w)
    other = _create_quest(w, title="異なる条件での架空の検証")
    _ensure_creator_joined(w, other)
    _join_member(w, other, member)
    _complete(w, other, note, 2, expected=400)
    assert _quest_row(w, quest)["state"] == "open"
    _complete(w, quest, note, 2)
    assert _quest_row(w, other)["state"] == "open"
