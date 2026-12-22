"""Health, degraded mode and the demo gate. None of these need real data."""

import pytest

from backend import auth, spa
from backend.db import connect
from tests.conftest import DB

SECRET = "test-only-value"
DATA_PATHS = ["/api/meta", "/api/macro/summary?team_id=47351&era=2026", "/api/macro/takes?team_id=47351&era=2026", "/api/macro/takes/1",
              "/api/series/matrix?team_id=47351", "/api/series/watchlist?team_id=47351&era=2026"]


@pytest.fixture
def gated(monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", SECRET)


def test_missing_database_is_degraded_not_fatal(client, monkeypatch, tmp_path):
    missing = tmp_path / "missing.db"
    monkeypatch.setenv("DB_PATH", str(missing))
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "degraded", "db_ready": False, "auth_required": False, "reason": "database file not found"}
    for path in DATA_PATHS:
        assert client.get(path).status_code == 503, path
    assert not missing.exists()


def test_startup_survives_a_missing_database(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from backend.main import app

    monkeypatch.setenv("DB_PATH", str(tmp_path / "missing.db"))
    with TestClient(app) as c:
        assert c.get("/api/health").json()["status"] == "degraded"


@pytest.mark.parametrize("content", [b"", b"not a database" * 500])
def test_broken_database_is_degraded(client, monkeypatch, tmp_path, content):
    path = tmp_path / "broken.db"
    path.write_bytes(content)
    monkeypatch.setenv("DB_PATH", str(path))
    assert client.get("/api/health").json()["status"] == "degraded"
    assert client.get("/api/meta").status_code == 503


@pytest.mark.skipif(not DB.exists(), reason="build macrodelta.db first")
def test_half_uploaded_database_recovers_without_a_restart(client, monkeypatch, tmp_path):
    path, whole = tmp_path / "upload.db", DB.read_bytes()
    monkeypatch.setenv("DB_PATH", str(path))
    path.write_bytes(whole[: len(whole) // 2])
    assert client.get("/api/health").json()["status"] == "degraded"
    path.write_bytes(whole)
    health = client.get("/api/health").json()
    assert (health["status"], health["db_ready"], health["row_counts"]["games"]) == ("ok", True, 1697)


@pytest.mark.skipif(not DB.exists(), reason="build macrodelta.db first")
def test_connection_is_read_only():
    import sqlite3

    db = connect()
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        db.execute("DELETE FROM games")
    db.close()


@pytest.mark.skipif(not DB.exists(), reason="build macrodelta.db first")
def test_gate_off_serves_data(client):
    assert client.get("/api/auth/status").json() == {"authenticated": True, "auth_required": False}
    for path in DATA_PATHS:
        assert client.get(path).status_code == 200, path


def test_gate_on_blocks_everything_but_health_and_auth(client, gated):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/auth/status").json() == {"authenticated": False, "auth_required": True}
    for path in [*DATA_PATHS, "/api/docs", "/api/openapi.json", "/api/healthz", "/api/anything-new"]:
        assert client.get(path).status_code == 401, path


def test_login_sets_a_signed_http_only_cookie(client, gated):
    assert client.post("/api/auth/login", json={"password": "wrong"}).status_code == 401
    response = client.post("/api/auth/login", json={"password": SECRET})
    header = response.headers["set-cookie"]
    assert response.status_code == 200 and "HttpOnly" in header and "SameSite=lax" in header
    assert SECRET not in header and SECRET not in response.text
    assert client.get("/api/auth/status").json()["authenticated"] is True
    assert client.get("/api/openapi.json").status_code == 200
    client.post("/api/auth/logout")
    assert client.get("/api/openapi.json").status_code == 401


def test_cookie_is_secure_behind_https(client, gated):
    response = client.post("/api/auth/login", json={"password": SECRET}, headers={"X-Forwarded-Proto": "https"})
    assert "Secure" in response.headers["set-cookie"]


def test_forged_expired_and_stale_cookies_fail(client, gated, monkeypatch):
    good = lambda expires: f"{expires}.{auth.sign(SECRET, expires)}"
    far = 99999999999
    for cookie, want in ((good(far), 200), (good(1), 401), (f"{far + 1}.{auth.sign(SECRET, far)}", 401), ("junk", 401), (f"{far}.", 401), ("²." + "0" * 64, 401)):
        response = client.get("/api/openapi.json", headers={"Cookie": f"{auth.COOKIE}={cookie}".encode("utf-8")})
        assert response.status_code == want, cookie
    monkeypatch.setenv("DEMO_PASSWORD", "rotated")
    assert client.get("/api/openapi.json", headers={"Cookie": f"{auth.COOKIE}={good(far)}"}).status_code == 401


def test_bearer_token(client, gated):
    get = lambda token: client.get("/api/openapi.json", headers={"Authorization": f"Bearer {token}"}).status_code
    assert (get(SECRET), get("wrong"), get("")) == (200, 401, 401)


def test_repeated_failures_are_throttled(client, gated):
    codes = [client.post("/api/auth/login", json={"password": "wrong"}).status_code for _ in range(auth.MAX_FAILURES + 1)]
    assert codes == [401] * auth.MAX_FAILURES + [429]


def test_throttling_is_per_visitor_behind_fly_proxy(client, gated):
    attempt = lambda ip, password="wrong": client.post("/api/auth/login", json={"password": password}, headers={"Fly-Client-IP": ip}).status_code
    assert [attempt("203.0.113.7") for _ in range(auth.MAX_FAILURES + 1)] == [401] * auth.MAX_FAILURES + [429]
    assert attempt("203.0.113.7", SECRET) == 429
    assert attempt("198.51.100.9", SECRET) == 200
    # Without the header the connection's own address counts, and it has no failures yet.
    assert client.post("/api/auth/login", json={"password": SECRET}).status_code == 200


@pytest.mark.parametrize("proto, secure", [(None, False), ("http", False), ("https", True), ("HTTPS, http", True)])
def test_secure_flag_follows_the_visitors_protocol(client, gated, proto, secure):
    response = client.post("/api/auth/login", json={"password": SECRET}, headers={"X-Forwarded-Proto": proto} if proto else {})
    assert ("Secure" in response.headers["set-cookie"]) is secure


def test_session_secret_keeps_sessions_across_restarts(client, gated, monkeypatch):
    opens = lambda cookie: client.get("/api/openapi.json", headers={"Cookie": f"{auth.COOKIE}={cookie}"}).status_code
    restart = lambda: monkeypatch.setattr(auth, "EPHEMERAL_SECRET", auth.secrets.token_hex(32))
    cookie = lambda: f"99999999999.{auth.sign(SECRET, 99999999999)}"

    unset = cookie()
    assert opens(unset) == 200
    restart()
    assert opens(unset) == 401

    monkeypatch.setenv("SESSION_SECRET", "test-only-signing-value")
    stable = cookie()
    restart()
    assert opens(stable) == 200
    monkeypatch.setenv("SESSION_SECRET", "another-value")
    assert opens(stable) == 401


@pytest.fixture
def dist(monkeypatch, tmp_path):
    folder = tmp_path / "dist"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text("<title>MacroDelta</title>")
    (folder / "assets" / "index-abc.js").write_text("export {}")
    (tmp_path / "outside.txt").write_text("private")
    monkeypatch.setattr(spa, "DIST", folder)
    return folder


def test_frontend_is_served_without_shadowing_the_api(client, dist):
    for path in ("/", "/index.html", "/prep", "/some/deep/link?team=54198"):
        response = client.get(path)
        assert (response.status_code, response.text, response.headers["cache-control"]) == (200, "<title>MacroDelta</title>", "no-cache"), path
    asset = client.get("/assets/index-abc.js")
    assert asset.text == "export {}" and "javascript" in asset.headers["content-type"] and "immutable" in asset.headers["cache-control"]
    assert client.head("/").status_code == 200
    assert client.get("/assets/index-old.js").status_code == 404
    for path in ("/api", "/api/", "/api/unknown", "/api/macro/unknown"):
        response = client.get(path)
        assert (response.status_code, response.json()) == (404, {"detail": "Not found."}), path
    assert client.get("/api/health").json()["status"] in ("ok", "degraded")
    assert client.post("/prep").status_code == 405


def test_frontend_never_serves_files_outside_dist(client, dist):
    for path in ("/../outside.txt", "/%2e%2e/outside.txt", "/..%2foutside.txt", "/..%5coutside.txt", "/assets/..%2f..%2foutside.txt", "/%00", "/C:%5cWindows%5cwin.ini"):
        response = client.get(path)
        assert "private" not in response.text and response.status_code in (200, 404), path


def test_login_page_loads_while_the_api_is_gated(client, gated, dist):
    assert client.get("/").status_code == client.get("/assets/index-abc.js").status_code == client.get("/api/health").status_code == 200
    assert client.get("/api/unknown").status_code == client.get("/api").status_code == 401


def test_without_a_build_the_api_still_works(client, monkeypatch, tmp_path):
    monkeypatch.setattr(spa, "DIST", tmp_path / "missing")
    assert client.get("/").status_code == 404
    assert client.get("/api/health").status_code == 200
