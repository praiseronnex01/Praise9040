import secrets
from datetime import timedelta

from flask import session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import Share, utcnow
from ..security import log_activity, notify_user


class ShareError(Exception):
    pass


def expiry_from_days(days):
    if days in {None, "", 0, "0"}:
        return None
    return utcnow() + timedelta(days=int(days))


def create_user_share(file, recipient, permission, expires_days, actor_id, ip_address=None):
    if recipient.id == file.owner_id:
        raise ShareError("You cannot share a file with yourself.")
    if not recipient.is_active:
        raise ShareError("This recipient account is suspended.")
    if permission not in {"view", "download"}:
        raise ShareError("Choose a valid sharing permission.")

    existing = Share.query.filter(
        Share.file_id == file.id,
        Share.recipient_id == recipient.id,
        Share.revoked_at.is_(None),
        Share.expires_at.is_(None) | (Share.expires_at > utcnow()),
    ).first()
    if existing:
        raise ShareError("This file is already shared with that user.")

    share = Share(
        file_id=file.id,
        owner_id=file.owner_id,
        recipient_id=recipient.id,
        token=secrets.token_urlsafe(24),
        permission=permission,
        expires_at=expiry_from_days(expires_days),
    )
    db.session.add(share)
    db.session.commit()
    notify_user(
        recipient.id,
        "A file was shared with you",
        f"{file.owner.full_name} shared {file.original_name} with you.",
        "info",
        url_for("sharing.shared_files"),
    )
    log_activity(actor_id, "share_user", f"Shared {file.original_name} with {recipient.email}", ip_address)
    return share


def create_link_share(file, permission, expires_days, password, actor_id, ip_address=None):
    if permission not in {"view", "download"}:
        raise ShareError("Choose a valid sharing permission.")
    share = Share(
        file_id=file.id,
        owner_id=file.owner_id,
        token=secrets.token_urlsafe(24),
        permission=permission,
        password_hash=generate_password_hash(password) if password else None,
        expires_at=expiry_from_days(expires_days),
    )
    db.session.add(share)
    db.session.commit()
    log_activity(actor_id, "share_link", f"Created a sharing link for {file.original_name}", ip_address)
    notify_user(
        file.owner_id,
        "Sharing link created",
        f"A {permission} link for {file.original_name} is ready.",
        "success",
        url_for("files.file_detail", file_id=file.id),
    )
    return share


def get_share_by_token(token):
    return Share.query.filter_by(token=token).first()


def session_key(share):
    return f"unlocked_share_{share.token}"


def share_is_unlocked(share):
    if share.owner_id and current_owner_id() == share.owner_id:
        return True
    return bool(session.get(session_key(share)))


def current_owner_id():
    from flask_login import current_user

    return current_user.id if current_user.is_authenticated else None


def direct_share_for(file, user):
    if not user or not user.is_authenticated:
        return None
    return Share.query.filter(
        Share.file_id == file.id,
        Share.recipient_id == user.id,
        Share.revoked_at.is_(None),
        Share.expires_at.is_(None) | (Share.expires_at > utcnow()),
    ).order_by(Share.created_at.desc()).first()


def can_access_file(file, user):
    return bool(file and (file.owner_id == current_owner_id() or direct_share_for(file, user)))


def can_download_file(file, user):
    if not file:
        return False
    if file.owner_id == current_owner_id():
        return True
    share = direct_share_for(file, user)
    return bool(share and share.permission == "download")


def revoke_share(share, actor_id, ip_address=None):
    if share.revoked_at is None:
        share.revoked_at = utcnow()
        db.session.commit()
        log_activity(actor_id, "revoke_share", f"Revoked sharing for {share.file.original_name}", ip_address)


def process_expired_shares(user_id):
    from ..models import Notification

    expired = Share.query.filter(
        Share.owner_id == user_id,
        Share.expiry_notified.is_(False),
        Share.expires_at.isnot(None),
        Share.expires_at <= utcnow(),
    ).all()
    if not expired:
        return
    for share in expired:
        share.expiry_notified = True
        db.session.add(
            Notification(
                user_id=user_id,
                title="Sharing link expired",
                message=f"The link for {share.file.original_name} has expired and can no longer be used.",
                type="warning",
                link=url_for("files.file_detail", file_id=share.file_id),
            )
        )
    db.session.commit()
