import csv
import io
from datetime import datetime, timedelta

from flask import Blueprint, Response, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Activity, DownloadHistory, Notification, Share, StoredFile, User, utcnow
from ..security import admin_required, log_activity, notify_user
from ..services.files import delete_stored_file


bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.get("/")
@login_required
@admin_required
def dashboard():
    files = StoredFile.query.all()
    users = User.query.order_by(User.created_at.desc()).all()
    top_users = sorted(users, key=lambda user: user.used_storage(), reverse=True)[:5]
    max_storage = max(1, max((user.used_storage() for user in top_users), default=1))
    start = utcnow() - timedelta(days=6)
    daily_files = [0] * 7
    for file in files:
        offset = file.created_at.date().toordinal() - start.date().toordinal()
        if 0 <= offset < 7:
            daily_files[offset] += 1
    return render_template(
        "admin/dashboard.html",
        total_users=len(users),
        active_users=sum(user.is_active for user in users),
        total_files=len(files),
        total_storage=sum(file.size_bytes for file in files),
        total_shares=Share.query.count(),
        total_downloads=DownloadHistory.query.count(),
        recent_users=users[:5],
        recent_activity=Activity.query.order_by(Activity.created_at.desc()).limit(10).all(),
        top_users=top_users,
        max_storage=max_storage,
        daily_files=daily_files,
        chart_labels=[(start + timedelta(days=index)).strftime("%a") for index in range(7)],
    )


@bp.get("/users")
@login_required
@admin_required
def users():
    query = User.query
    search = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    if search:
        query = query.filter(User.full_name.ilike(f"%{search}%") | User.email.ilike(f"%{search}%"))
    if status == "active":
        query = query.filter_by(is_active=True)
    elif status == "suspended":
        query = query.filter_by(is_active=False)
    pagination = query.order_by(User.created_at.desc()).paginate(
        page=request.args.get("page", 1, type=int), per_page=15, error_out=False
    )
    return render_template("admin/users.html", users=pagination.items, pagination=pagination, search=search, status=status)


@bp.post("/users/<int:user_id>/status")
@login_required
@admin_required
def toggle_user(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)
    if user.id == current_user.id:
        flash("You cannot suspend your own account.", "danger")
        return redirect(url_for("admin.users"))
    if user.is_admin:
        flash("Administrator accounts cannot be suspended here.", "danger")
        return redirect(url_for("admin.users"))
    action = request.form.get("action")
    if action not in {"activate", "suspend"}:
        abort(400)
    user.is_active = action == "activate"
    db.session.commit()
    notify_user(
        user.id,
        "Account activated" if user.is_active else "Account suspended",
        "Your account status was changed by an administrator.",
        "success" if user.is_active else "security",
    )
    log_activity(current_user.id, f"user_{action}", f"{action.title()} account for {user.email}", request.remote_addr)
    flash("Account activated." if user.is_active else "Account suspended.", "success")
    return redirect(url_for("admin.users"))


@bp.get("/files")
@login_required
@admin_required
def files():
    query = StoredFile.query.join(User, StoredFile.owner_id == User.id)
    search = request.args.get("q", "").strip()
    if search:
        query = query.filter(StoredFile.original_name.ilike(f"%{search}%") | User.email.ilike(f"%{search}%"))
    pagination = query.order_by(StoredFile.created_at.desc()).paginate(
        page=request.args.get("page", 1, type=int), per_page=15, error_out=False
    )
    return render_template("admin/files.html", files=pagination.items, pagination=pagination, search=search)


@bp.post("/files/<int:file_id>/delete")
@login_required
@admin_required
def delete_file(file_id):
    stored_file = db.session.get(StoredFile, file_id)
    if stored_file is None:
        abort(404)
    delete_stored_file(stored_file, current_user.id, request.remote_addr, admin_action=True)
    flash("File removed and the owner was notified.", "success")
    return redirect(url_for("admin.files"))


@bp.get("/activity")
@login_required
@admin_required
def activity():
    query = Activity.query
    search = request.args.get("q", "").strip()
    if search:
        query = query.filter(Activity.action.ilike(f"%{search}%") | Activity.detail.ilike(f"%{search}%"))
    pagination = query.order_by(Activity.created_at.desc()).paginate(
        page=request.args.get("page", 1, type=int), per_page=25, error_out=False
    )
    return render_template("admin/activity.html", activities=pagination.items, pagination=pagination, search=search)


