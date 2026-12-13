import hashlib
from http.cookies import SimpleCookie

import pytest

from city import web
from city.db import digest, Problem
from tests.test_city import Workspace, OWNER


BASE_URL = "http://localhost:7310"
COOKIE_NAME = "slop_7310"
LIFETIME = 12 * 60 * 60


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    for name in ("SLOP_CF_TEAM", "SLOP_CF_AUD", "SLOP_ORIGIN"):
        monkeypatch.delenv(name, raising=False)
    return Workspace(tmp_path)


def restart(workspace, owner=None):
    return web.create(
        workspace.store,
        OWNER if owner is None else owner,
        port=7310,
    )


def request_api(
    app,
    path,
    *,
    method="GET",
    sid=None,
    token=None,
    body=None,
    headers=None,
    base_url=BASE_URL,
):
    request_headers = {}
    if method == "POST":
        request_headers["X-City"] = "1"
    if sid is not None:
        request_headers["Cookie"] = f"{COOKIE_NAME}={sid}"
    if token is not None:
        request_headers["Authorization"] = "Bearer " + token
    if headers:
        request_headers.update(headers)
    client = app.test_client(use_cookies=False)
    return client.open(
        path,
        method=method,
        base_url=base_url,
        headers=request_headers,
        json=body,
    )


def login_response(app, token, **kwargs):
    return request_api(
        app,
        "/api/login",
        method="POST",
        body={"token": token},
        **kwargs,
    )


def login_cookie(app, token, **kwargs):
    response = login_response(app, token, **kwargs)
    assert response.status_code == 200, response.get_data(as_text=True)
    cookies = SimpleCookie()
    cookies.load(response.headers["Set-Cookie"])
    cookie = cookies[COOKIE_NAME]
    assert cookie["max-age"] == str(LIFETIME)
    assert cookie["httponly"]
    assert cookie["samesite"].lower() == "strict"
    assert cookie["path"] == "/"
    return cookie.value


def get_view(app, sid=None, **kwargs):
    return request_api(app, "/api/view", sid=sid, **kwargs)


def logout(app, sid):
    return request_api(
        app,
        "/api/logout",
        method="POST",
        sid=sid,
        body={},
    )


def sid_hash(sid):
    return hashlib.sha256(sid.encode("ascii")).hexdigest()


def session_row(workspace, sid):
    with workspace.store.open() as db:
        row = db.execute(
            "SELECT * FROM browser_session WHERE sid_hash=?",
            (sid_hash(sid),),
        ).fetchone()
        return dict(row) if row is not None else None


def passport_token(workspace):
    workspace.login(OWNER)
    people = workspace.view()["person"]
    persona = next(person["id"] for person in people if person["id"] != "owner")
    return workspace.token(persona)


def test_owner_survives_restart_with_original_expiry(workspace, monkeypatch):
    clock = [web.now()]
    monkeypatch.setattr(web, "now", lambda: clock[0])
    issued = clock[0]
    app = restart(workspace)
    sid = login_cookie(app, OWNER)

    first = session_row(workspace, sid)
    assert first["expires"] == issued + LIFETIME
    assert first["sid_hash"] == sid_hash(sid)
    assert first["owner_proof"]
    assert first["passport_digest"] is None

    clock[0] = issued + 6 * 60 * 60
    app = restart(workspace)
    response = get_view(app, sid)
    assert response.status_code == 200
    assert "system" in response.get_json()
    assert "Set-Cookie" not in response.headers
    assert session_row(workspace, sid) == first

    clock[0] = issued + LIFETIME - 1
    app = restart(workspace)
    assert get_view(app, sid).status_code == 200
    assert session_row(workspace, sid) == first

    clock[0] = issued + LIFETIME
    assert get_view(app, sid).status_code == 401

    app = restart(workspace)
    assert get_view(app, sid).status_code == 401
    assert session_row(workspace, sid) is None


def test_login_cleans_expired_sessions_only(workspace, monkeypatch):
    clock = [web.now()]
    monkeypatch.setattr(web, "now", lambda: clock[0])
    app = restart(workspace)
    old = login_cookie(app, OWNER)

    clock[0] += 60
    active = login_cookie(app, OWNER)
    clock[0] += LIFETIME - 60
    fresh = login_cookie(app, OWNER)

    assert session_row(workspace, old) is None
    assert session_row(workspace, active) is not None
    assert session_row(workspace, fresh) is not None
    assert get_view(app, old).status_code == 401
    assert get_view(app, active).status_code == 200
    assert get_view(app, fresh).status_code == 200


def test_owner_key_rotation_rejects_existing_cookie(workspace):
    app = restart(workspace)
    sid = login_cookie(app, OWNER)
    rotated_owner = "synthetic-rotated-owner-key-2026"
    assert rotated_owner != OWNER

    rotated = restart(workspace, owner=rotated_owner)
    assert get_view(rotated, sid).status_code == 401
    assert get_view(rotated, token=OWNER).status_code == 401
    assert get_view(rotated, token=rotated_owner).status_code == 200

    new_sid = login_cookie(rotated, rotated_owner)
    assert get_view(rotated, new_sid).status_code == 200
    assert get_view(rotated, sid).status_code == 401


