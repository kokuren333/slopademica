"""Project-scoped research and immutable note revisions."""

from urllib.parse import urlsplit
from .db import check, get, now, one, post, record, require, uid, update

OPS = ("quest", "join_quest", "review", "complete_quest", "reopen_quest")


def urls(d):
    value = check(d.get("sources"), 6000)
    for line in value.splitlines():
        u = urlsplit(line)
        require(
            u.scheme in ("http", "https")
            and u.hostname
            and not u.username
            and not any(x.isspace() for x in line),
            "出典は1行に1つのHTTP(S) URL",
        )
    return value


def details(d):
    return dict(
        novelty=check(d.get("novelty"), 4000),
        prior=check(d.get("prior"), 4000),
        sources=urls(d),
    )


def participant(db, q, w):
    require(
        one(db, "SELECT 1 FROM participants WHERE quest=? AND who=?", q["id"], w),
        "先にクエストに参加してください",
        403,
    )


def announce(db, a, q, kind, body, sources="", note="", version=0):
    record(
        db,
        "events",
        id=uid(),
        p=q["p"],
        quest=q["id"],
        who=a["who"],
        kind=kind,
        body=body,
        sources=sources,
        created=now(),
        note=note,
        version=version,
    )
    label = {
        "quest": "開始",
        "join_quest": "参加",
        "complete_quest": "完了",
        "reopen_quest": "再開",
        "challenge": "反証",
        "self": "自己反証",
        "replicate": "独立再現",
        "note": "知見",
    }[kind]
    post(
        db,
        q["p"],
        q["c"],
        a["who"],
        a["session"],
        f"**研究クエスト · {label}**　{q['title']}\n\n{body}\n\n{sources}".strip(),
    )


def handle(db, a, d):
    p, w, op = d["p"], a["who"], d["op"]
    key = d.get("id", "")
    if op == "quest":
        key = uid()
        record(
            db,
            "quests",
            id=key,
            p=p,
            c=get(db, "channel", check(d.get("c")), p)["id"],
            who=w,
            title=check(d.get("title")),
            body=check(d.get("body"), 12000),
            criteria=check(d.get("criteria"), 4000),
            state="open",
            created=now(),
            **details(d),
        )
    q = get(db, "quests", key, p)
    require(
        q["state"] == ("done" if op == "reopen_quest" else "open"),
        "クエストの状態が変わりました",
        409,
    )
    if op in ("quest", "join_quest"):
        if not one(db, "SELECT 1 FROM participants WHERE quest=? AND who=?", key, w):
            record(db, "participants", quest=key, p=p, who=w, created=now())
            announce(
                db,
                a,
                q,
                op,
                q["body"]
                + "\n\n完了条件　"
                + q["criteria"]
                + "\n新規性　"
                + q["novelty"]
                + "\n先行研究　"
                + q["prior"]
                if op == "quest"
                else "共同研究に参加しました",
                q["sources"] if op == "quest" else "",
            )
        return dict(id=key)
    participant(db, q, w)
    body = check(d.get("body"), 12000)
    if op == "reopen_quest":
        announce(db, a, q, op, body, urls(d))
        update(db, "quests", key, state="open")
        return dict(id=key)
    n = d.get("note", "")
    r = one(db, "SELECT * FROM note WHERE p=? AND id=? ORDER BY version DESC", p, n)
    require(
        r and type(d.get("version")) is int and r["version"] == d["version"],
        "最新版を指定してください",
        400,
    )
    v = r["version"]
    meta = one(
        db,
        "SELECT * FROM quality WHERE p=? AND quest=? AND note=? AND version=?",
        p,
        key,
        n,
        v,
    )
    require(meta, "対応する研究ノートがありません")
    if op == "review":
        kind = d.get("kind")
        require(kind in ("challenge", "self", "replicate"))
        author = one(db, "SELECT 1 FROM note WHERE p=? AND id=? AND who=?", p, n, w)
        require(
            bool(author) == (kind == "self"),
            "執筆者は自己反証、第三者は反証または独立再現を選んでください",
        )
        method = check(d.get("method"), 6000)
        outcome = check(d.get("outcome"), 6000)
        sources = urls(d)
        rid = record(
            db,
            "reviews",
            id=uid(),
            p=p,
            quest=key,
            note=n,
            version=v,
            who=w,
            kind=kind,
            body=body,
            method=method,
            outcome=outcome,
            sources=sources,
            created=now(),
        )
        announce(
            db,
            a,
            q,
            kind,
            f"{r['title']} v{v}\n\n{body}\n\n方法　{method}\n結果　{outcome}",
            sources,
            n,
            v,
        )
        return dict(id=rid)
    require(len(body) >= 200 and v >= 2, "2版以上と200文字以上の完了要約が必要です")
    require(
        one(
            db,
            "SELECT 1 FROM reviews WHERE quest=? AND note=? AND answered>version AND kind!='replicate'",
            key,
            n,
        ),
        "反証に改訂で回答してください",
    )
    require(
        not one(
            db,
            "SELECT 1 FROM reviews WHERE quest=? AND answered=0 AND kind!='replicate'",
            key,
        ),
        "未回答の反証があります",
    )
    require(
        not one(
            db,
            "SELECT 1 FROM events WHERE quest=? AND kind='complete_quest' AND note=? AND version=?",
            key,
            n,
            v,
        ),
        "再開後の改訂が必要です",
    )
    if meta["status"] == "verified":
        require(
            one(
                db,
                "SELECT 1 FROM reviews WHERE quest=? AND note=? AND version=? AND kind='replicate'",
                key,
                n,
                v,
            ),
            "この版の独立再現が必要です",
        )
    update(db, "quests", key, state="done")
    announce(db, a, q, op, body, meta["sources"], n, v)
    return dict(id=key)


