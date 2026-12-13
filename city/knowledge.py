"""Project-authorized search and durable citations of specific revisions."""

from .normalize import fold, snippet
from .db import require, one, rows, record
from .actions import authorize_actor

KINDS = ("message", "note", "job", "judgment", "approval", "asset", "commit")
QUERY = """SELECT e.*,p.name project,coalesce(c.name,'') channel,coalesce(u.name,'') author,
    a.root IS NOT NULL archived FROM evidence e
    LEFT JOIN quality q ON e.kind='note' AND q.note=e.id AND q.p=e.p AND q.version=e.version
    JOIN project p ON p.id=e.p
    LEFT JOIN channel c ON c.id=e.c AND c.p=e.p
    LEFT JOIN person u ON u.id=e.who
    LEFT JOIN archive a ON a.root=e.root AND a.p=e.p
    WHERE """


def ref(p, kind, key, version=0):
    return "/".join([p, kind, key, str(version)])


def _lookup(db, a, path):
    """Return authorized evidence or None when the revision is absent."""
    require(isinstance(path, str))
    fields = path.split("/")
    require(
        len(fields) == 4
        and fields[1] in KINDS
        and fields[3].isdigit()
        and len(fields[3]) < 16,
        "参照先が不正です",
    )
    p, kind, key, version = fields
    require(a["owner"] or p == a["p"], "別の案件は参照できません", 403)
    authorize_actor(db, p, a)
    require(path == ref(p, kind, key, int(version)))
    row = one(
        db,
        QUERY + "e.p=? AND e.kind=? AND e.id=? AND e.version=?",
        p,
        kind,
        key,
        int(version),
    )
    if row is None:
        return None
    row["archived"] = bool(row["archived"])
    row["ref"] = path
    return row


def resolve(db, a, path):
    row = _lookup(db, a, path)
    require(row, "参照先が見つかりません", 404)
    return row


def link_note(db, a, p, key, version, fields):
    src = ref(p, "note", key, version)
    source = fields.get("source", "")
    paths = fields.get("refs")
    if paths is None:
        paths = [
            t["dst"]
            for t in rows(
                db,
                "SELECT dst FROM citation WHERE src=?",
                ref(p, "note", key, version - 1),
            )
        ]
    require(isinstance(paths, list) and len(paths) <= 40, "参照は40件までです")
    if source and one(db, "SELECT id FROM message WHERE p=? AND id=?", p, source):
        paths = [*paths, ref(p, "message", source)]
    require(all(isinstance(t, str) for t in paths))
    for target in dict.fromkeys(paths):
        require(target != src, "同じ版は参照できません")
        resolve(db, a, target)
        record(db, "citation", src=src, dst=target)


def describe(row, terms=()):
    text = row["body"] or ""
    return dict(
        ref=ref(row["p"], row["kind"], row["id"], row["version"]),
        title=(row["title"] or "")[:120],
        project=row["project"],
        author=row["author"],
        channel=row["channel"],
        created=row["created"],
        archived=bool(row["archived"]),
        snippet=snippet(text, terms),
    )


def _describe_link(db, a, path):
    """Keep an authorized citation readable when its evidence disappears."""
    row = _lookup(db, a, path)
    if row is not None:
        return describe(row)
    return dict(
        ref=path,
        title="参照切れ",
        project="",
        author="",
        channel="",
        created=None,
        archived=False,
        snippet="参照先が現在の記録にありません。",
        missing=True,
    )


def related(db, a, path):
    item = resolve(db, a, path)
    result = dict(item=item, sources=[], backlinks=[])
    for direction, here, there in [
        ("sources", "src", "dst"),
        ("backlinks", "dst", "src"),
    ]:
        for link in rows(
            db, f"SELECT {there} target FROM citation WHERE {here}=?", path
        ):
            if not a["owner"] and not link["target"].startswith(a["p"] + "/"):
                continue
            result[direction].append(_describe_link(db, a, link["target"]))
    if item["kind"] == "message":
        r = one(db, "SELECT job FROM receipt WHERE msg=?", item["id"])
        if r:
            result["report_job"] = r["job"]
    return result


def search(db, a, d):
    p = d.get("p") or a["p"] or one(db, "SELECT id FROM project ORDER BY rowid")["id"]
    require(a["owner"] or p == a["p"], "別の案件は検索できません", 403)
    authorize_actor(db, p, a)
    if d.get("ref"):
        return related(db, a, d["ref"])
    term = d.get("q", "")
    require(isinstance(term, str) and len(term) <= 240, "検索語は240文字までです")
    terms = fold(term).split()
    kind = d.get("kind", "")
    require(not kind or kind in KINDS)
    offset = int(d.get("offset", 0))
    require(0 <= offset <= 10000000)
    clauses = ["1"]
    args = []
    if not (d.get("all") is True and a["owner"]):
        clauses.append("e.p=?")
        args.append(p)
    if kind:
        clauses.append("e.kind=?")
        args.append(kind)
    if d.get("latest") is True:
        clauses.append(
            "(e.kind!='note' OR e.version=(SELECT max(version) FROM note n WHERE n.id=e.id AND n.p=e.p))"
        )
    for k, expr in [
        ("who", "e.who=?"),
        ("c", "e.c=?"),
        ("after", "e.created>=?"),
        ("before", "e.created<?"),
    ]:
        if d.get(k):
            clauses.append(expr)
            args.append(d[k])
    if terms:

        def includes(*parts):
            haystack = fold(" ".join(str(t or "") for t in parts))
            return all(t in haystack for t in terms)

        db.create_function("includes", -1, includes)
        clauses.append(
            "includes(e.title,e.body,e.id,e.who,u.name,p.name,c.name,q.status,q.evidence,q.novelty,q.prior,q.sources,q.reason)"
        )
    sql = (
        QUERY
        + " AND ".join(clauses)
        + " ORDER BY e.created DESC,e.kind,e.id,e.version DESC LIMIT 41 OFFSET ?"
    )
    results = rows(db, sql, *args, offset)
    return dict(
        results=[describe(r, terms) for r in results[:40]], more=len(results) > 40
    )
