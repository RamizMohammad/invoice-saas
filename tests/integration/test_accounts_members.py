from __future__ import annotations

from tests.integration.conftest import PASSWORD, bearer, login, signup


def _add(client, owner_tokens, email: str, role: str = "member"):
    return client.post(
        "/api/members",
        headers=bearer(owner_tokens),
        json={"email": email, "name": email.split("@")[0], "password": PASSWORD, "role": role},
    )


def _team(client):
    """An account with an owner, an admin and a member, all logged in."""
    owner = signup(client, "owner@acme.example.com")
    assert _add(client, owner, "admin@acme.example.com", "admin").status_code == 201
    assert _add(client, owner, "member@acme.example.com").status_code == 201
    return owner, login(client, "admin@acme.example.com"), login(client, "member@acme.example.com")


def _id_of(client, tokens) -> str:
    return client.get("/api/me", headers=bearer(tokens)).json()["user"]["id"]


def test_owner_adds_members_who_can_log_in(accounts):
    owner, admin, member = _team(accounts)

    listed = accounts.get("/api/members", headers=bearer(member)).json()["items"]
    assert [(m["email"], m["role"]) for m in listed] == [
        ("owner@acme.example.com", "owner"),
        ("admin@acme.example.com", "admin"),
        ("member@acme.example.com", "member"),
    ]
    me = accounts.get("/api/me", headers=bearer(admin)).json()
    assert me["account"]["id"] == accounts.get("/api/me", headers=bearer(owner)).json()["account"]["id"]


def test_who_can_add_members(accounts):
    owner, admin, member = _team(accounts)
    assert _add(accounts, member, "x@acme.example.com").status_code == 403
    assert _add(accounts, admin, "admin2@acme.example.com", "admin").status_code == 403
    assert _add(accounts, admin, "member2@acme.example.com").status_code == 201
    assert _add(accounts, owner, "member2@acme.example.com").status_code == 409
    # Nobody can be given the owner role.
    assert _add(accounts, owner, "boss@acme.example.com", "owner").status_code == 422


def test_only_owner_changes_roles_and_change_applies_at_once(accounts):
    owner, admin, member = _team(accounts)
    member_id = _id_of(accounts, member)

    assert accounts.patch(f"/api/members/{member_id}", headers=bearer(admin), json={"role": "admin"}).status_code == 403
    response = accounts.patch(f"/api/members/{member_id}", headers=bearer(owner), json={"role": "admin"})
    assert response.status_code == 200
    assert response.json()["role"] == "admin"
    # The member's existing token now carries admin rights.
    assert accounts.get("/api/me", headers=bearer(member)).json()["user"]["role"] == "admin"

    owner_id = _id_of(accounts, owner)
    assert accounts.patch(f"/api/members/{owner_id}", headers=bearer(owner), json={"role": "member"}).status_code == 400


def test_removing_members(accounts):
    owner, admin, member = _team(accounts)
    owner_id, admin_id, member_id = (_id_of(accounts, t) for t in (owner, admin, member))

    assert accounts.delete(f"/api/members/{admin_id}", headers=bearer(member)).status_code == 403
    assert accounts.delete(f"/api/members/{admin_id}", headers=bearer(admin)).status_code == 403
    assert accounts.delete(f"/api/members/{owner_id}", headers=bearer(owner)).status_code == 400

    assert accounts.delete(f"/api/members/{member_id}", headers=bearer(admin)).status_code == 204
    # Removed: their access token and refresh token stop working.
    assert accounts.get("/api/me", headers=bearer(member)).status_code == 401
    assert accounts.post("/api/auth/refresh", json={"refresh_token": member["refresh_token"]}).status_code == 401
    assert accounts.delete(f"/api/members/{member_id}", headers=bearer(owner)).status_code == 404


def test_accounts_cannot_see_each_others_members(accounts):
    _, _, member = _team(accounts)
    other = signup(accounts, "owner@other.example.com", org="Other Co")
    member_id = _id_of(accounts, member)

    listed = accounts.get("/api/members", headers=bearer(other)).json()["items"]
    assert [m["email"] for m in listed] == ["owner@other.example.com"]
    assert accounts.delete(f"/api/members/{member_id}", headers=bearer(other)).status_code == 404
    assert accounts.patch(f"/api/members/{member_id}", headers=bearer(other), json={"role": "admin"}).status_code == 404
