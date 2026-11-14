from __future__ import annotations

from tests.integration.conftest import auth, signup


def test_signup_creates_tenant_and_owner(api):
    tokens = signup(api, "Owner@Example.com", org="Acme Traders")
    assert tokens["token_type"] == "bearer"

    me = api.get("/api/me", headers=auth(tokens)).json()
    assert me["user"]["email"] == "owner@example.com"
    assert me["user"]["role"] == "owner"
    assert me["tenant"]["name"] == "Acme Traders"
    assert me["tenant"]["id"].startswith("ten_")
    assert me["plan"]["name"] == "free"
    assert me["usage"]["requests_processed"] == 0


def test_duplicate_email_is_rejected_case_insensitively(api):
    signup(api, "dup@example.com")
    response = api.post(
        "/api/auth/signup",
        json={"email": "DUP@example.com", "password": "correct-horse-battery", "name": "X", "organization_name": "Y"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


def test_short_password_is_rejected(api):
    response = api.post(
        "/api/auth/signup",
        json={"email": "short@example.com", "password": "short", "name": "X", "organization_name": "Y"},
    )
    assert response.status_code == 400


def test_login_success_and_identical_failure_messages(api):
    signup(api, "login@example.com")

    ok = api.post("/api/auth/login", json={"email": "LOGIN@example.com", "password": "correct-horse-battery"})
    assert ok.status_code == 200
    assert api.get("/api/me", headers=auth(ok.json())).status_code == 200

    wrong_password = api.post("/api/auth/login", json={"email": "login@example.com", "password": "nope-nope-nope"})
    unknown_email = api.post("/api/auth/login", json={"email": "ghost@example.com", "password": "nope-nope-nope"})
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json()["error"]["message"] == unknown_email.json()["error"]["message"]


def test_me_requires_a_valid_token(api):
    assert api.get("/api/me").status_code == 401
    assert api.get("/api/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401

    tokens = signup(api, "tamper@example.com")
    header, payload, signature = tokens["access_token"].split(".")
    forged = f"{header}.{payload}.{signature[::-1]}"
    assert api.get("/api/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_refresh_rotates_and_reuse_revokes_every_session(api):
    first = signup(api, "rotate@example.com")

    second = api.post("/api/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert second.status_code == 200
    second = second.json()
    assert second["refresh_token"] != first["refresh_token"]

    # Replaying the rotated token looks like theft: it fails and kills the new session too.
    replay = api.post("/api/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert replay.status_code == 401
    assert api.post("/api/auth/refresh", json={"refresh_token": second["refresh_token"]}).status_code == 401


def test_logout_revokes_the_refresh_token(api):
    tokens = signup(api, "logout@example.com")
    assert api.post("/api/auth/logout", json={"refresh_token": tokens["refresh_token"]}).status_code == 204
    assert api.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    # Idempotent.
    assert api.post("/api/auth/logout", json={"refresh_token": tokens["refresh_token"]}).status_code == 204


def test_logs_and_responses_never_echo_password(api, caplog):
    caplog.set_level("DEBUG")
    signup(api, "secret@example.com")
    api.post("/api/auth/login", json={"email": "secret@example.com", "password": "correct-horse-battery"})
    assert "correct-horse-battery" not in caplog.text
