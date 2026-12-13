import socket
from types import SimpleNamespace

import pytest

from city import public_reader, runner
from tests.test_city import Workspace


def test_access_is_owner_only_and_project_scoped(tmp_path):
    w = Workspace(tmp_path)
    assert w.view()["research_access"] == dict(web=0, workspace=0, public_repo="")
    guest = w.login(w.token("guest"))
    w.do("research_access", guest, web=True, workspace=True, status=403)
    w.do("research_access", public_repo="example/../../hidden", status=400)
    w.do("research_access", web=True, workspace=True, public_repo="example/demo")
    assert w.view()["research_access"] == dict(
        web=1, workspace=1, public_repo="example/demo"
    )
    w.do("research_access", web="true")
    assert not w.view()["research_access"]["web"]


def test_reader_limits_destinations(monkeypatch):
    def resolve(host, *args):
        return [(None, None, None, None, (host, 443))]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    for url in (
        "https://127.0.0.1",
        "https://100.64.0.2",
        "http://example.org",
        "https://user@example.org",
        "https://169.254.169.254",
        "https://10.0.0.1",
        "https://[::1]",
    ):
        with pytest.raises(ValueError):
            public_reader.target(url)
    assert public_reader.target("https://1.1.1.1/example")[2] == "/example"
    assert (
        public_reader.render(
            "text/html",
            b'<article id="p12"><script>hidden</script><p>sample</p></article>',
            1,
        )
        == "#p12\nsample"
    )


@pytest.mark.parametrize(
    "web,workspace,coordinator",
    [
        (False, False, False),
        (True, True, False),
        (True, True, True),
        (True, False, False),
        (False, True, False),
    ],
)
def test_codex_permissions(monkeypatch, web, workspace, coordinator):
    def fake(args, **kw):
        assert args[args.index("--sandbox") + 1] == (
            "workspace-write" if workspace and not coordinator else "read-only"
        )
        assert any("public_reader.py" in x for x in args) == web
        assert ("features.shell_tool=false" in args) == coordinator
        runner.Path(args[args.index("-o") + 1]).write_text("ok")
        return SimpleNamespace(stdout="ok")

    monkeypatch.setattr(runner, "binary", lambda _: ["codex"])
    monkeypatch.setattr(runner.subprocess, "run", fake)
    assert (
        runner.run_model(
            dict(driver="codex", model="", effort=""),
            {},
            "",
            "test",
            dict(
                hints=0,
                coordinator=coordinator,
                access=dict(web=web, workspace=workspace),
            ),
        )
        == "ok"
    )
