from __future__ import annotations

from tests.integration.conftest import PASSWORD, bearer, signup


def test_signup_creates_account_and_owner(accounts):
    tokens = signup(accounts, "Owner@Example.com", org="Acme Traders")
    assert tokens["token_type"] == "bearer"

    me = accounts.get("/api/me", headers=bearer(tokens)).json()
    assert me["user"]["email"] == "owner@example.com"
    assert me["user"]["role"] == "owner"
    assert me["account"]["name"] == "Acme Traders"
    assert me["account"]["id"].startswith("acc_")
    assert "password_hash" not in me["user"]


def test_duplicate_email_is_rejected_case_insensitively(accounts):
    signup(accounts, "dup@example.com")
    response = accounts.post(
        "/api/auth/signup",
        json={"email": "DUP@example.com", "password": PASSWORD, "name": "X", "organization_name": "Y"},
    )
    assert response.status_code == 409


def test_short_password_is_rejected(accounts):
    response = accounts.post(
        "/api/auth/signup",
        json={"email": "short@example.com", "password": "short", "name": "X", "organization_name": "Y"},
    )
    assert response.status_code == 400


def test_login_success_and_identical_failure_messages(accounts):
    signup(accounts, "login@example.com")

    ok = accounts.post("/api/auth/login", json={"email": "LOGIN@example.com", "password": PASSWORD})
    assert ok.status_code == 200
    assert accounts.get("/api/me", headers=bearer(ok.json())).status_code == 200

    wrong_password = accounts.post("/api/auth/login", json={"email": "login@example.com", "password": "nope-nope"})
    unknown_email = accounts.post("/api/auth/login", json={"email": "ghost@example.com", "password": "nope-nope"})
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json()["error"]["message"] == unknown_email.json()["error"]["message"]


def test_me_requires_a_valid_token(accounts):
    assert accounts.get("/api/me").status_code == 401
    assert accounts.get("/api/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401

    tokens = signup(accounts, "tamper@example.com")
    header, payload, signature = tokens["access_token"].split(".")
    forged = f"{header}.{payload}.{signature[::-1]}"
    assert accounts.get("/api/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_refresh_rotates_and_reuse_revokes_every_session(accounts):
    first = signup(accounts, "rotate@example.com")

    second = accounts.post("/api/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert second.status_code == 200
    second = second.json()
    assert second["refresh_token"] != first["refresh_token"]

    # Replaying the rotated token looks like theft: it fails and kills the new session too.
    assert accounts.post("/api/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code == 401
    assert accounts.post("/api/auth/refresh", json={"refresh_token": second["refresh_token"]}).status_code == 401


def test_logout_revokes_the_refresh_token(accounts):
    tokens = signup(accounts, "logout@example.com")
    body = {"refresh_token": tokens["refresh_token"]}
    assert accounts.post("/api/auth/logout", json=body).status_code == 204
    assert accounts.post("/api/auth/refresh", json=body).status_code == 401
    assert accounts.post("/api/auth/logout", json=body).status_code == 204


def test_login_is_rate_limited_per_ip(accounts, monkeypatch):
    # Pin the clock so the attempts cannot straddle two one-minute windows.
    monkeypatch.setattr("src.accounts.security.ratelimit.time.time", lambda: 1_800_000_010.0)
    limit = accounts.app.state.resources.settings.rate_limit.auth_requests_per_minute
    body = {"email": "nobody@example.com", "password": "wrong-password"}
    codes = [accounts.post("/api/auth/login", json=body).status_code for _ in range(limit + 1)]
    assert codes[:limit] == [401] * limit
    assert codes[-1] == 429


def test_logs_and_responses_never_echo_password(accounts, caplog):
    caplog.set_level("DEBUG")
    signup(accounts, "secret@example.com")
    accounts.post("/api/auth/login", json={"email": "secret@example.com", "password": PASSWORD})
    assert PASSWORD not in caplog.text


def test_health_checks_database_redis_and_extraction_service(accounts):
    body = accounts.get("/health").json()
    assert set(body["checks"]) == {"database", "redis", "extraction"}
    assert body["checks"]["database"]["status"] == body["checks"]["redis"]["status"] == "ok"
    # Nothing listens where this fixture points the extraction client.
    assert body["checks"]["extraction"]["status"] == "down"