def test_logout_revokes_copied_cookie_across_instances(workspace):
    first = restart(workspace)
    sid = login_cookie(first, OWNER)
    other_sid = login_cookie(first, OWNER)
    assert sid != other_sid
    second = restart(workspace)

    assert get_view(second, sid).status_code == 200
    response = logout(second, sid)
    assert response.status_code == 200
    assert "Max-Age=0" in response.headers["Set-Cookie"]
    assert session_row(workspace, sid) is None

    assert get_view(first, sid).status_code == 401
    assert get_view(second, sid).status_code == 401
    assert get_view(restart(workspace), sid).status_code == 401
    assert get_view(first, other_sid).status_code == 200
    assert logout(second, sid).status_code == 200


def test_session_rows_do_not_store_raw_credentials(workspace):
    token = passport_token(workspace)
    app = restart(workspace)
    owner_sid = login_cookie(app, OWNER)
    second_owner_sid = login_cookie(app, OWNER)
    passport_sid = login_cookie(app, token)

    owner_row = session_row(workspace, owner_sid)
    second_owner_row = session_row(workspace, second_owner_sid)
    passport_row = session_row(workspace, passport_sid)

    assert owner_row["owner_proof"] != second_owner_row["owner_proof"]
    assert passport_row["owner_proof"] is None
    assert passport_row["passport_digest"] == digest(token)

    with workspace.store.open() as db:
        rows = db.execute("SELECT * FROM browser_session").fetchall()
        values = [value for row in rows for value in tuple(row)]

    for secret in (
        OWNER,
        token,
        owner_sid,
        second_owner_sid,
        passport_sid,
    ):
        assert secret not in values

    assert get_view(app, owner_row["sid_hash"]).status_code == 401
    assert get_view(app, passport_row["sid_hash"]).status_code == 401


def test_passport_survives_restart_and_honors_revocation(workspace):
    token = passport_token(workspace)
    app = restart(workspace)
    sid = login_cookie(app, token)
    first = get_view(app, sid)
    assert first.status_code == 200
    assert "system" not in first.get_json()

    app = restart(workspace)
    restored = get_view(app, sid)
    assert restored.status_code == 200
    assert restored.get_json()["p"] == first.get_json()["p"]
    assert "system" not in restored.get_json()

    with workspace.store.open(True) as db:
        changed = db.execute(
            "UPDATE passport SET revoked=1 WHERE digest=?",
            (digest(token),),
        )
        assert changed.rowcount == 1

    assert get_view(app, sid).status_code == 401
    assert get_view(app, token=token).status_code == 401
    assert get_view(restart(workspace), sid).status_code == 401


def test_passport_expiry_precedes_browser_expiry(workspace, monkeypatch):
    token = passport_token(workspace)
    clock = [web.now()]
    monkeypatch.setattr(web, "now", lambda: clock[0])
    passport_expiry = clock[0] + 60

    with workspace.store.open(True) as db:
        changed = db.execute(
            "UPDATE passport SET expires=? WHERE digest=?",
            (passport_expiry, digest(token)),
        )
        assert changed.rowcount == 1

    app = restart(workspace)
    sid = login_cookie(app, token)
    assert session_row(workspace, sid)["expires"] > passport_expiry

    clock[0] = passport_expiry - 1
    assert get_view(restart(workspace), sid).status_code == 200

    clock[0] = passport_expiry
    assert get_view(app, sid).status_code == 401
    assert get_view(restart(workspace), sid).status_code == 401
    assert login_response(app, token).status_code == 401


def test_passport_digest_change_invalidates_existing_cookie(workspace):
    token = passport_token(workspace)
    app = restart(workspace)
    sid = login_cookie(app, token)
    replacement = "synthetic-replacement-passport-key-2026"

    with workspace.store.open(True) as db:
        changed = db.execute(
            "UPDATE passport SET digest=? WHERE digest=?",
            (digest(replacement), digest(token)),
        )
        assert changed.rowcount == 1

    assert get_view(app, sid).status_code == 401
    assert get_view(restart(workspace), sid).status_code == 401
    assert get_view(app, token=token).status_code == 401
    new_sid = login_cookie(app, replacement)
    assert get_view(app, new_sid).status_code == 200


def test_passport_membership_rechecked_after_restart(workspace, monkeypatch):
    token = passport_token(workspace)
    app = restart(workspace)
    sid = login_cookie(app, token)
    assert get_view(app, sid).status_code == 200

    with workspace.store.open() as db:
        passport = db.execute(
            "SELECT p, who FROM passport WHERE digest=?",
            (digest(token),),
        ).fetchone()
        target = (passport["p"], passport["who"])

    original_member = web.member
    checks = []

    def removed_member(db, p, who):
        checks.append((p, who))
        if (p, who) == target:
            raise Problem("所属が解除されています", 403)
        return original_member(db, p, who)

    monkeypatch.setattr(web, "member", removed_member)
    app = restart(workspace)
    assert get_view(app, sid).status_code == 403
    assert target in checks
    assert get_view(app, token=token).status_code == 403
    assert login_response(app, token).status_code == 403


