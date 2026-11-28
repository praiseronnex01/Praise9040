from app.extensions import db
from app.models import StoredFile, User
from tests.conftest import login
from tests.helpers import upload


def test_non_admin_cannot_access_admin_area(client, owner):
    login(client, owner.email, "OwnerPass123!")
    assert client.get("/admin/").status_code == 302
    assert client.get("/admin/users").status_code == 302


def test_admin_dashboard_and_reports(client, admin):
    login(client, admin.email, "AdminPass123!")
    assert client.get("/admin/").status_code == 200
    response = client.post("/admin/reports", data={"report_type": "summary"})
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert b"Registered users" in response.data


def test_admin_can_suspend_and_reactivate_user(client, admin, owner, app):
    login(client, admin.email, "AdminPass123!")
    owner_client = app.test_client()
    login(owner_client, owner.email, "OwnerPass123!")
    response = client.post(f"/admin/users/{owner.id}/status", data={"action": "suspend"}, follow_redirects=True)
    assert b"Account suspended" in response.data
    assert owner_client.get("/dashboard").status_code == 302
    response = login(owner_client, owner.email, "OwnerPass123!")
    assert b"account is suspended" in response.data
    client.post(f"/admin/users/{owner.id}/status", data={"action": "activate"}, follow_redirects=True)
    assert login(owner_client, owner.email, "OwnerPass123!").status_code == 200


def test_admin_cannot_suspend_self(client, admin):
    login(client, admin.email, "AdminPass123!")
    client.post(f"/admin/users/{admin.id}/status", data={"action": "suspend"}, follow_redirects=True)
    with client.application.app_context():
        assert db.session.get(User, admin.id).is_active is True


def test_admin_can_preview_and_remove_user_file(client, admin, owner, app):
    owner_client = app.test_client()
    login(owner_client, owner.email, "OwnerPass123!")
    upload(owner_client, [("moderated.txt", b"content", "text/plain")])
    with app.app_context():
        file = StoredFile.query.one()
        file_id = file.id
    login(client, admin.email, "AdminPass123!")
    assert client.get(f"/files/{file_id}/preview").status_code == 200
    response = client.post(f"/admin/files/{file_id}/delete", follow_redirects=True)
    assert b"owner was notified" in response.data
    with app.app_context():
        assert db.session.get(StoredFile, file_id) is None


def test_csv_values_are_safe_from_formula_injection():
    from app.blueprints.admin import csv_safe

    assert csv_safe("=1+1") == "'=1+1"
    assert csv_safe("normal") == "normal"
