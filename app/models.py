from datetime import datetime

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, UniqueConstraint
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db


def utcnow():
    return datetime.utcnow()


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="user")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    storage_quota_bytes = db.Column(db.BigInteger, nullable=False, default=1073741824)
    theme = db.Column(db.String(20), nullable=False, default="system")
    email_notifications = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    folders = db.relationship("Folder", back_populates="owner", cascade="all, delete-orphan")
    files = db.relationship(
        "StoredFile",
        back_populates="owner",
        cascade="all, delete-orphan",
        foreign_keys="StoredFile.owner_id",
    )
    shares_created = db.relationship(
        "Share", back_populates="owner", cascade="all, delete-orphan", foreign_keys="Share.owner_id"
    )
    shares_received = db.relationship(
        "Share", back_populates="recipient", foreign_keys="Share.recipient_id"
    )
    downloads = db.relationship("DownloadHistory", back_populates="user")
    notifications = db.relationship("Notification", back_populates="user", cascade="all, delete-orphan")
    activities = db.relationship("Activity", back_populates="user")

    @property
    def is_admin(self):
        return self.role == "admin"

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def used_storage(self):
        return sum(file.size_bytes for file in self.files)

    def remaining_storage(self):
        return max(0, self.storage_quota_bytes - self.used_storage())


class Folder(db.Model):
    __tablename__ = "folders"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_folder_user_name"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    owner = db.relationship("User", back_populates="folders")
    files = db.relationship("StoredFile", back_populates="folder")


class StoredFile(db.Model):
    __tablename__ = "stored_files"

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    folder_id = db.Column(db.Integer, db.ForeignKey("folders.id", ondelete="SET NULL"), index=True)
    original_name = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(255), nullable=False, unique=True)
    mime_type = db.Column(db.String(150), nullable=False)
    extension = db.Column(db.String(20), nullable=False)
    size_bytes = db.Column(db.BigInteger, nullable=False, default=0)
    sha256 = db.Column(db.String(64), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    owner = db.relationship("User", back_populates="files", foreign_keys=[owner_id])
    folder = db.relationship("Folder", back_populates="files")
    shares = db.relationship("Share", back_populates="file", cascade="all, delete-orphan")
    downloads = db.relationship("DownloadHistory", back_populates="file")

    @property
    def category(self):
        if self.extension in {"png", "jpg", "jpeg", "gif", "webp"}:
            return "image"
        if self.extension in {"mp4", "webm", "mov"}:
            return "video"
        if self.extension in {"mp3", "wav"}:
            return "audio"
        if self.extension == "zip":
            return "archive"
        if self.extension in {"txt", "csv", "json", "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx"}:
            return "document"
        return "other"


class Share(db.Model):
    __tablename__ = "shares"
    __table_args__ = (
        CheckConstraint("permission IN ('view', 'download')", name="ck_share_permission"),
    )

    id = db.Column(db.Integer, primary_key=True)
    file_id = db.Column(db.Integer, db.ForeignKey("stored_files.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    recipient_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    token = db.Column(db.String(64), nullable=False, unique=True, index=True)
    permission = db.Column(db.String(20), nullable=False, default="view")
    password_hash = db.Column(db.String(255))
    expires_at = db.Column(db.DateTime, index=True)
    revoked_at = db.Column(db.DateTime)
    expiry_notified = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    file = db.relationship("StoredFile", back_populates="shares")
    owner = db.relationship("User", back_populates="shares_created", foreign_keys=[owner_id])
    recipient = db.relationship("User", back_populates="shares_received", foreign_keys=[recipient_id])

    @property
    def is_expired(self):
        return self.expires_at is not None and self.expires_at <= utcnow()

    @property
    def is_revoked(self):
        return self.revoked_at is not None

    @property
    def is_valid(self):
        return not self.is_expired and not self.is_revoked

    @property
    def is_protected(self):
        return bool(self.password_hash)


class DownloadHistory(db.Model):
    __tablename__ = "download_history"

    id = db.Column(db.Integer, primary_key=True)
    file_id = db.Column(db.Integer, db.ForeignKey("stored_files.id", ondelete="SET NULL"), index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    share_id = db.Column(db.Integer, db.ForeignKey("shares.id", ondelete="SET NULL"))
    file_name = db.Column(db.String(255), nullable=False)
    file_size = db.Column(db.BigInteger, nullable=False, default=0)
    source = db.Column(db.String(30), nullable=False, default="owner")
    downloaded_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    file = db.relationship("StoredFile", back_populates="downloads")
    user = db.relationship("User", back_populates="downloads")


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    type = db.Column(db.String(30), nullable=False, default="info")
    link = db.Column(db.String(255))
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="notifications")


class Activity(db.Model):
    __tablename__ = "activities"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action = db.Column(db.String(50), nullable=False, index=True)
    detail = db.Column(db.String(500), nullable=False)
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User", back_populates="activities")


class PasswordReset(db.Model):
    __tablename__ = "password_resets"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User")
