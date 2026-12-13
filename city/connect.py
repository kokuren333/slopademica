"""Open a forwarded workspace without showing a long-lived key in a terminal."""

import re, subprocess, webbrowser, socket, time


def connect(host, port):
    if (
        not host
        or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]*", host)
        or not 1024 <= port <= 65535
    ):
        raise SystemExit("connect --ssh user@host --port 7311")
    addr = ("127.0.0.1", port)
    with socket.socket() as probe:
        probe.bind(addr)
    ssh = [
        "ssh",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "BatchMode=yes",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=30",
    ]
    remote = """python3 - <<'PY'
from pathlib import Path
from urllib.request import Request,urlopen,build_opener,ProxyHandler
import json,os
key=(Path(os.getenv('SLOP_HOME',Path.home()/'.slopademica'))/'owner.key').read_text().strip()
req=Request('http://127.0.0.1:PORT/api/boot',data=b'',headers={'Authorization':'Bearer '+key,'X-City':'1'})
print(json.load(build_opener(ProxyHandler({})).open(req,timeout=8))['boot'])
PY""".replace(":PORT/", ":" + str(port) + "/")
    process = subprocess.Popen(
        ssh + ["-N", "-L", f"127.0.0.1:{port}:127.0.0.1:{port}", host]
    )
    try:
        for _ in range(80):
            if process.poll() is not None:
                raise SystemExit("SSH forwarding failed")
            try:
                with socket.create_connection(addr, timeout=0.2):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise SystemExit("SSH timed out")
        boot = subprocess.check_output(
            ssh + [host, remote], text=True, timeout=20
        ).strip()
        if process.poll() is not None or not re.fullmatch("[a-zA-Z0-9_-]{43}", boot):
            raise SystemExit("Login link unavailable")
        webbrowser.open(f"http://127.0.0.1:{port}/#boot=" + boot)
        print("Connected. Ctrl+C to disconnect.", flush=True)
        process.wait()
    except KeyboardInterrupt:
        pass
    finally:
        process.terminate()
        process.wait()
