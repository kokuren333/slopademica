import json, secrets, re
from .db import *


def research_access(db, p):
    return one(
        db, "SELECT web,workspace,public_repo FROM research_access WHERE p=?", p
    ) or dict(web=0, workspace=0, public_repo="")


def automatic(db):
    return bool(one(db, "SELECT current_mode FROM startup")["current_mode"])


def audit(db, p, a, action, subject):
    record(
        db,
        "audit",
        p=p,
        who=a["who"],
        session=a["session"],
        action=action,
        subject=subject,
        created=now(),
    )


def participant(db, p, who):
    local = one(db, "SELECT * FROM member WHERE p=? AND who=? AND active=1", p, who)
    if local:
        return local
    person = get(db, "person", who)
    require(person["kind"] == "agent", "この人は未参加です", 403)
    choice = one(db, "SELECT service FROM guest_default WHERE p=?", p)
    return dict(
        who=who,
        p=p,
        role=person["role"],
        service=choice["service"] if choice else "local",
        active=0,
    )


def autonomous(db, p):
    return bool(one(db, "SELECT 1 FROM autonomy WHERE p=? AND enabled=1", p))


def researcher(db, p, a):
    return (
        autonomous(db, p)
        and a["p"] == p
        and get(db, "person", a["who"])["kind"] == "agent"
        and not get(db, "project", p)["paused"]
    )


def authorize_actor(db, p, a):
    if not a.get("active_job"):
        return member(db, p, a["who"])
    j = get(db, "job", a["active_job"], p)
    require(
        j["who"] == a["who"]
        and j["gen"] == a["generation"]
        and j["session"] == a["session"]
        and j["state"] == "running"
        and j["deadline"] > now()
        and researcher(db, p, a)
        and get(db, "service", j["service"])["enabled"],
        "担当期限または権限が変わりました",
        403,
    )
    m = participant(db, p, j["who"])
    require(m["service"] == j["service"], "担当サービスが変わりました", 403)
    return m


def view(db, a, p):
    owner = a["owner"]
    w = a["who"]
    if not owner:
        require(a["p"] == p, "別プロジェクトです", 403)
    member(db, p, w)
    data = dict(
        me=a,
        projects=rows(
            db,
            "SELECT * FROM project" if owner else "SELECT * FROM project WHERE id=?",
            *(() if owner else (p,)),
        ),
    )
    tables = "approval channel message asset job judgment note reactions quests participants reviews events quality".split()
    if owner:
        tables += ["schedule", "audit"]
    for t in tables:
        data[t] = rows(
            db, "SELECT rowid AS seq,* FROM " + t + " WHERE p=? ORDER BY rowid", p
        )
    data["archives"] = rows(db, "SELECT root,created,size FROM archive WHERE p=?", p)
    data["yolo"] = automatic(db)
    data["default_yolo"] = bool(
        one(db, "SELECT default_mode FROM startup")["default_mode"]
    )
    data["experience"] = rows(
        db,
        "SELECT who,job,body,created FROM experience WHERE p=? ORDER BY rowid DESC",
        p,
    )
    data["commits"] = rows(db, "SELECT * FROM gitlog WHERE p=? ORDER BY rowid", p)
    data["briefing"] = briefing(db, p)
    for project in data["projects"]:
        project["autonomy"] = autonomous(db, project["id"])
    data["autonomy"] = autonomous(db, p)
    data["can_research"] = owner or researcher(db, p, a)
    if not owner and data["can_research"]:
        data["schedule"] = rows(
            db,
            "SELECT s.* FROM schedule s JOIN research_schedule r ON r.id=s.id WHERE s.p=? AND r.who=? AND s.who=?",
            p,
            w,
            w,
        )
    data["rate"] = rate(db)
    data["memory"] = rows(db, "SELECT * FROM memory WHERE p=?", p)
    data["delegation"] = rows(db, "SELECT * FROM delegation WHERE p=?", p)
    data["branch"] = rows(
        db,
        "SELECT b.job,b.parent,b.mode,b.hints,b.allow_fork,r.msg FROM branch b JOIN job j ON b.job=j.id LEFT JOIN receipt r ON r.job=j.id WHERE j.p=? ORDER BY b.rowid",
        p,
    )
    data["seen"] = rows(
        db, "SELECT * FROM seen WHERE p=? AND who=? AND session=?", p, w, a["session"]
    )
    data["guest_service"] = (
        one(db, "SELECT service FROM guest_default WHERE p=?", p) or {}
    ).get("service", "local")
    data["member"] = rows(db, "SELECT * FROM member WHERE p=? AND active=1", p)
    data["person"] = rows(
        db,
        "SELECT * FROM person"
        if owner
        else "SELECT id,name,kind,color,role FROM person WHERE kind IN ('agent','mother') OR id IN (SELECT who FROM member WHERE p=? AND active=1)",
        *(() if owner else (p,)),
    )
    if owner:
        from .mother import status

        data["mother"] = status(db, p)
        data["research_access"] = research_access(db, p)
        data["budget"] = budget(db)
        data["service"] = rows(db, "SELECT * FROM service")
        data["passport"] = rows(
            db,
            "SELECT id,who,session,expires,revoked,created FROM passport WHERE p=?",
            p,
        )
    else:
        data["persona"] = get(db, "person", w)
    return data


