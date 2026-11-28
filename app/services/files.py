import hashlib
import os
import re
import tempfile
import warnings
from pathlib import Path

from flask import current_app, send_file, url_for
from PIL import Image
from sqlalchemy import func

from ..extensions import db
from ..models import DownloadHistory, Folder, StoredFile, User
from ..security import log_activity, notify_user


FILE_TYPES = {
    "pdf": ("application/pdf", "document"),
    "doc": ("application/msword", "document"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "document"),
    "xls": ("application/vnd.ms-excel", "document"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "document"),
    "ppt": ("application/vnd.ms-powerpoint", "document"),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "document"),
    "txt": ("text/plain", "document"),
    "csv": ("text/csv", "document"),
    "json": ("application/json", "document"),
    "png": ("image/png", "image"),
    "jpg": ("image/jpeg", "image"),
    "jpeg": ("image/jpeg", "image"),
    "gif": ("image/gif", "image"),
    "webp": ("image/webp", "image"),
    "mp4": ("video/mp4", "video"),
    "webm": ("video/webm", "video"),
    "mov": ("video/quicktime", "video"),
    "mp3": ("audio/mpeg", "audio"),
    "wav": ("audio/wav", "audio"),
    "zip": ("application/zip", "archive"),
}

IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
ZIP_EXTENSIONS = {"zip", "docx", "xlsx", "pptx"}
TEXT_EXTENSIONS = {"txt", "csv", "json"}
MEDIA_EXTENSIONS = {"mp4", "webm", "mov", "mp3", "wav"}


class UploadError(Exception):
    def __init__(self, errors):
        self.errors = errors if isinstance(errors, list) else [errors]
        super().__init__("; ".join(self.errors))


