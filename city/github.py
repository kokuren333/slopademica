"""Single-owner GitHub App. The browser receives neither signing keys nor installation tokens."""

import base64, difflib, json, os, re, secrets, threading
from datetime import datetime, timezone
from urllib.parse import quote
import httpx, jwt
from flask import request, jsonify
from .db import get, one, rows, require, Problem, now, digest, check
from .actions import action, audit

PERMS = {"contents": "write", "pull_requests": "write"}


def api(path, token="", body=None, missing=False, *, method=None):
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        r = httpx.request(
            method or ("GET" if body is None else "POST"),
            "https://api.github.com" + path,
            headers=headers,
            json=body,
            timeout=25,
            trust_env=False,
        )
    except httpx.HTTPError:
        raise Problem("GitHub への接続に失敗しました", 502) from None
    if r.status_code == 404 and missing:
        return None
    require(
        r.is_success,
        f"GitHub HTTP {r.status_code}　インストール先、権限、ブランチ、リポジトリを確認してください",
        502,
    )
    return r.json()


def manifest(origin, org=""):
    require(
        not org or re.fullmatch("[A-Za-z0-9-]{1,39}", org), "組織名を確認してください"
    )
    scope = "organizations/" + org if org else "settings"
    return {
        "url": f"https://github.com/{scope}/apps/new",
        "manifest": {
            "name": "シンアマテラス型マザーコンピュータ-135himiko-"
            + secrets.token_hex(3),
            "url": origin,
            "redirect_url": origin + "/",
            "public": False,
            "default_permissions": PERMS,
            "default_events": [],
            "request_oauth_on_install": False,
        },
    }


def install(file, code):
    require(not file.exists(), "すでに登録されています", 409)
    require(re.fullmatch(r"[\w-]{5,256}", code), "登録コードが不正です")
    app = api("/app-manifests/" + code + "/conversions", body={})
    keep = {k: app[k] for k in ("slug", "id", "pem")}
    require(
        not app.get("public") and app["permissions"].get("contents") == "write",
        "Appの権限を確認してください",
    )
    keep["owner"] = app["owner"]["login"]
    data = json.dumps(keep)
    with os.fdopen(
        os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
    ) as f:
        f.write(data)
    return keep["slug"]


def validate_repo(repo):
    require(
        re.fullmatch(r"[a-zA-Z0-9-]{1,39}/[a-zA-Z0-9_.-]{1,100}", repo)
        and repo.split("/")[1] not in (".", ".."),
        "owner/repo の形式で指定してください",
    )


def validate_file(path):
    require(
        len(path) <= 220
        and all(re.fullmatch(r"[\w-][\w. -]*", x) for x in path.split("/")),
        "隠しファイルや特殊なパスは扱えません",
    )
    require(
        not re.search(
            r"(?i)(?:^|/)(?:id_rsa|id_ed25519|credentials|secrets?|r2\.json|github-app\.json)(?:[./]|$)|\.(pem|key|p12|pfx|env|db|sqlite|zip|log)$",
            path,
        ),
        "機密ファイルの可能性があります",
    )


def safe_content(value):
    require(
        isinstance(value, str) and len(value) <= 40000 and "\x00" not in value,
        "UTF-8 テキスト4万文字までです",
    )
    require(
        not re.search(
            r'-----BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_|sk-[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16}|(?i:(?:api_key|secret_access_key|password)\s*[:=]\s*["\x27]?[a-z\d_+/=-]{12,})',
            value,
        ),
        "機密情報の疑いがあるため停止しました",
    )
    return value