def test_boot_is_single_use_and_browser_session_persists(workspace):
    app = restart(workspace)
    response = request_api(
        app,
        "/api/boot",
        method="POST",
        token=OWNER,
        body={},
    )
    assert response.status_code == 200
    boot = response.get_json()["boot"]
    sid = login_cookie(app, boot)

    assert login_response(app, boot).status_code == 401
    assert get_view(app, sid).status_code == 200
    assert boot not in session_row(workspace, sid).values()

    app = restart(workspace)
    assert get_view(app, sid).status_code == 200
    assert login_response(app, boot).status_code == 401


def test_unused_boot_is_not_persisted(workspace):
    app = restart(workspace)
    response = request_api(
        app,
        "/api/boot",
        method="POST",
        token=OWNER,
        body={},
    )
    assert response.status_code == 200
    boot = response.get_json()["boot"]
    assert login_response(restart(workspace), boot).status_code == 401


def test_boot_expires_after_sixty_seconds(workspace, monkeypatch):
    clock = [web.now()]
    monkeypatch.setattr(web, "now", lambda: clock[0])
    app = restart(workspace)
    response = request_api(
        app,
        "/api/boot",
        method="POST",
        token=OWNER,
        body={},
    )
    assert response.status_code == 200
    boot = response.get_json()["boot"]
    clock[0] += 60
    assert login_response(app, boot).status_code == 401


def test_bearer_precedence_and_invalid_login(workspace):
    app = restart(workspace)
    sid = login_cookie(app, OWNER)
    invalid = "synthetic-invalid-token"

    assert get_view(app, token=OWNER).status_code == 200
    assert get_view(app, sid, token=invalid).status_code == 401
    assert get_view(app, "invalid-cookie", token=OWNER).status_code == 200
    assert get_view(app, "invalid-cookie").status_code == 401
    assert get_view(app).status_code == 401

    for value in (None, "", False, 123, [], {}):
        assert login_response(app, value, sid=sid).status_code == 401

    assert get_view(app, sid).status_code == 200


def test_csrf_and_origin_checks_protect_persisted_sessions(workspace):
    app = restart(workspace)
    sid = login_cookie(app, OWNER)
    app = restart(workspace)

    for headers in (
        {"X-City": ""},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
        {"Origin": "https://invalid.example"},
    ):
        response = request_api(
            app,
            "/api/logout",
            method="POST",
            sid=sid,
            body={},
            headers=headers,
        )
        assert response.status_code == 403
        assert get_view(app, sid).status_code == 200

    assert get_view(
        app,
        sid,
        base_url="http://invalid.example:7310",
    ).status_code == 403
    assert login_response(
        app,
        OWNER,
        headers={"X-City": ""},
    ).status_code == 403
    assert logout(app, sid).status_code == 200


def test_cloudflare_access_still_required_after_restart(workspace, monkeypatch):
    origin = "https://research.example"
    monkeypatch.setenv("SLOP_CF_TEAM", "synthetic-team")
    monkeypatch.setenv("SLOP_CF_AUD", "synthetic-audience")
    monkeypatch.setenv("SLOP_ORIGIN", origin)
    checks = []

    def fake_access_check(team, aud):
        checks.append((team, aud))
        if web.request.headers.get("Cf-Access-Jwt-Assertion") != "synthetic-assertion":
            raise Problem("Cloudflare Access の認証が必要です", 401)

    monkeypatch.setattr(web, "access_check", fake_access_check)
    headers = {"Cf-Access-Jwt-Assertion": "synthetic-assertion"}
    app = restart(workspace)

    assert login_response(
        app,
        OWNER,
        base_url=origin,
    ).status_code == 401

    response = login_response(
        app,
        OWNER,
        base_url=origin,
        headers=headers,
    )
    assert response.status_code == 200
    cookies = SimpleCookie()
    cookies.load(response.headers["Set-Cookie"])
    assert cookies[COOKIE_NAME]["secure"]
    sid = cookies[COOKIE_NAME].value

    app = restart(workspace)
    assert get_view(app, sid, base_url=origin).status_code == 401
    assert get_view(
        app,
        sid,
        base_url=origin,
        headers=headers,
    ).status_code == 200
    assert get_view(
        app,
        token=OWNER,
        base_url=origin,
    ).status_code == 401

    response = request_api(
        app,
        "/api/boot",
        method="POST",
        token=OWNER,
        body={},
        headers=headers,
        base_url=origin,
    )
    assert response.status_code == 403
    assert checks
    assert all(
        pair == ("synthetic-team", "synthetic-audience")
        for pair in checks
    )