def clean_filename(filename):
    name = str(filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    if not name or name in {".", ".."}:
        raise UploadError("A valid file name is required.")
    if len(name) > 255:
        raise UploadError("File names must be 255 characters or fewer.")
    return name


def get_extension(filename):
    return Path(filename).suffix.lower().lstrip(".")


def validate_upload(upload):
    if not upload or not upload.filename:
        raise UploadError("Choose at least one file.")

    name = clean_filename(upload.filename)
    extension = get_extension(name)
    if extension not in FILE_TYPES:
        supported = ", ".join(sorted(FILE_TYPES))
        raise UploadError(f"{name}: unsupported file type. Allowed types: {supported}.")

    upload.stream.seek(0, os.SEEK_END)
    size = upload.stream.tell()
    upload.stream.seek(0)
    if size <= 0:
        raise UploadError(f"{name}: empty files are not supported.")
    if size > current_app.config["MAX_FILE_SIZE"]:
        limit_mb = current_app.config["MAX_FILE_SIZE"] // (1024 * 1024)
        raise UploadError(f"{name}: exceeds the {limit_mb} MB per-file limit.")

    declared_mime = (upload.mimetype or "").split(";", 1)[0].lower()
    expected_mime = FILE_TYPES[extension][0]
    if declared_mime not in {"", "application/octet-stream", expected_mime}:
        raise UploadError(f"{name}: the file content does not match its extension.")

    validate_contents(upload.stream, extension, name)
    upload.stream.seek(0)
    return name, extension, size, expected_mime


def validate_contents(stream, extension, name):
    header = stream.read(8192)
    stream.seek(0)

    if extension in IMAGE_EXTENSIONS:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(stream) as image:
                    image.verify()
        except Exception as exc:
            raise UploadError(f"{name}: the image is invalid or unsafe.") from exc
        stream.seek(0)
        return

    if extension in ZIP_EXTENSIONS:
        if not header.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
            raise UploadError(f"{name}: the file is not a valid ZIP-based document.")
        return

    if extension in {"doc", "xls", "ppt"}:
        if not header.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
            raise UploadError(f"{name}: the file is not a valid Office document.")
        return

    if extension == "pdf":
        if not header.startswith(b"%PDF-"):
            raise UploadError(f"{name}: the file is not a valid PDF.")
        return

    if extension in TEXT_EXTENSIONS:
        try:
            header.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise UploadError(f"{name}: text files must use UTF-8 encoding.") from exc
        return

    if extension in {"mp4", "mov"}:
        if len(header) < 12 or header[4:8] != b"ftyp":
            raise UploadError(f"{name}: the video file is invalid.")
        return

    if extension == "webm":
        if not header.startswith(b"\x1aE\xdf\xa3"):
            raise UploadError(f"{name}: the video file is invalid.")
        return

    if extension == "wav":
        if len(header) < 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
            raise UploadError(f"{name}: the audio file is invalid.")
        return

    if extension == "mp3":
        if not (header.startswith(b"ID3") or (len(header) > 1 and header[0] == 0xFF and header[1] & 0xE0 == 0xE0)):
            raise UploadError(f"{name}: the audio file is invalid.")


def storage_root():
    return Path(current_app.config["UPLOAD_FOLDER"]).resolve()


def storage_path(stored_file):
    root = storage_root()
    path = (root / str(stored_file.owner_id) / stored_file.stored_name).resolve()
    if path.parent != (root / str(stored_file.owner_id)).resolve():
        raise ValueError("Invalid stored file path.")
    return path


def save_uploads(uploads, owner_id, folder_id=None, ip_address=None):
    incoming = [upload for upload in uploads if upload and upload.filename]
    if not incoming:
        raise UploadError("Choose at least one file.")
    if len(incoming) > current_app.config["MAX_FILES_PER_UPLOAD"]:
        raise UploadError(f"Upload at most {current_app.config['MAX_FILES_PER_UPLOAD']} files at once.")

    validated = []
    errors = []
    for upload in incoming:
        try:
            validated.append((upload, *validate_upload(upload)))
        except UploadError as exc:
            errors.extend(exc.errors)
    if errors:
        raise UploadError(errors)

    owner = db.session.get(User, owner_id, with_for_update=True)
    if owner is None or not owner.is_active:
        raise UploadError("This account cannot upload files.")

    folder = None
    if folder_id:
        try:
            folder = db.session.get(Folder, int(folder_id))
        except (TypeError, ValueError) as exc:
            raise UploadError("The selected folder does not exist.") from exc
        if folder is None or folder.user_id != owner_id:
            raise UploadError("The selected folder does not exist.")

    total_size = sum(item[3] for item in validated)
    used = db.session.query(func.coalesce(func.sum(StoredFile.size_bytes), 0)).filter(
        StoredFile.owner_id == owner_id
    ).scalar()
    if used + total_size > owner.storage_quota_bytes:
        raise UploadError("This upload exceeds your available storage quota.")

    owner_directory = storage_root() / str(owner_id)
    owner_directory.mkdir(parents=True, exist_ok=True)
    saved_paths = []
    created_files = []

    try:
        for upload, name, extension, size, mime_type in validated:
            descriptor, temp_name = tempfile.mkstemp(prefix=".upload-", dir=owner_directory)
            temp_path = Path(temp_name)
            digest = hashlib.sha256()
            actual_size = 0
            try:
                with os.fdopen(descriptor, "wb") as destination:
                    upload.stream.seek(0)
                    while True:
                        chunk = upload.stream.read(1024 * 1024)
                        if not chunk:
                            break
                        destination.write(chunk)
                        digest.update(chunk)
                        actual_size += len(chunk)
                if actual_size != size:
                    raise UploadError(f"{name}: the file changed during upload.")
                stored_name = f"{os.urandom(16).hex()}.{extension}"
                final_path = owner_directory / stored_name
                os.replace(temp_path, final_path)
                saved_paths.append(final_path)
            finally:
                temp_path.unlink(missing_ok=True)

            stored_file = StoredFile(
                owner_id=owner_id,
                folder_id=folder.id if folder else None,
                original_name=name,
                stored_name=stored_name,
                mime_type=mime_type,
                extension=extension,
                size_bytes=actual_size,
                sha256=digest.hexdigest(),
            )
            db.session.add(stored_file)
            created_files.append(stored_file)

        db.session.commit()
    except Exception:
        db.session.rollback()
        for path in saved_paths:
            path.unlink(missing_ok=True)
        raise

    names = ", ".join(file.original_name for file in created_files)
    log_activity(owner_id, "upload", f"Uploaded {len(created_files)} file(s): {names[:400]}", ip_address)
    notify_user(
        owner_id,
        "Upload complete",
        f"{len(created_files)} file(s) uploaded successfully.",
        "success",
        url_for("files.my_files"),
    )
    return created_files


def delete_stored_file(stored_file, actor_id=None, ip_address=None, admin_action=False):
    file_id = stored_file.id
    owner_id = stored_file.owner_id
    name = stored_file.original_name
    path = storage_path(stored_file)
    db.session.delete(stored_file)
    db.session.commit()
    path.unlink(missing_ok=True)
    log_activity(actor_id, "admin_delete" if admin_action else "delete", f"Deleted {name}", ip_address)
    if actor_id != owner_id:
        notify_user(owner_id, "File removed", f"An administrator removed {name}.", "warning")


def file_download_response(stored_file, as_attachment=True):
    kwargs = {
        "mimetype": stored_file.mime_type,
        "conditional": True,
        "as_attachment": as_attachment,
    }
    if as_attachment:
        kwargs["download_name"] = stored_file.original_name
    return send_file(storage_path(stored_file), **kwargs)


def record_download(stored_file, user_id=None, share=None, source="owner", ip_address=None):
    db.session.add(
        DownloadHistory(
            file_id=stored_file.id,
            user_id=user_id,
            share_id=share.id if share else None,
            file_name=stored_file.original_name,
            file_size=stored_file.size_bytes,
            source=source,
        )
    )
    db.session.commit()
    log_activity(user_id, "download", f"Downloaded {stored_file.original_name}", ip_address)
    if stored_file.owner_id != user_id:
        notify_user(
            stored_file.owner_id,
            "File downloaded",
            f"{stored_file.original_name} was downloaded.",
            "info",
            url_for("files.file_detail", file_id=stored_file.id),
        )


def read_text_preview(stored_file):
    with storage_path(stored_file).open("rb") as source:
        content = source.read(1024 * 1024)
    return content.decode("utf-8-sig", errors="replace")
