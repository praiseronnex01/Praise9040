from io import BytesIO

from PIL import Image

from app.extensions import db
from app.models import Folder, StoredFile, User
from tests.conftest import login
from tests.helpers import upload


def test_multiple_uploads_create_metadata_and_files(client, owner, app):
    login(client, owner.email, "OwnerPass123!")
    response = upload(
        client,
        [
            ("notes.txt", b"hello fileshare", "text/plain"),
            ("data.json", b'{"ok": true}', "application/json"),
        ],
    )
    assert response.status_code == 200
    assert response.json["success"] is True
    with app.app_context():
        files = StoredFile.query.order_by(StoredFile.original_name).all()
        assert [file.original_name for file in files] == ["data.json", "notes.txt"]
        for file in files:
            assert file.sha256
            assert file.size_bytes > 0


def test_valid_image_upload(client, owner, app):
    login(client, owner.email, "OwnerPass123!")
    image = BytesIO()
    Image.new("RGB", (4, 4), "blue").save(image, format="PNG")
    response = upload(client, [("image.png", image.getvalue(), "image/png")])
    assert response.status_code == 200
    with app.app_context():
        assert StoredFile.query.filter_by(extension="png").count() == 1


def test_unsupported_and_spoofed_files_are_rejected(client, owner, app):
    login(client, owner.email, "OwnerPass123!")
    response = upload(client, [("program.exe", b"MZ executable", "application/octet-stream")])
    assert response.status_code == 400
    assert b"unsupported file type" in response.data
    response = upload(client, [("fake.png", b"not an image", "image/png")])
    assert response.status_code == 400
    assert b"invalid or unsafe" in response.data
    with app.app_context():
        assert StoredFile.query.count() == 0


def test_storage_quota_is_enforced(client, owner, app):
    login(client, owner.email, "OwnerPass123!")
    with app.app_context():
        user = db.session.get(User, owner.id)
        user.storage_quota_bytes = 4
        db.session.commit()
    response = upload(client, [("large.txt", b"12345", "text/plain")])
    assert response.status_code == 400
    assert b"storage quota" in response.data


def test_folder_creation_and_cross_user_folder_rejection(client, owner, recipient, app):
    login(client, owner.email, "OwnerPass123!")
    response = client.post("/folders", data={"name": "Projects"}, follow_redirects=True)
    assert b"Folder created" in response.data
    with app.app_context():
        other_folder = Folder(user_id=recipient.id, name="Private")
        db.session.add(other_folder)
        db.session.commit()
        folder_id = other_folder.id
    response = upload(client, [("secret.txt", b"secret", "text/plain")])
    assert response.status_code == 200
    response = client.post(
        "/upload",
        data={"files": [(BytesIO(b"secret"), "secret.txt")], "folder_id": folder_id},
        headers={"X-Requested-With": "XMLHttpRequest"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert b"selected folder does not exist" in response.data


def test_rename_preview_download_and_delete(client, owner, app):
    login(client, owner.email, "OwnerPass123!")
    upload(client, [("<script>.txt", b"<script>alert(1)</script>", "text/plain")])
    with app.app_context():
        file = StoredFile.query.one()
        file_id = file.id
    response = client.post(f"/files/{file_id}/rename", data={"name": "renamed"}, follow_redirects=True)
    assert b"File renamed" in response.data
    with app.app_context():
        assert db.session.get(StoredFile, file_id).original_name == "renamed.txt"
    response = client.get(f"/files/{file_id}/preview")
    assert response.status_code == 200
    assert b"&lt;script&gt;" in response.data
    assert b"<script>alert(1)</script>" not in response.data
    response = client.get(f"/files/{file_id}/download")
    assert response.status_code == 200
    assert "attachment" in response.headers["Content-Disposition"]
    response.close()
    response = client.post(f"/files/{file_id}/delete", follow_redirects=True)
    assert b"File deleted" in response.data
    with app.app_context():
        assert db.session.get(StoredFile, file_id) is None


def test_non_owner_cannot_manage_file(client, owner, recipient):
    login(client, owner.email, "OwnerPass123!")
    upload(client, [("private.txt", b"private", "text/plain")])
    with client.application.app_context():
        from app.models import StoredFile

        file_id = StoredFile.query.one().id
    other = client.application.test_client()
    login(other, recipient.email, "RecipientPass123!")
    assert other.get(f"/files/{file_id}").status_code == 403
    assert other.post(f"/files/{file_id}/delete").status_code == 403
    assert other.get(f"/files/{file_id}/download").status_code == 403
