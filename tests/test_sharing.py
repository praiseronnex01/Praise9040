from app.extensions import db
from app.models import DownloadHistory, Notification, Share, StoredFile, User, utcnow
from tests.conftest import login
from tests.helpers import upload


def create_file(client):
    response = upload(client, [("shared.txt", b"shared content", "text/plain")])
    assert response.status_code == 200
    with client.application.app_context():
        return StoredFile.query.one()


def test_direct_share_view_permission_and_download_permission(client, owner, recipient, app):
    login(client, owner.email, "OwnerPass123!")
    file = create_file(client)
    response = client.post(
        f"/files/{file.id}/share-user",
        data={"email": recipient.email, "permission": "view", "expires_days": "7"},
        follow_redirects=True,
    )
    assert b"File shared with" in response.data
    other = app.test_client()
    login(other, recipient.email, "RecipientPass123!")
    assert b"shared.txt" in other.get("/shared").data
    assert other.get(f"/files/{file.id}/preview").status_code == 200
    assert other.get(f"/files/{file.id}/download").status_code == 403
    with app.app_context():
        share = Share.query.one()
        share.permission = "download"
        db.session.commit()
        assert Notification.query.filter_by(user_id=recipient.id).count() == 1
    assert other.get(f"/files/{file.id}/download").status_code == 200
    with app.app_context():
        assert DownloadHistory.query.filter_by(user_id=recipient.id).count() == 1


def test_password_protected_public_link(client, owner, app):
    login(client, owner.email, "OwnerPass123!")
    file = create_file(client)
    client.post(
        f"/files/{file.id}/share-link",
        data={"permission": "download", "expires_days": "7", "password": "linkpass123"},
        follow_redirects=True,
    )
    with app.app_context():
        share = Share.query.one()
        token = share.token
    anonymous = app.test_client()
    response = anonymous.get(f"/s/{token}")
    assert b"Password required" in response.data
    anonymous.post(f"/s/{token}", data={"password": "wrong"})
    assert b"Password required" in anonymous.get(f"/s/{token}").data
    assert anonymous.get(f"/s/{token}/download").status_code == 403
    anonymous.post(f"/s/{token}", data={"password": "linkpass123"})
    assert anonymous.get(f"/s/{token}").status_code == 200
    assert anonymous.get(f"/s/{token}/download").status_code == 200
    with app.app_context():
        assert DownloadHistory.query.filter_by(source="link").count() == 1


def test_link_expiry_revocation_and_view_only(client, owner, app):
    login(client, owner.email, "OwnerPass123!")
    file = create_file(client)
    client.post(
        f"/files/{file.id}/share-link",
        data={"permission": "view", "expires_days": "0", "password": ""},
        follow_redirects=True,
    )
    with app.app_context():
        share = Share.query.one()
        token = share.token
        share_id = share.id
    anonymous = app.test_client()
    assert anonymous.get(f"/s/{token}/download").status_code == 403
    with app.app_context():
        share = db.session.get(Share, share_id)
        share.expires_at = utcnow().replace(microsecond=0)
        db.session.commit()
    assert anonymous.get(f"/s/{token}").status_code == 410
    with app.app_context():
        share = db.session.get(Share, share_id)
        share.expires_at = None
        db.session.commit()
    client.post(f"/shares/{share_id}/revoke")
    assert anonymous.get(f"/s/{token}").status_code == 410


def test_expired_link_notifies_owner_once(client, owner, app):
    login(client, owner.email, "OwnerPass123!")
    file = create_file(client)
    client.post(
        f"/files/{file.id}/share-link",
        data={"permission": "download", "expires_days": "1", "password": ""},
        follow_redirects=True,
    )
    with app.app_context():
        share = Share.query.one()
        share.expires_at = utcnow().replace(microsecond=0)
        db.session.commit()
    client.get("/dashboard")
    client.get("/dashboard")
    with app.app_context():
        assert Notification.query.filter_by(user_id=owner.id, title="Sharing link expired").count() == 1


def test_share_with_suspended_user_is_rejected(client, owner, recipient, app):
    login(client, owner.email, "OwnerPass123!")
    file = create_file(client)
    with app.app_context():
        user = db.session.get(User, recipient.id)
        user.is_active = False
        db.session.commit()
    response = client.post(
        f"/files/{file.id}/share-user",
        data={"email": recipient.email, "permission": "download", "expires_days": "7"},
        follow_redirects=True,
    )
    assert b"account is suspended" in response.data