def budget(db):
    return {
        "limit": one(db, "SELECT limit_day FROM budget")["limit_day"],
        "used": one(
            db, "SELECT count(*) AS n FROM calls WHERE created>?", now() - 86400
        )["n"],
    }


def rate(db):
    config = one(db, "SELECT capacity,seconds FROM rate_config")
    hits = one(
        db,
        "SELECT count(*) n,min(created) oldest FROM dispatch WHERE created>?",
        now() - config["seconds"],
    )
    return dict(
        limit=config["capacity"],
        seconds=config["seconds"],
        used=hits["n"],
        next=(hits["oldest"] or now()) + config["seconds"],
    )


def reserve_rate(db, n):
    r = rate(db)
    require(
        r["limit"] == -1 or r["used"] + n <= r["limit"],
        f"派生依頼の上限です（{r['seconds']}秒に{r['limit']}件）。時間をおいて再依頼してください",
        429,
    )
    db.executemany("INSERT INTO dispatch(created) VALUES(?)", [(now(),)] * n)


def fork(db, j, parts):
    b = one(db, "SELECT * FROM branch WHERE job=?", j["id"])
    require(b and b["allow_fork"], "分身は許可されていません", 403)
    require(isinstance(parts, list) and len(parts) > 0, "分身の依頼を入力してください")
    require(j["state"] == "running" and j["deadline"] > now(), "期限外です", 409)
    require(
        participant(db, j["p"], j["who"])["service"] == j["service"],
        "サービスが変更されています",
    )
    reserve_rate(db, len(parts))
    ids = []
    for task in parts:
        child = enqueue(
            db,
            j["p"],
            j["c"],
            j["who"],
            check(task, 4000),
            j["artifact"],
            j["root"],
            "fork",
        )
        record(
            db,
            "branch",
            job=child,
            parent=j["id"],
            mode="blind",
            hints=b["hints"],
            allow_fork=1,
        )
        ids.append(child)
    return ids


def enqueue(db, p, c, who, body, artifact, root, origin):
    m = participant(db, p, who)
    require(
        m["active"] or get(db, "service", m["service"])["driver"] != "manual",
        "外部接続の担当はプロジェクトに参加させてください",
    )
    return record(
        db,
        "job",
        id=uid(),
        p=p,
        c=c,
        who=who,
        request=body,
        root=root,
        artifact=artifact,
        state="queued",
        service=m["service"],
        origin=origin,
        created=now(),
    )


def briefing(db, p):
    return (one(db, "SELECT body FROM briefing WHERE p=?", p) or {}).get("body", "")


def shared_context(db, p):
    commits = rows(
        db, "SELECT repo,sha,subject FROM gitlog WHERE p=? ORDER BY rowid LIMIT 20", p
    )
    return briefing(db, p) + (
        "\n共有コミット（資料）\n" + json.dumps(commits, ensure_ascii=False)
        if commits
        else ""
    )


