from tests.conftest import login


def test_public_pages(client):
    for path in ["/", "/login", "/register", "/forgot-password", "/missing-page"]:
        response = client.get(path)
        assert response.status_code in {200, 404}
        assert b"FileShare" in response.data


def test_user_pages_render(client, owner):
    login(client, owner.email, "OwnerPass123!")
    for path in ["/dashboard", "/upload", "/files", "/shared", "/history", "/profile", "/settings", "/notifications"]:
        response = client.get(path)
        assert response.status_code == 200, path
        assert b"FileShare" in response.data


def test_admin_pages_render(client, admin):
    login(client, admin.email, "AdminPass123!")
    for path in ["/admin/", "/admin/users", "/admin/files", "/admin/activity", "/admin/reports"]:
        response = client.get(path)
        assert response.status_code == 200, path


def test_security_headers_present(client):
    response = client.get("/")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" in response.headers
