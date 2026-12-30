from tests.conftest import USER_PASSWORD


def test_signup_creates_regular_user_and_hides_password(client):
    res = client.post(
        "/auth/signup",
        json={
            "full_name": "New Member",
            "email": "Member@TestCinema.com",
            "password": "Password123!",
        },
    )
    assert res.status_code == 201
    data = res.json()
    assert data["email"] == "member@testcinema.com"
    assert data["role"] == "user"
    assert "password" not in data
    assert "hashed_password" not in data


def test_signup_ignores_role_injection(client):
    res = client.post(
        "/auth/signup",
        json={
            "full_name": "Sneaky User",
            "email": "sneaky@testcinema.com",
            "password": "Password123!",
            "role": "admin",
        },
    )
    assert res.status_code == 201
    assert res.json()["role"] == "user"


def test_signup_duplicate_email_returns_409(client, regular_user):
    res = client.post(
        "/auth/signup",
        json={
            "full_name": "Duplicate",
            "email": regular_user.email,
            "password": "Password123!",
        },
    )
    assert res.status_code == 409


def test_login_success_and_wrong_password(client, regular_user):
    ok_res = client.post(
        "/auth/login",
        json={"email": regular_user.email, "password": USER_PASSWORD},
    )
    assert ok_res.status_code == 200
    body = ok_res.json()
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str) and len(body["access_token"]) > 20
    assert body["user"]["email"] == regular_user.email

    bad_res = client.post(
        "/auth/login",
        json={"email": regular_user.email, "password": "WrongPassword!"},
    )
    assert bad_res.status_code == 401


def test_me_requires_auth_and_returns_current_user(client, regular_user, user_headers):
    assert client.get("/auth/me").status_code == 401

    res = client.get("/auth/me", headers=user_headers)
    assert res.status_code == 200
    assert res.json()["id"] == regular_user.id
    assert res.json()["role"] == "user"


def test_admin_users_rbac(client, admin_headers, user_headers):
    assert client.get("/admin/users").status_code == 401
    assert client.get("/admin/users", headers=user_headers).status_code == 403

    res = client.get("/admin/users", headers=admin_headers)
    assert res.status_code == 200
    assert len(res.json()) == 2


def test_promote_user_flow_and_edge_cases(client, regular_user, admin_headers, user_headers):
    # Regular user cannot promote themselves.
    forbidden = client.patch(
        f"/admin/users/{regular_user.id}/promote",
        headers=user_headers,
    )
    assert forbidden.status_code == 403

    # Admin promotes regular user.
    promote = client.patch(
        f"/admin/users/{regular_user.id}/promote",
        headers=admin_headers,
    )
    assert promote.status_code == 200
    assert promote.json()["role"] == "admin"

    # Takes effect immediately from DB without requiring re-login.
    assert client.get("/admin/users", headers=user_headers).status_code == 200

    # Promoting again returns 409; missing user returns 404.
    assert (
        client.patch(
            f"/admin/users/{regular_user.id}/promote",
            headers=admin_headers,
        ).status_code
        == 409
    )
    assert client.patch("/admin/users/9999/promote", headers=admin_headers).status_code == 404