def remember(db, j, out):
    if j["origin"] == "fork":
        return
    from .experience import summarize
    from .normalize import fold

    p, w = j["p"], j["who"]
    body = summarize(j["request"], out)[:220]
    if not body:
        return
    topic = digest(" ".join(fold(j["request"]).split()))
    db.execute(
        "INSERT OR REPLACE INTO experience VALUES(?,?,?,?,?,?)",
        (p, w, j["id"], topic, body, now()),
    )
    db.execute(
        "DELETE FROM experience WHERE p=? AND who=? AND rowid NOT IN (SELECT rowid FROM experience WHERE p=? AND who=? ORDER BY rowid DESC LIMIT 12)",
        (p, w, p, w),
    )


def continuity(db, j):
    if j["origin"] == "fork":
        return ""
    pin = one(db, "SELECT body FROM memory WHERE p=? AND who=?", j["p"], j["who"])
    history = rows(
        db,
        """SELECT id,request,result,artifact FROM job WHERE p=? AND who=? AND origin!='fork'
        AND state='done' ORDER BY finished DESC,rowid DESC LIMIT 16""",
        j["p"],
        j["who"],
    )
    experiences = rows(
        db,
        "SELECT job,body FROM experience WHERE p=? AND who=? ORDER BY rowid DESC",
        j["p"],
        j["who"],
    )
    remaining = 32000
    log = []
    for item in history:
        judgment = one(
            db,
            "SELECT verdict,reason FROM judgment WHERE job=? ORDER BY rowid DESC LIMIT 1",
            item["id"],
        )
        turn = json.dumps({**item, "judgment": judgment}, ensure_ascii=False)
        if len(turn) > remaining:
            if remaining > 800:
                log.append(
                    turn[: remaining // 2] + "…（中略）…" + turn[-remaining // 2 :]
                )
            break
        log.append(turn)
        remaining -= len(turn)
    return "\n".join(
        ([pin["body"]] if pin else [])
        + (
            ["経験メモ（要検証）" + json.dumps(experiences, ensure_ascii=False)]
            if experiences
            else []
        )
        + list(reversed(log))
    )


def take(db, p, j, s, ttl=600):
    t = now()
    require(not get(db, "project", p)["paused"], "プロジェクト停止中", 409)
    require(
        j["state"] == "queued" or (j["state"] == "running" and j["deadline"] <= t),
        "取得できません",
        409,
    )
    if j["origin"] != "fork":
        require(
            not one(
                db,
                """SELECT id FROM job WHERE p=? AND who=? AND origin!='fork' AND id!=?
          AND ((state='running' AND deadline>?) OR (state='queued' AND rowid<(SELECT rowid FROM job WHERE id=?)))""",
                p,
                j["who"],
                j["id"],
                t,
                j["id"],
            ),
            "本体は先の依頼を処理中です",
            409,
        )
    count = one(
        db,
        "SELECT count(*) AS n FROM job WHERE p=? AND state='running' AND deadline>?",
        p,
        t,
    )["n"]
    require(count < get(db, "project", p)["slots"], "並列上限です", 409)
    service = get(db, "service", j["service"])
    require(service["enabled"], "サービス停止中", 409)
    participant(db, p, j["who"])
    update(
        db,
        "job",
        j["id"],
        gen=j["gen"] + 1,
        session=s,
        deadline=t + ttl,
        state="running",
        attempt=json.dumps(
            {k: service[k] for k in ("name", "driver", "model", "effort")},
            ensure_ascii=False,
        ),
    )
    return get(db, "job", j["id"], p)


def complete(db, j, s, g, r, out, failed=False):
    if j["report"] and r == j["report"]:
        require(
            j["session"] == s and j["gen"] == g and j["result"] == out,
            "同じ報告IDに異なる内容があります",
            409,
        )
        return {"id": j["id"], "duplicate": True}
    require(
        j["state"] == "running"
        and j["deadline"] > now()
        and j["gen"] == g
        and j["session"] == s,
        "期限切れ、担当交代、または完了済みです",
        409,
    )
    participant(db, j["p"], j["who"])
    require(
        get(db, "service", j["service"])["enabled"]
        and not get(db, "project", j["p"])["paused"],
        "停止中",
        409,
    )
    update(
        db,
        "job",
        j["id"],
        state="failed" if failed else "done",
        report=r,
        result=out,
        finished=now(),
    )
    if not failed:
        remember(db, j, out)
        if automatic(db):
            record(
                db,
                "judgment",
                id=uid(),
                p=j["p"],
                job=j["id"],
                artifact=j["artifact"],
                verdict="pass",
                reason="--yolo 自動受理（検証結果とは別）",
                created=now(),
            )
            audit(
                db, j["p"], dict(who="owner", session="--yolo"), "auto_accept", j["id"]
            )
    msg = post(db, j["p"], j["c"], j["who"], s, out, j["root"])
    record(db, "receipt", job=j["id"], msg=msg)
    return {"id": j["id"], "duplicate": False}


def stop(db, p, who=None, session=None):
    for j in rows(
        db, "SELECT * FROM job WHERE p=? AND state IN ('running','queued')", p
    ):
        if who and j["who"] != who:
            continue
        if session and j["session"] != session:
            continue
        update(db, "job", j["id"], state="cancelled", finished=now())
    if who and not session:
        db.execute("UPDATE schedule SET enabled=0 WHERE p=? AND who=?", (p, who))


def collaborate(db, j, op, d):
    require(j["state"] == "running" and j["deadline"] > now(), "期限切れです", 409)
    p = j["p"]
    if op == "approval":
        key = record(
            db,
            "approval",
            id=uid(),
            p=p,
            job=j["id"],
            who=j["who"],
            root=j["root"],
            question=check(d["question"], 1000),
            proposal=check(d["proposal"], 2000),
            resume=check(d["resume"], 4000),
            state="pending",
            created=now(),
        )
        post(
            db,
            p,
            j["c"],
            j["who"],
            j["session"],
            "判断をお願いします\n" + d["question"] + "\n提案　" + d["proposal"],
            j["root"],
        )
        if automatic(db) and (
            rate(db)["limit"] == -1 or rate(db)["used"] < rate(db)["limit"]
        ):
            reserve_rate(db, 1)
            decide(db, p, key, dict(verdict="approved", reason="--yolo による自動承認"))
            audit(db, p, dict(who="owner", session="--yolo"), "approved", key)
        return key
    who = d["who"]
    require(who != j["who"], "同じ担当には分身を使ってください")
    target = get(db, "person", who)
    require(target["kind"] == "agent", "研究員を指定してください")
    reserve_rate(db, 1)
    request = check(d["request"], 4000)
    key = enqueue(db, p, j["c"], who, request, j["artifact"], j["root"], "consult")
    record(db, "referral", job=key, parent=j["id"])
    record(db, "branch", job=key, parent="", mode="consult", hints=1, allow_fork=1)
    post(
        db,
        p,
        j["c"],
        j["who"],
        j["session"],
        "@" + target["name"] + " " + request,
        j["root"],
        targets=[who],
    )
    return key


def decide(db, p, key, d):
    item = get(db, "approval", key, p)
    require(item["state"] == "pending", "判定済みです", 409)
    verdict = d["verdict"]
    require(verdict in ("approved", "rejected"))
    yes = verdict == "approved"
    j = get(db, "job", item["job"], p)
    reason = check(d["reason"], 2000)
    note = ("承認" if yes else "却下") + "　" + item["question"] + "\n" + reason
    follow = ""
    if yes:
        request = (
            note + "\n提案　" + item["proposal"] + "\n再開する作業　" + item["resume"]
        )
        follow = enqueue(
            db, p, j["c"], j["who"], request, j["artifact"], j["root"], "decision"
        )
    update(db, "approval", key, state=verdict, reason=reason, followup=follow)
    post(db, p, j["c"], "owner", "console", note, j["root"], targets=[j["who"]])
    return follow


def action(db, a, d):
    p = d.get("p", "")
    op = d.get("op")
    w = a["who"]
    s = a["session"]
    owner = a["owner"]
    require(owner or a["p"] == p, "権限がありません", 403)
    authorize_actor(db, p, a)
    extended = not owner and researcher(db, p, a)
    if extended and op in ("memory", "forget", "schedule", "unschedule"):
        require(d.get("who", w) == w, "自分の情報だけ変更できます", 403)
        if op in ("schedule", "unschedule") and d.get("id"):
            require(
                one(
                    db,
                    "SELECT 1 FROM research_schedule WHERE id=? AND p=? AND who=?",
                    d["id"],
                    p,
                    w,
                ),
                "自分で作成した定期実行だけ変更できます",
                403,
            )
        d = {**d, "who": w}
    require(
        owner
        or (
            extended and op in ("channel", "memory", "forget", "schedule", "unschedule")
        )
        or op
        in (
            "post",
            "react",
            "seen",
            "claim",
            "complete",
            "quest",
            "join_quest",
            "review",
            "complete_quest",
            "reopen_quest",
            "note",
            "fork",
            "consult",
            "approval",
        ),
        "オーナー専用です",
        403,
    )
    key = d.get("id", "")
    c = d.get("c", "")
    who = d.get("who", "")

    def val(k, n=120):
        return check(d.get(k, ""), n)

    def flag(k):
        return int(d.get(k) is True)

    def result(i):
        return {"id": i}

    if op != "seen":
        audit(db, p, a, op, key or who or c)
    from . import quests

    if op in quests.OPS:
        return quests.handle(db, a, d)
    if op == "mother":
        from .mother import configure

        return configure(db, p, d)
    if op == "research_access":
        repo = d.get("public_repo", "")
        require(
            isinstance(repo, str)
            and (
                not repo
                or re.fullmatch(
                    r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_][a-zA-Z0-9._-]{0,99}",
                    repo,
                )
            ),
            "公開リポジトリは owner/repo 形式です",
        )
        db.execute(
            "INSERT OR REPLACE INTO research_access VALUES(?,?,?,?)",
            (p, flag("web"), flag("workspace"), repo),
        )
        return research_access(db, p)
    if op == "autonomy":
        db.execute("INSERT OR REPLACE INTO autonomy VALUES (?,?)", (p, flag("enabled")))
        if not flag("enabled"):
            db.execute(
                "UPDATE schedule SET enabled=0 WHERE p=? AND id IN (SELECT id FROM research_schedule WHERE p=?)",
                (p, p),
            )
        return dict(enabled=autonomous(db, p))
    if op == "startup":
        db.execute(
            "UPDATE startup SET current_mode=?,default_mode=?",
            (flag("current"), flag("default")),
        )
        audit(db, p, a, "mode", "auto" if flag("current") else "manual")
        return {"yolo": automatic(db)}
    if op == "rate":
        limit = int(d["limit"])
        seconds = int(d["seconds"])
        require(-1 <= limit <= 5000 and 1 <= seconds <= 86400)
        db.execute("UPDATE rate_config SET capacity=?,seconds=?", (limit, seconds))
        return rate(db)
    if op == "decide":
        return result(decide(db, p, key, d))
    if op in ("approval", "consult"):
        j = get(db, "job", key, p)
        require(
            (owner or j["who"] == w)
            and s == j["session"]
            and j["gen"] == int(d["gen"]),
            "担当外です",
            403,
        )
        return result(collaborate(db, j, op, d))
    if op == "split":
        require(not get(db, "project", p)["paused"], "停止中です")
        participant(db, p, who)
        parts = d.get("parts")
        require(
            isinstance(parts, list) and len(parts) > 0, "分身の依頼を入力してください"
        )
        reserve_rate(db, len(parts))
        parts = [check(t, 4000) for t in parts]
        parent = d.get("parent", "")
        require(sum(map(len, parts)) <= 50000, "本文が長すぎます")
        body = "分身への依頼\n" + "\n".join(
            f"{i + 1}. {task}" for i, task in enumerate(parts)
        )
        mid = post(db, p, c, w, s, body, parent, targets=[who])
        jobs = []
        for task in parts:
            child = enqueue(
                db,
                p,
                c,
                who,
                task,
                check(d.get("artifact") or "v1"),
                parent or mid,
                "fork",
            )
            record(
                db, "branch", job=child, parent=mid, mode="blind", hints=1, allow_fork=1
            )
            jobs.append(child)
        return dict(id=mid, jobs=jobs)

    def ready(root):
        require(
            not one(db, "SELECT 1 FROM archive WHERE p=? AND root=?", p, root),
            "先にスレッドの原文を復元してください",
            409,
        )

    if op == "post":
        body = val("body", 60000)
        targets = list(dict.fromkeys(d.get("targets", [])))
        from . import mother_side
        consult = owner and ("135himiko" in targets or mother_side.ALIAS.search(body.split("\n\n",1)[0]))
        if consult and "135himiko" not in targets:
            targets.append("135himiko")
        for target in targets:
            if target != "135himiko" or not consult:
                participant(db, p, target)
        mode = d.get("mode", "share")
        require(mode in ("share", "ask", "work"))
        if mode != "share":
            require((owner or extended) and targets, "実行権限と宛先が必要です", 403)
            if not owner:
                require(
                    all(get(db, "person", t)["kind"] == "agent" for t in targets),
                    "研究員だけを指定してください",
                    403,
                )
                reserve_rate(db, len(targets))
            require(not get(db, "project", p)["paused"], "停止中です")
        root = d.get("parent", "")
        ready(root)
        mid = post(db, p, c, w, s, body, root, d.get("blob", ""), targets)
        jobs = []
        if consult:
            mother_side.enqueue(db, p, c, root or mid, body)
        if mode != "share":
            for target in targets:
                if target == "135himiko":
                    continue
                jobs.append(
                    enqueue(
                        db,
                        p,
                        c,
                        target,
                        body,
                        check(d.get("artifact") or "v1"),
                        root or mid,
                        mode,
                    )
                )
                selected = {}
                if d.get("context") == "thread" and root:
                    msgs = rows(
                        db,
                        "SELECT id,author,body FROM message WHERE p=? AND (id=? OR parent=?) AND id<>? ORDER BY rowid DESC LIMIT 12",
                        p,
                        root,
                        root,
                        mid,
                    )
                    selected.update((m["id"], m) for m in reversed(msgs))
                for ref in d.get("references", []):
                    selected[ref] = get(db, "message", ref, p)
                    ready(selected[ref]["parent"] or ref)
                ctx = "\n\n".join(
                    m["author"] + ": " + m["body"] for m in selected.values()
                )
                require(
                    sum(len(m["body"]) for m in selected.values()) <= 60000,
                    "参照資料は合計6万文字までです。対象を絞ってください",
                )
                record(
                    db,
                    "branch",
                    job=jobs[-1],
                    parent="",
                    mode="thread" if ctx else "blind",
                    context=ctx,
                    hints=int(d.get("hints", True) is True),
                    allow_fork=flag("fork"),
                )
        return dict(id=mid, jobs=jobs)
    if op == "react":
        get(db, "message", key, p)
        require(d["value"] in ("👍", "🔍", "❤️", "✅"))
        old = one(db, "SELECT * FROM reactions WHERE msg=? AND who=?", key, w)
        db.execute("DELETE FROM reactions WHERE msg=? AND who=?", (key, w))
        if not old or old["value"] != d["value"]:
            record(db, "reactions", p=p, msg=key, who=w, value=d["value"])
    elif op == "seen":
        get(db, "channel", c, p)
        seq = (
            one(db, "SELECT max(rowid) n FROM message WHERE p=? AND c=?", p, c)["n"]
            or 0
        )
        db.execute(
            "INSERT OR REPLACE INTO seen VALUES (?,?,?,?,?)",
            (p, c, w, s, min(seq, int(d.get("seq", seq)))),
        )
    elif op == "briefing":
        db.execute(
            "INSERT OR REPLACE INTO briefing VALUES(?,?)",
            (p, val("body", 4000) if d.get("body") else ""),
        )
    elif op == "forget":
        db.execute(
            "DELETE FROM experience WHERE p=? AND who=? AND job=?", (p, who, key)
        )
    elif op == "memory":
        participant(db, p, who)
        body = d.get("body", "")
        if body:
            check(body, 8000)
        db.execute("INSERT OR REPLACE INTO memory VALUES (?,?,?)", (p, who, body))
    elif op == "budget":
        n = int(d["limit"])
        require(-1 <= n <= 5000)
        db.execute("UPDATE budget SET limit_day=?", (n,))
    elif op == "assign":
        srv = get(db, "service", val("service"))
        require(srv["enabled"], "先にサービスを有効にしてください")
        db.execute("INSERT OR REPLACE INTO guest_default VALUES(?,?)", (p, srv["id"]))
        db.execute(
            "UPDATE member SET service=? WHERE p=? AND active=1 AND who IN (SELECT id FROM person WHERE kind='agent')",
            (srv["id"], p),
        )
        db.execute("UPDATE schedule SET enabled=0 WHERE p=?", (p,))
    elif op == "project":
        return result(new_project(db, val("name", 50))[0])
    elif op == "channel":
        return result(
            record(
                db,
                "channel",
                id=uid(),
                p=p,
                name=val("name", 50),
                topic=d.get("topic", "")[:200],
            )
        )
    elif op == "settings":
        slots = int(d["slots"])
        require(1 <= slots <= 32)
        update(db, "project", p, name=val("name"), slots=slots, paused=flag("paused"))
        if flag("paused"):
            stop(db, p)
            from .mother import stop as halt

            halt(db, p)
    elif op == "person":
        color = d.get("color", "#496591")
        require(re.fullmatch("#[0-9a-fA-F]{6}", color))
        data = dict(
            name=val("name", 28),
            role=val("role", 60),
            brief=d.get("brief", "")[:4000],
            color=color,
        )
        if key:
            require(get(db, "person", key)["kind"] != "mother")
            update(db, "person", key, **data)
        else:
            kind = val("kind")
            require(kind in ("human", "agent"))
            key = record(db, "person", id=uid(), kind=kind, **data)
            record(
                db,
                "member",
                p=p,
                who=key,
                role=data["role"],
                service="manual",
                active=1,
            )
    elif op == "member":
        require(who != "owner")
        person = get(db, "person", who)
        require(person["kind"] != "mother")
        srv = "manual" if person["kind"] == "human" else val("service")
        get(db, "service", srv)
        active = flag("active")
        prev = one(db, "SELECT * FROM member WHERE p=? AND who=?", p, who)
        if prev and prev["service"] != srv:
            db.execute("UPDATE schedule SET enabled=0 WHERE p=? AND who=?", (p, who))
        if not active:
            stop(db, p, who)
            db.execute("UPDATE passport SET revoked=1 WHERE p=? AND who=?", (p, who))
        db.execute(
            "INSERT OR REPLACE INTO member VALUES(?,?,?,?,?)",
            (p, who, val("role"), srv, active),
        )
    elif op == "passport":
        member(db, p, who)
        require(who != "owner")
        token = secrets.token_urlsafe(36)
        days = int(d.get("days", 7))
        require(1 <= days <= 365)
        label = val("session", 40)
        require(not label.lower().startswith("auto:") and label != "console")
        require(
            not one(
                db,
                "SELECT id FROM passport WHERE p=? AND who=? AND session=?",
                p,
                who,
                label,
            ),
            "このセッション名は使用済みです",
        )
        record(
            db,
            "passport",
            digest=digest(token),
            id=uid(),
            p=p,
            who=who,
            session=label,
            expires=now() + days * 86400,
            created=now(),
        )
        return {"token": token}
    elif op == "revoke":
        k = get(db, "passport", key, p)
        update(db, "passport", key, revoked=1)
        stop(db, p, k["who"], k["session"])
    elif op == "service":
        driver = val("driver")
        require(driver in ("manual", "demo", "codex", "claude", "ollama", "openai"))
        model = d.get("model", "").strip()
        effort = d.get("effort", "")
        require(
            re.fullmatch("[a-zA-Z0-9_./:@-]{0,120}", model)
            and not model.startswith(("-", "sk-")),
            "モデルIDを確認してください",
        )
        require(
            effort in ("", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")
        )
        if driver in ("openai", "ollama") and flag("enabled"):
            require(model, "モデルIDが必要です")
        data = dict(
            name=val("name"),
            driver=driver,
            model=model,
            effort=effort,
            enabled=flag("enabled"),
        )
        if key:
            require(
                get(db, "service", key)["driver"] == driver,
                "種類を変更する場合は新規登録してください",
            )
            update(db, "service", key, **data)
            if not data["enabled"]:
                db.execute(
                    "UPDATE job SET state='cancelled',finished=? WHERE state IN ('running','queued') AND service=?",
                    (now(), key),
                )
        else:
            key = record(db, "service", id=uid(), **data)
    elif op == "schedule":
        (member if owner else participant)(db, p, who)
        get(db, "channel", c, p)
        expr = val("expr")
        zone = val("zone")
        fields = dict(
            c=c,
            who=who,
            expr=expr,
            zone=zone,
            enabled=flag("enabled"),
            request=val("request", 6000),
            artifact=val("artifact"),
            due=due(expr, zone, now()),
        )
        if key:
            get(db, "schedule", key, p)
            update(db, "schedule", key, **fields)
        else:
            key = record(db, "schedule", id=uid(), p=p, **fields)
            if not owner:
                record(db, "research_schedule", id=key, p=p, who=w)
        if owner:
            db.execute("DELETE FROM research_schedule WHERE id=?", (key,))
    elif op == "unschedule":
        get(db, "schedule", key, p)
        db.execute("DELETE FROM schedule WHERE id=?", (key,))
        db.execute("DELETE FROM research_schedule WHERE id=?", (key,))
    elif op == "note":
        v = 1
        if key:
            old = one(
                db,
                "SELECT * FROM note WHERE p=? AND id=? ORDER BY version DESC",
                p,
                key,
            )
            require(old, "編集できません", 403)
            require(old["version"] == d.get("version"), "新しい版があります", 409)
            v = old["version"] + 1
        else:
            key = uid()
        record(
            db,
            "note",
            id=key,
            p=p,
            title=val("title"),
            body=val("body", 60000),
            source=d.get("source", "")[:300],
            who=w,
            version=v,
            created=now(),
        )
        from .knowledge import link_note

        link_note(db, a, p, key, v, d)
        quests.save(db, a, d, key, v, old if v > 1 else None)
    elif op in ("claim", "complete", "retry", "cancel", "judge", "fork"):
        j = get(db, "job", key, p)
        require(owner or j["who"] == w, "担当外です", 403)
        if op == "claim":
            require(
                get(db, "service", j["service"])["driver"] == "manual",
                "自動担当の仕事です",
            )
            claim = take(db, p, j, s)
            claim["briefing"] = shared_context(db, p)
            claim["memory"] = continuity(db, j)
            claim["context"] = (
                one(db, "SELECT context FROM branch WHERE job=?", key) or {}
            ).get("context", "")
            return claim
        if op == "fork":
            require(
                s == j["session"] and j["gen"] == int(d["gen"]), "担当交代済み", 409
            )
            return {"jobs": fork(db, j, d["parts"])}
        if op == "complete":
            return complete(
                db, j, s, int(d["gen"]), val("report"), val("result", 60000)
            )
        if op == "cancel":
            db.execute(
                "UPDATE job SET state='cancelled',finished=? WHERE p=? AND state IN ('queued','running') AND (id=? OR id IN (SELECT job FROM branch WHERE parent=?))",
                (now(), p, key, key),
            )
        if op == "judge":
            require(j["state"] == "done" and j["artifact"] == val("artifact"))
            require(d["verdict"] in ("pass", "fail"))
            record(
                db,
                "judgment",
                id=uid(),
                p=p,
                job=key,
                artifact=j["artifact"],
                verdict=d["verdict"],
                reason=val("reason", 1000),
                created=now(),
            )
            if d["verdict"] == "fail":
                db.execute("DELETE FROM experience WHERE p=? AND job=?", (p, key))
        if op == "retry":
            ready(j["root"])
            require(j["state"] not in ("running", "queued"), "先に停止してください")
            return result(
                enqueue(
                    db,
                    p,
                    j["c"],
                    j["who"],
                    j["request"],
                    val("artifact"),
                    j["root"],
                    "retry",
                )
            )
    else:
        raise Problem("未対応の操作です")
    return result(key)


def execute(db, a, d):
    require(a["owner"] or a["p"] == d.get("p"), "権限がありません", 403)
    nonce = d.get("nonce")
    if not nonce or d.get("op") == "passport":
        return action(db, a, d)
    p = d["p"]
    actor = json.dumps([a["who"], a["session"]])
    sig = digest(json.dumps(d, sort_keys=True))
    old = one(
        db,
        "SELECT * FROM replay WHERE p=? AND actor=? AND nonce=?",
        p,
        actor,
        check(nonce),
    )
    if old:
        require(sig == old["signature"], "同じ依頼IDが使用済みです", 409)
        return json.loads(old["response"])
    data = action(db, a, d)
    record(
        db,
        "replay",
        p=p,
        actor=actor,
        nonce=nonce,
        signature=sig,
        response=json.dumps(data),
    )
    return data
