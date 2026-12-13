import os, re, hashlib, hmac, secrets, sqlite3, logging, threading
from pathlib import Path
from functools import lru_cache
from urllib.parse import urlsplit
from flask import Flask, request, send_file, jsonify
from werkzeug.exceptions import HTTPException
from .db import get, member, now, one, uid, record, require, Problem, digest
from .actions import view, execute, audit, researcher
from .runner import binary


SESSION_SECONDS = 12 * 60 * 60


def session_digest(sid):
    return hashlib.sha256(sid.encode("ascii")).hexdigest()


def owner_session_proof(owner, sid_hash):
    return hmac.new(
        owner.encode("ascii"),
        b"slopademica/browser-session/v1:" + sid_hash.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()


def initialize_sessions(store):
    with store.open(True) as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS browser_session (
                sid_hash TEXT PRIMARY KEY NOT NULL,
                owner_proof TEXT,
                passport_digest TEXT,
                expires INTEGER NOT NULL,
                CHECK (
                    (owner_proof IS NOT NULL AND passport_digest IS NULL)
                    OR
                    (owner_proof IS NULL AND passport_digest IS NOT NULL)
                )
            )
            """
        )
        db.execute(
            """
            CREATE INDEX IF NOT EXISTS browser_session_expires
            ON browser_session(expires)
            """
        )
        db.execute("DELETE FROM browser_session WHERE expires<=?", (now(),))


@lru_cache
def jwks(issuer):
    import jwt

    return jwt.PyJWKClient(issuer + "/cdn-cgi/access/certs", timeout=5)


def access_check(team, aud):
    import jwt

    issuer = "https://" + team + ".cloudflareaccess.com"
    raw = request.headers.get("Cf-Access-Jwt-Assertion", "")
    try:
        key = jwks(issuer).get_signing_key_from_jwt(raw)
        jwt.decode(
            raw,
            key.key,
            algorithms=["RS256"],
            audience=aud,
            issuer=issuer,
            options={"require": ["exp", "iat", "aud", "iss"]},
        )
    except Exception:
        raise Problem("Cloudflare Access の認証が必要です", 401)


def remote_store():
    import boto3

    account = os.environ["SLOP_R2_ACCOUNT"]
    require(re.fullmatch("[a-f0-9]{32}", account), "R2 account")
    return boto3.client(
        "s3",
        endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
        region_name="auto",
        aws_access_key_id=os.environ["SLOP_R2_KEY"],
        aws_secret_access_key=os.environ["SLOP_R2_SECRET"],
    )


def create(store, owner, port=7310):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config.update(MAX_CONTENT_LENGTH=1024**3, MAX_FORM_MEMORY_SIZE=1024**2)
    team = os.getenv("SLOP_CF_TEAM", "")
    aud = os.getenv("SLOP_CF_AUD", "")
    origin = os.getenv("SLOP_ORIGIN", "").rstrip("/")
    cf = bool(team or aud or origin)
    if cf and not (
        re.fullmatch("[a-z0-9-]+", team)
        and aud
        and re.fullmatch("https://[A-Za-z0-9.-]+", origin)
    ):
        raise ValueError("Set SLOP_CF_TEAM, SLOP_CF_AUD and SLOP_ORIGIN together")
    origins = (
        {origin} if cf else {f"http://localhost:{port}", f"http://127.0.0.1:{port}"}
    )
    initialize_sessions(store)
    cookie_name = f"slop_{port}"
    mutex = threading.Lock()

    def owner_identity():
        return dict(owner=True, who="owner", session="console", p="")

    def passport_identity(db, key_digest):
        key = one(
            db,
            "SELECT * FROM passport WHERE digest=? AND revoked=0 AND expires>?",
            key_digest,
            now(),
        )
        require(key, "キーが無効または期限切れです", 401)
        member(db, key["p"], key["who"])
        return dict(owner=False, who=key["who"], session=key["session"], p=key["p"])

    def token_identity(db, token):
        require(
            isinstance(token, str) and token and token.isascii(),
            "認証できません",
            401,
        )
        if secrets.compare_digest(token, owner):
            return owner_identity()
        return passport_identity(db, digest(token))

    def cookie_digest():
        sid = request.cookies.get(cookie_name, "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", sid):
            return None
        return session_digest(sid)

    def browser_identity(db):
        sid_hash = cookie_digest()
        require(sid_hash, "ログインが必要です", 401)
        session = one(
            db,
            """
            SELECT owner_proof, passport_digest
            FROM browser_session
            WHERE sid_hash=? AND expires>?
            """,
            sid_hash,
            now(),
        )
        require(session, "ログインが必要です", 401)
        if session["owner_proof"] is not None:
            expected = owner_session_proof(owner, sid_hash)
            require(
                secrets.compare_digest(session["owner_proof"], expected),
                "ログインが必要です",
                401,
            )
            return owner_identity()
        return passport_identity(db, session["passport_digest"])

    def identity(db, token=None):
        if token is None:
            token = request.headers.get("Authorization", "").removeprefix("Bearer ")
            if not token:
                return browser_identity(db)
        return token_identity(db, token)

    @app.before_request
    def protect():
        require(
            request.host in {urlsplit(o).netloc for o in origins}, "Host rejected", 403
        )
        if cf:
            access_check(team, aud)
        if request.headers.get("Origin"):
            require(request.headers["Origin"] in origins, "Origin rejected", 403)
        if request.method == "POST":
            require(
                request.headers.get("X-City") == "1"
                and request.headers.get("Sec-Fetch-Site")
                not in ("cross-site", "same-site"),
                "Origin rejected",
                403,
            )
            if request.path != "/api/upload":
                require((request.content_length or 0) < 1048576, "大きすぎます")

    @app.after_request
    def secure(r):
        r.headers.update(
            {
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' blob:; media-src 'self' blob:",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, no-store",
                "Referrer-Policy": "no-referrer",
            }
        )
        return r

    @app.errorhandler(Exception)
    def handle(e):
        if isinstance(e, Problem):
            return jsonify(error=e.msg), e.code
        if isinstance(e, HTTPException):
            return jsonify(error=e.name), e.code
        if isinstance(e, sqlite3.IntegrityError):
            return jsonify(error="既に登録されています"), 409
        if isinstance(
            e, (ValueError, KeyError, TypeError, AttributeError, OverflowError)
        ):
            return jsonify(error="入力値を確認してください"), 400
        logging.error("Request failed: %s", type(e).__name__)
        return jsonify(error="処理に失敗しました"), 500

    @app.get("/")
    def home():
        return app.send_static_file("index.html")

    @app.post("/api/boot")
    def issue_boot():
        require(
            not cf
            and secrets.compare_digest(
                request.headers.get("Authorization", ""), "Bearer " + owner
            ),
            "オーナー専用です",
            403,
        )
        boot = secrets.token_urlsafe(32)
        with mutex:
            app.config["BOOT"] = (boot, now() + 60)
        return jsonify(boot=boot)

    @app.post("/api/login")
    def login():
        key = request.json.get("token", "")
        with mutex:
            boot = app.config.get("BOOT")
            if boot and now() < boot[1] and key == boot[0]:
                app.config.pop("BOOT")
                key = owner

        sid = secrets.token_urlsafe(32)
        sid_hash = session_digest(sid)
        with store.open(True) as db:
            a = token_identity(db, key)
            issued = now()
            db.execute(
                "DELETE FROM browser_session WHERE expires<=?",
                (issued,),
            )
            db.execute(
                """
                INSERT INTO browser_session
                    (sid_hash, owner_proof, passport_digest, expires)
                VALUES (?, ?, ?, ?)
                """,
                (
                    sid_hash,
                    owner_session_proof(owner, sid_hash) if a["owner"] else None,
                    None if a["owner"] else digest(key),
                    issued + SESSION_SECONDS,
                ),
            )

        r = jsonify(ok=True)
        r.set_cookie(
            cookie_name,
            sid,
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite="Strict",
            secure=cf,
        )
        return r

    @app.post("/api/logout")
    def logout():
        sid_hash = cookie_digest()
        if sid_hash:
            with store.open(True) as db:
                db.execute(
                    "DELETE FROM browser_session WHERE sid_hash=?",
                    (sid_hash,),
                )
        r = jsonify(ok=True)
        r.delete_cookie(
            cookie_name,
            httponly=True,
            samesite="Strict",
            secure=cf,
        )
        return r

    @app.get("/api/view")
    def workspace():
        with store.open() as db:
            db.execute("BEGIN")
            a = identity(db)
            p = (
                request.args.get("p")
                or a["p"]
                or one(db, "SELECT id FROM project ORDER BY rowid")["id"]
            )
            v = view(db, a, p)
            v["p"] = p
            from .roster import profiles

            allowed = {x["id"] for x in v["person"]}
            v["profiles"] = [x for x in profiles() if x["id"] in allowed]
            if a["owner"]:
                v["system"] = dict(
                    archive_days=int(os.getenv("SLOP_ARCHIVE_DAYS", "0")),
                    access=team or "localhost",
                    storage="R2" if os.getenv("SLOP_R2_BUCKET") else "local",
                    workers=int(os.getenv("SLOP_WORKERS", "2")),
                    drivers={
                        "codex": bool(binary("codex")),
                        "claude": bool(binary("claude")),
                        "openai": bool(os.getenv("SLOP_API_KEY")),
                    },
                )
            return jsonify(v)

    @app.post("/api/restore-thread")
    def restore_thread():
        from .archive import warm

        p = request.json["p"]
        root = request.json["root"]
        with store.open() as db:
            a = identity(db)
            require(a["owner"] or a["p"] == p, "権限がありません", 403)
            member(db, p, a["who"])
            get(db, "message", root, p)
        return jsonify(restored=warm(store, p, root))

    @app.post("/api/search")
    def search_api():
        from .knowledge import search

        with store.open() as db:
            db.execute("BEGIN")
            return jsonify(search(db, identity(db), request.json))

    @app.post("/api/do")
    def do():
        with store.open(True) as db:
            return jsonify(execute(db, identity(db), request.json))

    @app.post("/api/upload")
    def upload():
        with store.open() as db:
            a = identity(db)
            p = request.args.get("p")
            require(
                a["owner"] or researcher(db, p, a), "アップロード権限がありません", 403
            )
            member(db, p, a["who"])
        f = request.files["file"]
        name = Path(f.filename or "file").name[:180]
        media = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
            ".mp4": "video/mp4",
            ".webm": "video/webm",
            ".ogg": "audio/ogg",
            ".mp3": "audio/mpeg",
            ".wav": "audio/wav",
        }.get(Path(name).suffix.lower(), "application/octet-stream")
        key = uid()
        store_type = "r2" if os.environ.get("SLOP_R2_BUCKET") else "local"
        h = hashlib.sha256()
        size = 0
        while chunk := f.stream.read(1024**2):
            size += len(chunk)
            h.update(chunk)
        sha = h.hexdigest()
        require(size, "空のファイルです")
        f.stream.seek(0)
        if store_type == "r2":
            remote_store().upload_fileobj(
                f.stream, os.environ["SLOP_R2_BUCKET"], p + "/" + sha
            )
        else:
            path = store.home / "assets" / sha
            if not path.exists():
                tmp = store.home / "assets" / key
                f.save(tmp)
                os.replace(tmp, path)
        with store.open(True) as db:
            a = identity(db)
            require(
                a["owner"] or researcher(db, p, a), "アップロード権限がありません", 403
            )
            audit(db, p, a, "upload", key)
            record(
                db,
                "asset",
                id=key,
                p=p,
                name=name,
                media=media,
                sha=sha,
                size=size,
                created=now(),
                storage=store_type,
            )
            audit(db, p, a, "upload", key)
        return jsonify(id=key)

    @app.get("/files/<key>")
    def download(key):
        with store.open() as db:
            a = identity(db)
            asset = get(db, "asset", key)
            require(a["owner"] or a["p"] == asset["p"], "権限がありません", 403)
            member(db, asset["p"], a["who"])
        if asset["storage"] == "r2":
            kwargs = dict(
                Bucket=os.environ["SLOP_R2_BUCKET"], Key=asset["p"] + "/" + asset["sha"]
            )
            if request.range:
                bounds = request.range.range_for_length(asset["size"])
                require(bounds, "Range", 416)
                kwargs["Range"] = f"bytes={bounds[0]}-{bounds[1] - 1}"
            obj = remote_store().get_object(**kwargs)
            r = app.response_class(
                obj["Body"].iter_chunks(chunk_size=262144),
                status=206 if "Range" in kwargs else 200,
                content_type=asset["media"],
            )
            r.call_on_close(obj["Body"].close)
            r.headers["Accept-Ranges"] = "bytes"
            r.content_length = obj["ContentLength"]
            if "ContentRange" in obj:
                r.headers["Content-Range"] = obj["ContentRange"]
        else:
            r = send_file(
                store.home / "assets" / asset["sha"],
                mimetype=asset["media"],
                download_name=asset["name"],
                conditional=True,
            )
        if asset["media"] == "application/octet-stream":
            r.headers["Content-Disposition"] = "attachment"
        return r

    from .github import register

    register(app, store, identity, origin)
    return app
