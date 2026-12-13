"""One owner-scoped development order. Never give the model workspace state or credentials."""

import json, subprocess, shutil, sys, sysconfig, tempfile, tarfile, io, re
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from .db import one, require, check, Problem, now
from .github import Repo, validate_file, safe_content


def specification(db, p, d):
    link = one(db, "SELECT * FROM github_repo WHERE p=?", p)
    require(link and link["repo"] == d["repo"], "GitHub接続先を確認してください")
    paths = d["paths"]
    require(
        isinstance(paths, list)
        and 1 <= len(paths) <= 12
        and len(set(paths)) == len(paths)
    )
    for path in paths:
        validate_file(path)
        require(
            path.endswith(
                (".py", ".js", ".css", ".html", ".md", ".ts", ".tsx", ".jsx", ".json")
            ),
            "対応外のファイルです",
        )
    return dict(link=link, paths=paths, task=safe_content(check(d["task"], 3000)))


def checkout(repo, base, root):
    with httpx.Client(timeout=35, trust_env=False) as client:
        response = client.get(
            "https://api.github.com" + repo.base + "/tarball/" + base,
            headers={"Authorization": "Bearer " + repo.token},
        )
        url = response.headers.get("location", "")
        require(
            urlsplit(url).hostname == "codeload.github.com"
            and urlsplit(url).scheme == "https",
            "ソースを取得できません",
        )
        data = io.BytesIO()
        with client.stream("GET", url) as stream:
            stream.raise_for_status()
            for block in stream.iter_bytes():
                require(
                    data.tell() + len(block) <= 40_000_000, "アーカイブが大きすぎます"
                )
                data.write(block)
    data.seek(0)
    remaining = 100_000_000
    with tarfile.open(fileobj=data, mode="r:gz") as tar:
        for i, f in enumerate(tar):
            require(i < 15000 and f.size <= remaining, "展開上限です")
            remaining -= f.size
            if f.isdir():
                continue
            parts = f.name.split("/")[1:]
            require(
                f.isreg()
                and parts
                and not any(x in ("", ".", "..", ".git") or "\\" in x for x in parts),
                "通常ファイルだけ使用できます",
            )
            path = root.joinpath(*parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(tar.extractfile(f).read())
            if f.mode & 0o111:
                path.chmod(0o755)


def test_tree(root):
    require(
        sys.platform.startswith("linux")
        and shutil.which("bwrap")
        and shutil.which("prlimit"),
        "隔離テストにはLinuxとbubblewrapが必要です",
    )
    require((root / "tests").is_dir(), "tests ディレクトリが必要です")
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    args = [
        "prlimit",
        "--cpu=100",
        "--as=2147483648",
        "--fsize=8388608",
        "--",
        "bwrap",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--ro-bind",
        sys.base_prefix,
        "/runtime",
        "--ro-bind",
        sysconfig.get_paths()["purelib"],
        "/packages",
        "--ro-bind",
        str(root),
        "/work",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--size",
        "268435456",
        "--tmpfs",
        "/tmp",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "PATH",
        "/runtime/bin:/usr/bin",
        "--setenv",
        "PYTHONPATH",
        "/packages",
        "--setenv",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD",
        "1",
        "--chdir",
        "/work",
        "/usr/bin/prlimit",
        "--nproc=256",
        "--",
        "/runtime/bin/" + version,
        "-B",
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        "-q",
        "tests",
    ]
    with tempfile.TemporaryFile() as out:
        proc = subprocess.run(
            args,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            timeout=150,
            env={"PATH": "/usr/bin:/bin"},
        )
        out.seek(max(0, out.tell() - 1200))
        tail = out.read().decode("utf8", "replace")
        counts = re.findall(r"([0-9]+) passed", tail)
        require(proc.returncode == 0 and counts, "隔離テスト失敗。公開は行いません")
        return int(counts[-1])


def develop(store, r, ask, guard):
    spec = json.loads(r["dev"])
    link = spec["link"]
    file = store.home / "github-app.json"

    def verify():
        guard()
        with store.open() as db:
            require(
                one(db, "SELECT * FROM github_repo WHERE p=?", r["p"]) == link,
                "連携先が変更されました",
            )

    verify()
    repo = Repo(file, link["repo"])
    require(
        repo.repo_id == link["repo_id"] and repo.private == bool(link["private"]),
        "リポジトリ変更",
    )
    base = repo.head()
    tree = repo.call("/git/commits/" + base)["tree"]["sha"]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        checkout(repo, base, root)
        sources = {}
        for path in spec["paths"]:
            f = root / path
            sources[path] = (
                safe_content(f.read_text(encoding="utf8")) if f.exists() else ""
            )
        require(sum(map(len, sources.values())) <= 60000, "変更対象が大きすぎます")
        raw = ask(
            "135himikoとして次の変更を実装する。外部操作禁止。変更ファイルのみJSONオブジェクトで返す。キーは指定されたパス、値は変更後の全文。省略なし。説明やコードフェンスは不要。\n"
            + spec["task"],
            json.dumps(sources, ensure_ascii=False),
        )
        changes = json.loads(raw.removeprefix("```json").removesuffix("```").strip())
        require(
            isinstance(changes, dict) and changes and changes.keys() <= sources.keys(),
            "指定外の変更",
        )
        files = []
        for path, value in changes.items():
            if value == sources[path]:
                continue
            safe_content(value)
            require(value.strip(), "空ファイルは対象外")
            f = root / path
            f.parent.mkdir(exist_ok=True, parents=True)
            mode = "100755" if f.exists() and f.stat().st_mode & 0o111 else "100644"
            f.write_bytes(value.encode())
            files.append(dict(path=path, content=value, mode=mode, type="blob"))
        require(files, "変更なし")
        verify()
        passed = test_tree(root)
    verify()
    writer = Repo(file, link["repo"], True)
    require(
        writer.repo_id == repo.repo_id
        and writer.private == repo.private
        and writer.default == repo.default,
        "連携先の変更",
    )
    draft = dict(
        repo=link["repo"],
        tree=tree,
        base=base,
        default_branch=repo.default,
        changes=files,
        branch="slopademica/135himiko-" + r["ticket"],
        title="135himiko · Update " + files[0]["path"][:76],
        created=now(),
    )
    sha, pr = writer.push(draft, None, [], guard=verify)
    return dict(
        sha=sha,
        pr=pr,
        summary=f"隔離テスト {passed} 件合格。変更 {len(files)} ファイル。\n\n[Draft PR #{pr}](https://github.com/{link['repo']}/pull/{pr}) · {sha}",
    )