@bp.route("/reports", methods=["GET", "POST"])
@login_required
@admin_required
def reports():
    report_type = request.values.get("report_type", "summary")
    if report_type not in {"summary", "users", "files", "shares", "downloads"}:
        report_type = "summary"
    date_from = parse_report_date(request.values.get("from"))
    date_to = parse_report_date(request.values.get("to"))
    if request.method == "POST":
        rows = report_rows(report_type, date_from, date_to)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerows(rows)
        log_activity(current_user.id, "report", f"Generated {report_type} report", request.remote_addr)
        filename = f"fileshare-{report_type}-{utcnow().strftime('%Y%m%d-%H%M')}.csv"
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    return render_template("admin/reports.html", report_type=report_type, date_from=request.values.get("from", ""), date_to=request.values.get("to", ""))


def parse_report_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None


def apply_date_range(query, column):
    date_from = parse_report_date(request.values.get("from"))
    date_to = parse_report_date(request.values.get("to"))
    if date_from:
        query = query.filter(column >= date_from)
    if date_to:
        query = query.filter(column < date_to + timedelta(days=1))
    return query


def report_rows(report_type, date_from, date_to):
    if report_type == "users":
        rows = [["ID", "Full name", "Email", "Role", "Status", "Storage used (bytes)", "Quota (bytes)", "Created"]]
        query = apply_date_range(User.query, User.created_at)
        for user in query.order_by(User.created_at.desc()):
            rows.append([user.id, csv_safe(user.full_name), user.email, user.role, "active" if user.is_active else "suspended", user.used_storage(), user.storage_quota_bytes, user.created_at.isoformat()])
        return rows
    if report_type == "files":
        rows = [["ID", "File name", "Owner", "Type", "Size (bytes)", "Folder", "Uploaded"]]
        query = apply_date_range(StoredFile.query, StoredFile.created_at)
        for file in query.order_by(StoredFile.created_at.desc()):
            rows.append([file.id, csv_safe(file.original_name), file.owner.email, file.mime_type, file.size_bytes, csv_safe(file.folder.name if file.folder else ""), file.created_at.isoformat()])
        return rows
    if report_type == "shares":
        rows = [["ID", "File", "Owner", "Recipient", "Permission", "Protected", "Expires", "Status", "Created"]]
        query = apply_date_range(Share.query, Share.created_at)
        for share in query.order_by(Share.created_at.desc()):
            status = "revoked" if share.is_revoked else "expired" if share.is_expired else "active"
            rows.append([share.id, csv_safe(share.file.original_name), share.owner.email, share.recipient.email if share.recipient else "public link", share.permission, "yes" if share.is_protected else "no", share.expires_at.isoformat() if share.expires_at else "never", status, share.created_at.isoformat()])
        return rows
    if report_type == "downloads":
        rows = [["ID", "File", "Downloaded by", "Source", "Size (bytes)", "Downloaded"]]
        query = apply_date_range(DownloadHistory.query, DownloadHistory.downloaded_at)
        for download in query.order_by(DownloadHistory.downloaded_at.desc()):
            rows.append([download.id, csv_safe(download.file_name), download.user.email if download.user else "anonymous", download.source, download.file_size, download.downloaded_at.isoformat()])
        return rows
    return [
        ["Metric", "Value"],
        ["Registered users", User.query.count()],
        ["Active users", User.query.filter_by(is_active=True).count()],
        ["Suspended users", User.query.filter_by(is_active=False).count()],
        ["Stored files", StoredFile.query.count()],
        ["Storage used (bytes)", db.session.query(db.func.coalesce(db.func.sum(StoredFile.size_bytes), 0)).scalar()],
        ["Shares", Share.query.count()],
        ["Active shares", Share.query.filter(Share.revoked_at.is_(None), Share.expires_at.is_(None) | (Share.expires_at > utcnow())).count()],
        ["Downloads", DownloadHistory.query.count()],
        ["Generated", utcnow().isoformat()],
    ]


def csv_safe(value):
    text = str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + text
    return text
