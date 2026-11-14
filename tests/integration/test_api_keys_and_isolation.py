from __future__ import annotations

import time

from tests.integration.conftest import auth, signup


def _avoid_window_edge() -> None:
    """Rate limits use one-minute windows; don't let a test straddle two."""
    into_window = time.time() % 60
    if into_window > 55:
        time.sleep(60 - into_window + 0.1)


def _create_key(api, tokens, name="CI pipeline"):
    response = api.post("/api/api-keys", json={"name": name}, headers=auth(tokens))
    assert response.status_code == 201, response.text
    return response.json()


def test_api_key_is_shown_once_and_stored_hashed(api):
    tokens = signup(api, "keys@example.com")
    created = _create_key(api, tokens)
    assert created["key"].startswith("ep_")
    assert created["prefix"] == created["key"][:15]

    listed = api.get("/api/api-keys", headers=auth(tokens)).json()["items"]
    assert [item["id"] for item in listed] == [created["id"]]
    assert "key" not in listed[0]

    stored = api.portal.call(api.app.state.resources.mongo.database["api_keys"].find_one, {"_id": created["id"]})
    assert created["key"] not in str(stored)
    assert len(stored["key_hash"]) == 64


def test_api_key_authenticates_its_own_tenant(api):
    tokens = signup(api, "auth-key@example.com")
    tenant_id = api.get("/api/me", headers=auth(tokens)).json()["tenant"]["id"]
    created = _create_key(api, tokens)

    by_header = api.get("/test/whoami", headers={"X-API-Key": created["key"]})
    by_bearer = api.get("/test/whoami", headers={"Authorization": f"Bearer {created['key']}"})
    assert by_header.status_code == by_bearer.status_code == 200
    assert by_header.json() == {"tenant_id": tenant_id, "api_key_id": created["id"]}

    listed = api.get("/api/api-keys", headers=auth(tokens)).json()["items"]
    assert listed[0]["last_used_at"] is not None


def test_revoked_wrong_and_malformed_keys_are_rejected(api):
    tokens = signup(api, "revoke@example.com")
    created = _create_key(api, tokens)

    tampered = created["key"][:-4] + "AAAA"
    assert api.get("/test/whoami", headers={"X-API-Key": tampered}).status_code == 401
    assert api.get("/test/whoami", headers={"X-API-Key": "not-a-key"}).status_code == 401
    assert api.get("/test/whoami").status_code == 401

    assert api.delete(f"/api/api-keys/{created['id']}", headers=auth(tokens)).status_code == 204
    assert api.get("/test/whoami", headers={"X-API-Key": created["key"]}).status_code == 401
    assert api.get("/api/api-keys", headers=auth(tokens)).json()["items"] == []
    assert api.delete(f"/api/api-keys/{created['id']}", headers=auth(tokens)).status_code == 404


def test_tenants_cannot_see_or_revoke_each_others_keys(api):
    tenant_a = signup(api, "a@example.com", org="Tenant A")
    tenant_b = signup(api, "b@example.com", org="Tenant B")
    key_a = _create_key(api, tenant_a, name="A's key")

    assert api.get("/api/api-keys", headers=auth(tenant_b)).json()["items"] == []

    attempt = api.delete(f"/api/api-keys/{key_a['id']}", headers=auth(tenant_b))
    assert attempt.status_code == 404  # indistinguishable from a key that does not exist

    # A's key is untouched and still resolves to tenant A only.
    me_a = api.get("/api/me", headers=auth(tenant_a)).json()["tenant"]["id"]
    assert api.get("/test/whoami", headers={"X-API-Key": key_a["key"]}).json()["tenant_id"] == me_a
    assert len(api.get("/api/api-keys", headers=auth(tenant_a)).json()["items"]) == 1


def test_members_cannot_manage_keys(api):
    tokens = signup(api, "member-test@example.com")
    me = api.get("/api/me", headers=auth(tokens)).json()
    from src.common.auth.tokens import TokenService

    member_token = TokenService(api.app.state.resources.settings.auth).issue_access_token(
        user_id=me["user"]["id"], tenant_id=me["tenant"]["id"], role="member"
    )
    headers = {"Authorization": f"Bearer {member_token.token}"}
    assert api.get("/api/api-keys", headers=headers).status_code == 200
    assert api.post("/api/api-keys", json={"name": "x"}, headers=headers).status_code == 403


def test_tenant_rate_limit_returns_429_with_retry_after(make_api):
    api = make_api(requests_per_minute=3)
    tokens = signup(api, "limited@example.com")
    _avoid_window_edge()
    statuses = [api.get("/api/me", headers=auth(tokens)).status_code for _ in range(4)]
    assert statuses == [200, 200, 200, 429]

    limited = api.get("/api/me", headers=auth(tokens))
    assert limited.json()["error"]["code"] == "rate_limited"
    assert 0 < int(limited.headers["Retry-After"]) <= 60


def test_login_attempts_are_limited_per_ip(make_api):
    api = make_api(auth_requests_per_minute=2)
    body = {"email": "nobody@example.com", "password": "guess-guess-guess"}
    _avoid_window_edge()
    statuses = [api.post("/api/auth/login", json=body).status_code for _ in range(3)]
    assert statuses == [401, 401, 429]
