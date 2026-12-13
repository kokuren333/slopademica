import os, sys, json, argparse, secrets, webbrowser, threading
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(prog="python -m city")
    parser.add_argument(
        "command",
        choices=[
            "serve",
            "connect",
            "key",
            "view",
            "do",
            "mcp",
            "github",
            "search",
            "backup",
            "archive",
            "sync-r2",
            "sync-local",
            "backup-r2",
            "restore-r2",
        ],
        nargs="?",
        default="serve",
    )
    parser.add_argument("--port", type=int, default=7310)
    parser.add_argument("--ssh", help="SSH destination for connect")
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--project", default="")
    parser.add_argument("--output")
    parser.add_argument("--snapshot", default="")
    parser.add_argument(
        "--yolo",
        action="store_true",
        help="Auto-approve new Slopademica decisions for this run",
    )
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.command == "connect":
        from .connect import connect

        return connect(args.ssh, args.port)
    if args.yolo and args.command != "serve":
        parser.error("--yolo requires serve")
    if args.command in ["mcp", "view", "do", "github", "search"]:
        from .bridge import call, launch

        if args.command == "mcp":
            return launch()
        data = (
            json.load(sys.stdin) if args.command in ("do", "github", "search") else None
        )
        print(
            json.dumps(
                call(args.project, data, args.command if data is not None else "do"),
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    if args.command not in ("key", "backup"):
        from .credentials import load

        load()
    from .db import DB

    if args.command in ("sync-r2", "sync-local", "backup-r2", "restore-r2"):
        from .storage import command

        return command(args, os.getenv("SLOP_HOME", Path.home() / ".slopademica"))
    store = DB(os.getenv("SLOP_HOME", Path.home() / ".slopademica"))
    if args.command == "archive":
        from .archive import archive
        from .web import remote_store

        print(
            archive(
                store,
                None if args.dry_run else remote_store(),
                os.getenv("SLOP_R2_BUCKET"),
                args.days,
                args.limit,
                args.dry_run,
            )
        )
        return
    if args.command == "backup":
        import tempfile, sqlite3, zipfile

        if not args.output:
            parser.error("--output backup.zip")
        with (
            tempfile.TemporaryDirectory() as tmp,
            store.open() as db,
            zipfile.ZipFile(args.output, "x", zipfile.ZIP_DEFLATED) as z,
        ):
            target = Path(tmp) / "city.db"
            dst = sqlite3.connect(target)
            db.backup(dst)
            dst.close()
            z.write(target, "city.db")
            for f in (store.home / "assets").iterdir():
                if f.is_file() and len(f.name) == 64:
                    z.write(f, "assets/" + f.name)
        return
    key = store.home / "owner.key"
    if not key.exists():
        with key.open("x", encoding="ascii") as f:
            f.write(secrets.token_urlsafe(36))
        key.chmod(0o600)
    token = key.read_text(encoding="ascii").strip()
    if not token:
        raise RuntimeError("owner.key empty")
    if args.command == "key":
        print(token)
        return
    from .web import create
    from .runner import start
    from waitress import create_server

    url = os.getenv("SLOP_ORIGIN") or "http://127.0.0.1:" + str(args.port)
    app = create(store, token, args.port)
    server = create_server(
        app, host="127.0.0.1", port=args.port, threads=8, max_request_body_size=1024**3
    )
    with store.open(True) as db:
        db.execute(
            "UPDATE startup SET current_mode=CASE WHEN ? THEN 1 ELSE default_mode END",
            (int(args.yolo),),
        )
        if db.execute("SELECT current_mode FROM startup").fetchone()["current_mode"]:
            print("YOLO: new workspace decisions will be auto-approved", flush=True)
    from .archive import daemon

    daemon(store)
    start(store)
    print("Slopademica", url, "| owner login: uv run python -m city key", flush=True)
    if args.open and not os.getenv("SLOP_ORIGIN"):
        import time

        app.config["BOOT"] = (secrets.token_urlsafe(32), time.time() + 60)
        threading.Timer(
            0.7, lambda: webbrowser.open(url + "/#boot=" + app.config["BOOT"][0])
        ).start()
    server.run()


if __name__ == "__main__":
    main()