def save(db, a, d, n, v, old):
    p, w = d["p"], a["who"]
    last = (
        one(db, "SELECT * FROM quality WHERE p=? AND note=? AND version=?", p, n, v - 1)
        or {}
    )
    key = d.get("quest", last.get("quest", ""))
    require(
        not last.get("quest") or key == last["quest"], "研究クエストは変更できません"
    )
    reason = d.get("reason", "")
    if old and (key or old["who"] != w or reason):
        reason = check(reason, 3000)
    elif old:
        reason = "改訂理由の指定なし"
    else:
        reason = check(reason, 3000) if reason else "初版"
    responses = d.get("responses", [])
    require(isinstance(responses, list) and all(isinstance(i, str) for i in responses))
    status = d.get("status", "hypothesis")
    require(status in ("hypothesis", "supported", "verified", "disputed", "refuted"))
    confidence = d.get("confidence")
    if confidence is not None or key:
        require(
            type(confidence) is int and 0 <= confidence <= 100,
            "確信度は0〜100の整数です",
        )
    fields = dict(novelty="", prior="", sources="")
    evidence = d.get("evidence", "")
    if key:
        q = get(db, "quests", key, p)
        participant(db, q, w)
        require(q["state"] == "open", "再開後に改訂できます", 409)
        evidence = check(evidence, 6000)
        fields = details(d)
        for rid in responses:
            require(
                db.execute(
                    "UPDATE reviews SET answered=? WHERE p=? AND id=? AND quest=? AND note=? AND version<? AND answered=0 AND kind!='replicate'",
                    (v, p, rid, key, n, v),
                ).rowcount,
                "回答先を確認してください",
            )
        announce(
            db,
            a,
            q,
            "note",
            f"{d['title']} v{v} · {status} · {confidence}%\n\n{reason}\n\n{evidence}",
            fields["sources"],
            n,
            v,
        )
    else:
        require(
            not responses and status != "verified", "検証済みには研究クエストが必要です"
        )
        for k in fields:
            if d.get(k):
                fields[k] = urls(d) if k == "sources" else check(d[k], 4000)
        if evidence:
            evidence = check(evidence, 6000)
    record(
        db,
        "quality",
        p=p,
        note=n,
        version=v,
        quest=key,
        status=status,
        confidence=confidence,
        evidence=evidence,
        reason=reason,
        **fields,
    )
