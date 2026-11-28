from datetime import timedelta

from flask import Blueprint, jsonify, redirect, render_template, url_for
from flask_login import current_user, login_required
from sqlalchemy import text

from ..extensions import db
from ..models import DownloadHistory, Share, StoredFile, utcnow
from ..services.sharing import process_expired_shares


bp = Blueprint("main", __name__)


@bp.get("/")
def landing():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    return render_template("landing.html")


@bp.get("/dashboard")
@login_required
def dashboard():
    process_expired_shares(current_user.id)
    files = StoredFile.query.filter_by(owner_id=current_user.id).all()
    used = sum(file.size_bytes for file in files)
    quota = current_user.storage_quota_bytes
    shared_by_me = Share.query.filter_by(owner_id=current_user.id, revoked_at=None).count()
    shared_with_me = Share.query.filter(
        Share.recipient_id == current_user.id,
        Share.revoked_at.is_(None),
        (Share.expires_at.is_(None) | (Share.expires_at > utcnow())),
    ).count()
    downloads = DownloadHistory.query.filter_by(user_id=current_user.id).count()
    recent_activities = current_user.activities[-8:][::-1]

    start = utcnow() - timedelta(days=6)
    upload_days = [0] * 7
    download_days = [0] * 7
    today_index = utcnow().date().toordinal() - start.date().toordinal()
    for file in files:
        offset = file.created_at.date().toordinal() - start.date().toordinal()
        if 0 <= offset < 7:
            upload_days[offset] += 1
    recent_downloads = DownloadHistory.query.filter(
        DownloadHistory.user_id == current_user.id, DownloadHistory.downloaded_at >= start
    ).all()
    for download in recent_downloads:
        offset = download.downloaded_at.date().toordinal() - start.date().toordinal()
        if 0 <= offset < 7:
            download_days[offset] += 1

    labels = [(start + timedelta(days=index)).strftime("%a") for index in range(7)]
    chart_max = max(1, max(upload_days + download_days))
    return render_template(
        "dashboard.html",
        total_files=len(files),
        total_downloads=downloads,
        shared_by_me=shared_by_me,
        shared_with_me=shared_with_me,
        used_storage=used,
        quota=quota,
        storage_percent=round((used / quota) * 100, 1) if quota else 0,
        recent_files=files[-5:][::-1],
        recent_activities=recent_activities,
        upload_days=upload_days,
        download_days=download_days,
        chart_labels=labels,
        chart_max=chart_max,
        today_index=today_index,
    )


@bp.get("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify(status="ok", database="connected")
    except Exception:
        return jsonify(status="error", database="unavailable"), 503