class Repo:
    def __init__(self, file, repo, write=False, *, read_pulls=False):
        validate_repo(repo)
        require(file.is_file(), "先にGitHub Appを登録してください")
        config = json.loads(file.read_text(encoding="utf8"))
        require(
            repo.split("/")[0].lower() == config["owner"].lower(),
            "App 所有者のリポジトリを選んでください",
        )
        t = now()
        token = jwt.encode(
            dict(iat=t - 60, exp=t + 480, iss=str(config["id"])),
            config["pem"],
            algorithm="RS256",
        )
        self.base = "/repos/" + repo
        self.bot = config["slug"] + "[bot]"
        installation = api(self.base + "/installation", token)
        perms = PERMS if write else {"contents": "read"}
        if read_pulls and not write:
            perms["pull_requests"] = "read"
        self.token = api(
            f"/app/installations/{installation['id']}/access_tokens",
            token,
            {"repositories": [repo.split("/")[1]], "permissions": perms},
        )["token"]
        info = self.call("")
        require(
            info["full_name"].lower() == repo.lower() and not info["archived"],
            "リポジトリを確認してください",
        )
        self.default = info["default_branch"]
        self.private = info["private"]
        self.repo_id = str(info["id"])

    def call(self, path, body=None, missing=False):
        return api(self.base + path, self.token, body, missing)

    def head(self):
        return self.call("/git/ref/heads/" + quote(self.default, safe="/"))["object"][
            "sha"
        ]

    def read(self, base, path):
        validate_file(path)
        tree = self.call("/git/commits/" + base)["tree"]["sha"]
        cursor = tree
        for i, part in enumerate(path.split("/")):
            listing = self.call("/git/trees/" + cursor)
            require(not listing.get("truncated"), "ツリーが大きすぎます")
            entry = next((x for x in listing["tree"] if x["path"] == part), None)
            if entry is None:
                return tree, "100644", ""
            if i < path.count("/"):
                require(entry["type"] == "tree", "通常のディレクトリのみ対応します")
                cursor = entry["sha"]
        require(
            entry["mode"] in ("100644", "100755") and entry.get("size", 0) <= 160000,
            "小さな通常ファイルを指定してください",
        )
        blob = self.call("/git/blobs/" + entry["sha"])
        return (
            tree,
            entry["mode"],
            safe_content(base64.b64decode(blob["content"]).decode("utf8")),
        )

    def push(self, draft, author, coauthors, guard=lambda: None, *, review_ready=False):
        repo = draft["repo"]
        owner = repo.split("/")[0]
        base = draft["base"]
        branch = draft["branch"]
        title = draft["title"]
        current = self.call("/git/ref/heads/" + branch, missing=True)
        if not current:
            require(
                self.head() == base,
                "ベースが変わりました。最新の版から再依頼してください",
                409,
            )
        guard()
        tree = self.call(
            "/git/trees",
            dict(
                base_tree=draft["tree"],
                tree=draft["changes"],
            ),
        )["sha"]
        bot = api("/users/" + quote(self.bot), self.token)
        stamp = datetime.fromtimestamp(draft["created"], timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        committer = dict(
            name=self.bot,
            email=f"{bot['id']}+{self.bot}@users.noreply.github.com",
            date=stamp,
        )
        if author is None:
            author = dict(name=self.bot, email=committer["email"])
        trailers = "".join(
            f"Co-authored-by: {x['name']} <{x['email']}>\n" for x in coauthors
        )
        message = title + ("\n\n" + trailers if trailers else "")
        guard()
        sha = self.call(
            "/git/commits",
            dict(
                message=message,
                tree=tree,
                parents=[base],
                author=dict(author, date=stamp),
                committer=committer,
            ),
        )["sha"]
        if current:
            require(
                current["object"]["sha"] == sha,
                "既存ブランチの内容が異なるため停止しました",
                409,
            )
        else:
            guard()
            self.call("/git/refs", dict(ref="refs/heads/" + branch, sha=sha))
        prs = self.call("/pulls?state=all&head=" + quote(owner + ":" + branch, safe=""))
        if prs:
            pr = prs[0]
        else:
            guard()
            pr = self.call(
                "/pulls",
                dict(
                    title=title,
                    head=branch,
                    base=draft["default_branch"],
                    draft=not review_ready,
                    body="Slopademica · AI contribution by "
                    + author["name"]
                    + "\n\nReview and tests required before merging.",
                ),
            )
        return sha, int(pr["number"])


def author(person):
    name = person["name"]
    require(
        person["kind"] == "agent" and re.fullmatch(r"[\w .ー・-]{1,40}", name),
        "作者の表示名を確認してください",
    )
    return dict(
        name=name + " (Slopademica AI)", email=person["id"] + "@slopademica.invalid"
    )


def summary(db, p, file):
    app = json.loads(file.read_text(encoding="utf8")) if file.exists() else {}
    return dict(
        slug=app.get("slug"),
        owner=app.get("owner"),
        repo=one(db, "SELECT * FROM github_repo WHERE p=?", p),
        work=rows(db, "SELECT * FROM github_work WHERE p=? ORDER BY rowid DESC", p),
    )


def sources(d, repo):
    paths = d.get("paths", [d.get("path")])
    require(isinstance(paths, list) and 1 <= len(paths) <= 20, "パスは1〜20個です")
    paths = [check(path, 220) for path in paths]
    require(len(set(paths)) == len(paths), "重複したパスがあります")
    for path in paths:
        validate_file(path)
    base = repo.head()
    files = {}
    for path in paths:
        tree, mode, source = repo.read(base, path)
        files[path] = dict(mode=mode, source=source)
    require(
        sum(len(f["source"]) for f in files.values()) <= 48000,
        "参照は合計48,000文字までです",
    )
    return base, tree, files


def start_task(db, a, d, linked, repo, snapshot):
    p = d["p"]
    who = d["who"]
    author(get(db, "person", who))
    base, tree, files = snapshot
    path = " / ".join(files)
    mode = next(iter(files.values()))["mode"]
    title = check(d["title"], 120)
    require(not re.search(r"[\x00-\x1f\x7f]", title), "タイトルは1行です")
    safe_content(title)
    task = check(d["request"], 4000)
    if len(files) == 1:
        context = "変更前のファイル（空なら新規）\n" + files[path]["source"]
        instructions = "変更後のファイル全文だけを一つのコードブロックに入れて回答。"
    else:
        context = "FILES JSON\n" + json.dumps(files, ensure_ascii=False)
        instructions = "変更対象ごとに先頭行が ```file:相対パス のコードブロックに全文を入れ、単独行の ``` で閉じる。変更不要なファイルは省く。指定外のファイルは変更禁止。"
    prompt = f"{title}\n対象 {path}\n{task}\n{instructions}省略禁止。外部での実行やGit操作は禁止。"
    result = action(
        db,
        a,
        dict(
            op="post",
            mode="work",
            p=p,
            c=d["c"],
            body=prompt,
            targets=[who],
            artifact=base,
        ),
    )
    job = result["jobs"][0]
    db.execute(
        "UPDATE branch SET context=?,mode='github' WHERE job=?",
        (context, job),
    )
    db.execute(
        "INSERT INTO github_work(job,p,repo,base,default_branch,path,title,tree,mode,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (job, p, linked["repo"], base, repo.default, path, title, tree, mode, now()),
    )
    return result


def prepare(db, p, item, others):
    job = get(db, "job", item["job"], p)
    require(job["state"] == "done", "完了した作業のみ送信できます", 409)
    require(
        not one(db, "SELECT 1 FROM archive WHERE root=?", job["root"]),
        "先にスレッドを復元してください",
        409,
    )
    context = one(db, "SELECT context FROM branch WHERE job=?", job["id"])["context"]
    kind, _, raw = context.partition("\n")
    blocks = re.findall(r"(?ms)^```([^\n]*)\n(.*?)^```[ \t]*$", job["result"])
    require(blocks, "コードブロックを含む完了報告が必要です")
    multi = kind == "FILES JSON"
    files = (
        json.loads(raw)
        if multi
        else {item["path"]: dict(mode=item["mode"], source=raw)}
    )
    changes = []
    diff = ""
    content = ""
    seen = set()
    for label, body in blocks:
        path = label.removeprefix("file:").strip() if multi else item["path"]
        require(
            path in files
            and path not in seen
            and body.strip()
            and (not multi or label.startswith("file:")),
            "対象外・空・重複したファイルです",
        )
        seen.add(path)
        original = files[path]["source"]
        if body == original:
            continue
        changes.append(
            dict(
                path=path,
                type="blob",
                mode=files[path]["mode"],
                content=safe_content(body),
            )
        )
        content += "--- " + path + " ---\n" + body
        diff += "".join(
            difflib.unified_diff(
                original.splitlines(True),
                body.splitlines(True),
                fromfile="a/" + path,
                tofile="b/" + path,
            )
        )
    require(changes, "変更がありません")
    require(isinstance(others, list) and len(others) <= 20, "共同作者は20人までです")
    actors = [job["who"]]
    for key in others:
        other = get(db, "job", key, p)
        require(
            other["state"] == "done" and other["root"] == job["root"],
            "同じスレッドで作業を完了した担当のみ選択できます",
        )
        if other["who"] not in actors:
            actors.append(other["who"])
    labels = [author(get(db, "person", who)) for who in actors]
    draft = dict(
        item, changes=changes, branch="slopademica/" + job["who"] + "-" + job["id"]
    )
    signature = digest(json.dumps([draft, labels], sort_keys=True))
    return (
        draft,
        labels,
        actors,
        dict(
            diff=diff,
            content=content,
            signature=signature,
            branch=draft["branch"],
            authors=labels,
        ),
    )


def register(app, store, identity, origin):
    lock = threading.Lock()
    file = store.home / "github-app.json"
    pending = {}

    @app.post("/api/github")
    def github_operation():
        d = request.json
        p = d["p"]
        op = d["op"]
        with store.open() as db:
            a = identity(db)
            require(a["owner"], "オーナー専用です", 403)
            get(db, "project", p)
            if op == "status":
                return jsonify(summary(db, p, file))
        with lock:
            local = origin or "http://" + request.host
            if op == "register":
                require(not file.exists(), "登録済みです", 409)
                config = manifest(local, d.get("org", ""))
                state = secrets.token_urlsafe(32)
                pending.clear()
                pending[state] = (now() + 3600, local)
                return jsonify(**config, state=state)
            if op == "exchange":
                expiry, site = pending.pop(d["state"], (0, None))
                require(
                    site == local and expiry > now(), "登録をやり直してください", 403
                )
                return jsonify(slug=install(file, d["code"]))
            if op == "link":
                name = check(d["repo"])
                repo = Repo(file, name)
                repo.head()
                with store.open(True) as db:
                    db.execute("DELETE FROM gitlog WHERE p=?", (p,))
                    db.execute(
                        "INSERT OR REPLACE INTO github_repo VALUES(?,?,?,?)",
                        (p, name, repo.repo_id, int(repo.private)),
                    )
                    audit(db, p, a, "github.link", name)
                return jsonify(ok=True)
            if op == "unlink":
                with store.open(True) as db:
                    db.execute("DELETE FROM gitlog WHERE p=?", (p,))
                    db.execute("DELETE FROM github_repo WHERE p=?", (p,))
                    audit(db, p, a, "github.unlink", p)
                return jsonify(ok=True)
            require(op in ("sync", "work", "preview", "publish"))
            with store.open() as db:
                linked = one(db, "SELECT * FROM github_repo WHERE p=?", p)
                require(linked, "リポジトリを設定してください")
                require(not get(db, "project", p)["paused"], "プロジェクト停止中", 409)
                if op not in ("sync", "work"):
                    item = one(
                        db, "SELECT * FROM github_work WHERE p=? AND job=?", p, d["job"]
                    )
                    require(
                        item and item["repo"] == linked["repo"],
                        "別のリポジトリです",
                        403,
                    )
                    if item["sha"]:
                        return jsonify(sha=item["sha"], pr=item["pr"])
                    draft, authors, actors, preview = prepare(
                        db, p, item, d.get("coauthors", [])
                    )
                    if op == "preview":
                        return jsonify(preview)
                    require(
                        d.get("signature") == preview["signature"],
                        "差分を確認してください",
                        409,
                    )
            repo = Repo(file, linked["repo"], op == "publish")
            require(
                repo.repo_id == linked["repo_id"]
                and int(repo.private) == linked["private"],
                "接続先の変更を確認して再接続してください",
                409,
            )
            if op == "sync":
                history = repo.call("/commits?per_page=50")
                with store.open(True) as db:
                    db.execute("DELETE FROM gitlog WHERE p=?", (p,))
                    for row in history:
                        data = row["commit"]
                        subject = (data["message"].splitlines() or [""])[0][:160]
                        stamp = int(
                            datetime.fromisoformat(
                                data["committer"]["date"]
                            ).timestamp()
                        )
                        db.execute(
                            "INSERT INTO gitlog VALUES(?,?,?,?,?)",
                            (p, linked["repo"], row["sha"], subject, stamp),
                        )
                    audit(db, p, a, "github.sync", linked["repo"])
                return jsonify(count=len(history))
            if op == "work":
                require(
                    d.get("confirm_repo") == linked["repo"], "共有先を確認してください"
                )
                snapshot = sources(d, repo)
                with store.open(True) as db:
                    return jsonify(start_task(db, a, d, linked, repo, snapshot))
            require(
                repo.default == item["default_branch"],
                "既定ブランチが変更されました",
                409,
            )
            sha, pr = repo.push(draft, authors[0], authors[1:])
            with store.open(True) as db:
                db.execute(
                    "UPDATE github_work SET sha=?,pr=?,authors=? WHERE job=?",
                    (sha, pr, json.dumps(actors), item["job"]),
                )
                audit(db, p, a, "github.publish", sha)
            return jsonify(sha=sha, pr=pr)
