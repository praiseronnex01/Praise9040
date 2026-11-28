from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required
from werkzeug.security import check_password_hash

from ..extensions import db
from ..models import Share, utcnow
from ..services.files import TEXT_EXTENSIONS, file_download_response, read_text_preview, record_download
from ..services.sharing import (
    get_share_by_token,
    revoke_share,
    session_key,
    share_is_unlocked,
)


bp = Blueprint("sharing", __name__)


@bp.get("/shared")
@login_required
def shared_files():
    with_me = Share.query.filter(
        Share.recipient_id == current_user.id,
        Share.revoked_at.is_(None),
        (Share.expires_at.is_(None) | (Share.expires_at > utcnow())),
    ).order_by(Share.created_at.desc()).all()
    by_me = Share.query.filter_by(owner_id=current_user.id).order_by(Share.created_at.desc()).all()
    return render_template("shared.html", with_me=with_me, by_me=by_me)


@bp.post("/shares/<int:share_id>/revoke")
@login_required
def revoke(share_id):
    share = db.session.get(Share, share_id)
    if share is None:
        abort(404)
    if share.owner_id != current_user.id:
        abort(403)
    revoke_share(share, current_user.id, request.remote_addr)
    flash("Sharing permission revoked.", "success")
    return redirect(request.referrer or url_for("sharing.shared_files"))


@bp.route("/s/<token>", methods=["GET", "POST"])
def public_share(token):
    share = get_share_by_token(token)
    if share is None:
        abort(404)
    if not share.is_valid:
        return render_template("share_unavailable.html", share=share), 410
    if share.is_protected and not share_is_unlocked(share):
        if request.method == "POST":
            password = request.form.get("password", "")
            if password and check_password_hash(share.password_hash, password):
                session[session_key(share)] = True
                session.permanent = True
                return redirect(url_for("sharing.public_share", token=token))
            flash("That password is incorrect.", "danger")
        return render_template("share_password.html", share=share)
    return render_template("public_share.html", share=share)


@bp.get("/s/<token>/download")
def public_download(token):
    share = accessible_share(token)
    if share.permission != "download":
        abort(403)
    user_id = current_user.id if current_user.is_authenticated else None
    record_download(share.file, user_id, share, "link", request.remote_addr)
    flash("Your download has started.", "success")
    return file_download_response(share.file)


@bp.get("/s/<token>/preview")
def public_preview(token):
    share = accessible_share(token)
    if share.file.extension in TEXT_EXTENSIONS:
        return render_template("text_preview.html", file=share.file, content=read_text_preview(share.file), shared=True, download_url=url_for("sharing.public_download", token=token) if share.permission == "download" else None)
    if share.file.category in {"image", "video", "audio"} or share.file.extension == "pdf":
        return file_download_response(share.file, as_attachment=False)
    return render_template("preview_unavailable.html", file=share.file, shared=True)


def accessible_share(token):
    share = get_share_by_token(token)
    if share is None:
        abort(404)
    if not share.is_valid:
        abort(410)
    if share.is_protected and not share_is_unlocked(share):
        flash("Enter the link password to access this file.", "warning")
        abort(403)
    return share
