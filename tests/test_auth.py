import io
import re

from click.testing import CliRunner

from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.models import StoredFile, User
from tests.conftest import login


def test_registration_creates_hashed_account_and_signs_in(client, app):
    response = client.post(
        "/register",
        data={
            "full_name": "New User",
            "email": "NEW@example.com",
            "password": "StrongPass123!",
            "confirm_password": "StrongPass123!",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Good to see you, New." in response.data
    with app.app_context():
        user = User.query.filter_by(email="new@example.com").one()
        assert user.full_name == "New User"
        assert user.password_hash != "StrongPass123!"
        assert user.check_password("StrongPass123!")
        assert user.role == "user"


def test_duplicate_registration_is_rejected(client, app):
    with app.app_context():
        existing = User(full_name="Existing User", email="new@example.com")
        existing.set_password("StrongPass123!")
        db.session.add(existing)
        db.session.commit()
    response = client.post(
        "/register",
        data={
            "full_name": "Another User",
            "email": "new@example.com",
            "password": "StrongPass123!",
            "confirm_password": "StrongPass123!",
        },
    )
    assert response.status_code == 200
    assert b"already exists" in response.data


def test_ensure_admin_is_idempotent(app, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "Bootstrap@Example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "BootstrapPass123!")
    runner = CliRunner()
    with app.app_context():
        assert runner.invoke(app.cli.commands["ensure-admin"]).exit_code == 0
        assert runner.invoke(app.cli.commands["ensure-admin"]).exit_code == 0
        user = User.query.filter_by(email="bootstrap@example.com").one()
        assert user.role == "admin"
        assert user.check_password("BootstrapPass123!")


def test_login_rejects_wrong_password_and_accepts_valid_password(client, owner):
    assert login(client, owner.email, "incorrect").status_code == 200
    assert b"email or password is incorrect" in login(client, owner.email, "incorrect").data
    response = login(client, owner.email, "OwnerPass123!")
    assert response.status_code == 200
    assert b"Welcome back, File." in response.data


def test_logout_requires_post_and_clears_session(client, owner):
    login(client, owner.email, "OwnerPass123!")
    assert client.get("/logout").status_code == 405
    response = client.post("/logout", follow_redirects=True)
    assert response.status_code == 200
    assert b"You have been signed out" in response.data
    assert client.get("/dashboard").status_code == 302


def test_forgot_password_and_single_use_reset(client, owner):
    response = client.post("/forgot-password", data={"email": owner.email})
    assert response.status_code == 200
    match = re.search(rb'href="([^"]+/reset-password/[^"]+)"', response.data)
    assert match
    reset_url = match.group(1).decode()
    response = client.post(
        reset_url,
        data={"password": "BrandNewPass123!", "confirm_password": "BrandNewPass123!"},
        follow_redirects=True,
    )
    assert b"password has been reset" in response.data
    assert login(client, owner.email, "BrandNewPass123!").status_code == 200
    response = client.get(reset_url, follow_redirects=True)
    assert b"invalid or has expired" in response.data


def test_email_change_requires_current_password(client, owner, recipient):
    login(client, owner.email, "OwnerPass123!")
    response = client.post(
        "/profile",
        data={"full_name": "Updated Owner", "email": "updated@example.com", "current_password": "wrong"},
    )
    assert b"Enter your current password" in response.data
    response = client.post(
        "/profile",
        data={"full_name": "Updated Owner", "email": "updated@example.com", "current_password": "OwnerPass123!"},
        follow_redirects=True,
    )
    assert response.status_code == 200


def test_settings_update_theme_and_notification_preference(client, owner, app):
    login(client, owner.email, "OwnerPass123!")
    client.post("/settings", data={"theme": "dark", "email_notifications": "y"}, follow_redirects=True)
    with app.app_context():
        user = db.session.get(User, owner.id)
        assert user.theme == "dark"
        assert user.email_notifications is True


def test_csrf_protection_rejects_missing_token(tmp_path):
    class CSRFConfig(TestingConfig):
        WTF_CSRF_ENABLED = True

    application = create_app(CSRFConfig)
    application.config["UPLOAD_FOLDER"] = str(tmp_path / "csrf-uploads")
    with application.app_context():
        db.create_all()
        client = application.test_client()
        response = client.post(
            "/register",
            data={
                "full_name": "CSRF User",
                "email": "csrf@example.com",
                "password": "StrongPass123!",
                "confirm_password": "StrongPass123!",
            },
        )
        assert response.status_code == 400
        db.session.remove()
        db.drop_all()


def test_upload_form_supports_csrf_protected_upload(tmp_path):
    class CSRFConfig(TestingConfig):
        WTF_CSRF_ENABLED = True

    application = create_app(CSRFConfig)
    application.config["UPLOAD_FOLDER"] = str(tmp_path / "csrf-uploads")
    with application.app_context():
        db.create_all()
        user = User(full_name="CSRF Uploader", email="csrf-upload@example.com")
        user.set_password("StrongPass123!")
        db.session.add(user)
        db.session.commit()
        client = application.test_client()
        login_page = client.get("/login")
        token = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', login_page.data)
        assert token
        response = client.post(
            "/login",
            data={"csrf_token": token.group(1).decode(), "email": user.email, "password": "StrongPass123!"},
            follow_redirects=True,
        )
        assert response.status_code == 200
        upload_page = client.get("/upload")
        upload_token = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', upload_page.data)
        assert upload_token
        response = client.post(
            "/upload",
            data={
                "csrf_token": upload_token.group(1).decode(),
                "files": [(io.BytesIO(b"CSRF protected upload"), "csrf-upload.txt")],
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert b"csrf-upload.txt" in response.data
        assert StoredFile.query.filter_by(original_name="csrf-upload.txt").count() == 1
        db.session.remove()
        db.drop_all()
