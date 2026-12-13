import secrets, sqlite3, time, hashlib, json
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from croniter import croniter


def now():
    return int(time.time())


def uid():
    return secrets.token_hex(8)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


class Problem(Exception):
    def __init__(self, msg, code=400):
        self.msg, self.code = msg, code


def require(cond, msg="入力を確認してください", code=400):
    if not cond:
        raise Problem(msg, code)


def check(s, limit=120):
    require(
        isinstance(s, str) and 0 < len(s.strip()) <= limit and "\x00" not in s,
        f"1〜{limit}文字で入力してください",
    )
    return s.strip()


def due(expr, zone, t):
    try:
        require(
            len(expr.split()) == 5 and croniter.is_valid(expr),
            "cron は5項目で指定してください",
        )
        return int(
            croniter(expr, datetime.fromtimestamp(t, ZoneInfo(zone)))
            .get_next(datetime)
            .timestamp()
        )
    except (ValueError, KeyError, OverflowError, ZoneInfoNotFoundError) as exc:
        raise Problem("日時またはタイムゾーンが不正です") from exc


class DB:
    def __init__(self, path):
        self.home = Path(path).resolve()
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        (self.home / "assets").mkdir(exist_ok=True)
        self.path = self.home / "city.db"
        with self.open() as db:
            db.executescript(
                Path(__file__).with_name("schema.sql").read_text(encoding="utf8")
            )
            db.execute("BEGIN IMMEDIATE")
            if not one(db, "SELECT * FROM project"):
                seed(db)

    @contextmanager
    def open(self, write=False):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = lambda cur, row: dict(
            zip([col[0] for col in cur.description], row)
        )
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()


def rows(db, q, *args):
    return db.execute(q, args).fetchall()


def one(db, q, *args):
    return db.execute(q, args).fetchone()


def record(db, table, **d):
    db.execute(
        f"INSERT INTO {table} ({','.join(d)}) VALUES ({','.join('?' for _ in d)})",
        list(d.values()),
    )
    return d.get("id")


def update(db, table, key, **d):
    return db.execute(
        f"UPDATE {table} SET {','.join(k + '=?' for k in d)} WHERE id=?",
        [*d.values(), key],
    ).rowcount


def get(db, table, key, p=None):
    r = one(db, "SELECT * FROM " + table + " WHERE id=?", key)
    require(r and (p is None or p == r.get("p")), "対象が見つかりません", 404)
    return r


def member(db, p, who):
    m = one(db, "SELECT * FROM member WHERE p=? AND who=? AND active=1", p, who)
    require(m, "プロジェクトの参加権限がありません", 403)
    return m


def post(db, p, c, who, session, body, parent="", blob="", targets=()):
    get(db, "channel", c, p)
    if parent:
        root = get(db, "message", parent, p)
        require(root["c"] == c and not root["parent"], "返信先が正しくありません")
    if blob:
        get(db, "asset", blob, p)
    return record(
        db,
        "message",
        id=uid(),
        p=p,
        c=c,
        parent=parent,
        who=who,
        author=get(db, "person", who)["name"],
        session=session,
        body=body,
        created=now(),
        blob=blob,
        targets=json.dumps(targets),
    )


def new_project(db, name):
    p = record(db, "project", id=uid(), name=name)
    record(db, "member", p=p, who="owner", role="オーナー", service="manual", active=1)
    c = record(db, "channel", id=uid(), p=p, name="general", topic="連絡と相談")
    return p, c


def seed(db):
    for key, name, driver, on in [
        ("manual", "外部エージェント", "manual", 1),
        ("local", "ローカル試験", "demo", 1),
        ("codex", "Codex CLI", "codex", 0),
        ("claude", "Claude Code", "claude", 0),
        ("ollama", "Ollama", "ollama", 0),
        ("openai", "OpenAI互換", "openai", 0),
    ]:
        record(
            db,
            "service",
            id=key,
            name=name,
            driver=driver,
            model="gpt-6.3-astra" if driver == "codex" else "",
            effort="medium" if driver == "codex" else "",
            enabled=on,
        )
    record(
        db,
        "service",
        id="luna",
        name="Luna · 補助",
        driver="codex",
        model="gpt-6-luna",
        effort="medium",
        enabled=0,
    )
    record(
        db,
        "person",
        id="owner",
        name="あなた",
        role="オーナー",
        brief="",
        kind="human",
        color="#315b55",
    )
    from .labs import populate

    populate(db)
