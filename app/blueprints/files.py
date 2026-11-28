from datetime import datetime, timedelta

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db, limiter
from ..forms import FolderForm, RenameForm, ShareLinkForm, ShareUserForm
from ..models import DownloadHistory, Folder, Share, StoredFile
from ..security import log_activity
from ..services.files import (
    TEXT_EXTENSIONS,
    UploadError,
    clean_filename,
    delete_stored_file,
    file_download_response,
    get_extension,
    read_text_preview,
    record_download,
    save_uploads,
)
from ..services.sharing import (
    ShareError,
    can_download_file,
    create_link_share,
    create_user_share,
    direct_share_for,
)


bp = Blueprint("files", __name__)


def owned_file_or_404(file_id):
    stored_file = db.session.get(StoredFile, file_id)
    if stored_file is None:
        abort(404)
    if stored_file.owner_id != current_user.id:
        abort(403)
    return stored_file


def is_ajax_upload():
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


@bp.route("/upload", methods=["GET", "POST"])
@login_required
@limiter.limit("30 per hour")
def upload():
    if request.method == "POST":
        try:
            folder_id = request.form.get("folder_id") or None
            save_uploads(
                request.files.getlist("files"),
                current_user.id,
                folder_id=folder_id,
                ip_address=request.remote_addr,
            )
        except UploadError as exc:
            if is_ajax_upload():
                return {"success": False, "errors": exc.errors}, 400
            for error in exc.errors:
                flash(error, "danger")
        else:
            if is_ajax_upload():
                return {"success": True, "redirect": url_for("files.my_files")}
            flash("Files uploaded successfully.", "success")
            return redirect(url_for("files.my_files"))
    folders = Folder.query.filter_by(user_id=current_user.id).order_by(Folder.name).all()
    return render_template("upload.html", folders=folders, max_files=current_app.config["MAX_FILES_PER_UPLOAD"], max_file_mb=current_app.config["MAX_FILE_SIZE"] // (1024 * 1024))


@bp.route("/folders", methods=["POST"])
@login_required
def create_folder():
    form = FolderForm()
    if form.validate_on_submit():
        name = form.name.data.strip()
        if Folder.query.filter_by(user_id=current_user.id, name=name).first():
            flash("A folder with that name already exists.", "danger")
        else:
            db.session.add(Folder(user_id=current_user.id, name=name))
            db.session.commit()
            log_activity(current_user.id, "folder_create", f"Created folder {name}", request.remote_addr)
            flash("Folder created.", "success")
    else:
        flash("Enter a valid folder name.", "danger")
    return redirect(url_for("files.my_files"))


@bp.post("/folders/<int:folder_id>/delete")
@login_required
def delete_folder(folder_id):
    folder = db.session.get(Folder, folder_id)
    if folder is None:
        abort(404)
    if folder.user_id != current_user.id:
        abort(403)
    name = folder.name
    db.session.delete(folder)
    db.session.commit()
    log_activity(current_user.id, "folder_delete", f"Deleted folder {name}; files moved to All files", request.remote_addr)
    flash("Folder deleted. Its files are still available in All files.", "success")
    return redirect(url_for("files.my_files"))


@bp.get("/files")
@login_required
def my_files():
    query = StoredFile.query.filter_by(owner_id=current_user.id)
    all_files = query.all()
    search = request.args.get("q", "").strip()
    file_type = request.args.get("type", "")
    date_from = parse_date(request.args.get("from"))
    date_to = parse_date(request.args.get("to"))
    folder_id = request.args.get("folder", type=int)

    if search:
        query = query.filter(StoredFile.original_name.ilike(f"%{search}%"))
    if file_type:
        query = query.filter(StoredFile.extension.in_(extensions_for_category(file_type)))
    if date_from:
        query = query.filter(StoredFile.created_at >= date_from)
    if date_to:
        query = query.filter(StoredFile.created_at < date_to + timedelta(days=1))
    if folder_id:
        query = query.filter_by(folder_id=folder_id)

    pagination = query.order_by(StoredFile.created_at.desc()).paginate(
        page=request.args.get("page", 1, type=int), per_page=12, error_out=False
    )
    folders = Folder.query.filter_by(user_id=current_user.id).order_by(Folder.name).all()
    return render_template(
        "files.html",
        files=pagination.items,
        pagination=pagination,
        folders=folders,
        folder_form=FolderForm(),
        selected_folder=folder_id,
        search=search,
        file_type=file_type,
        date_from=request.args.get("from", ""),
        date_to=request.args.get("to", ""),
        total_files=len(all_files),
        total_size=sum(file.size_bytes for file in all_files),
    )


def parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None


def extensions_for_category(category):
    categories = {
        "document": {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "csv", "json"},
        "image": {"png", "jpg", "jpeg", "gif", "webp"},
        "video": {"mp4", "webm", "mov"},
        "audio": {"mp3", "wav"},
        "archive": {"zip"},
    }
    return categories.get(category, set())


@bp.get("/files/<int:file_id>")
@login_required
def file_detail(file_id):
    stored_file = owned_file_or_404(file_id)
    shares = Share.query.filter_by(file_id=file_id).order_by(Share.created_at.desc()).all()
    return render_template(
        "file_detail.html",
        file=stored_file,
        shares=shares,
        rename_form=RenameForm(obj=stored_file),
        share_user_form=ShareUserForm(),
        share_link_form=ShareLinkForm(),
        folders=Folder.query.filter_by(user_id=current_user.id).order_by(Folder.name).all(),
    )


@bp.post("/files/<int:file_id>/rename")
@login_required
def rename_file(file_id):
    stored_file = owned_file_or_404(file_id)
    form = RenameForm()
    if form.validate_on_submit():
        try:
            name = clean_filename(form.name.data)
            if not get_extension(name):
                name = f"{name}.{stored_file.extension}"
            if get_extension(name) != stored_file.extension:
                flash("Keep the original file extension when renaming.", "danger")
            else:
                old_name = stored_file.original_name
                stored_file.original_name = name
                db.session.commit()
                log_activity(current_user.id, "rename", f"Renamed {old_name} to {name}", request.remote_addr)
                flash("File renamed.", "success")
        except UploadError as exc:
            flash(str(exc), "danger")
    else:
        flash("Enter a valid file name.", "danger")
    return redirect(url_for("files.file_detail", file_id=file_id))


@bp.post("/files/<int:file_id>/move")
@login_required
def move_file(file_id):
    stored_file = owned_file_or_404(file_id)
    folder_id = request.form.get("folder_id", type=int)
    if folder_id:
        folder = db.session.get(Folder, folder_id)
        if folder is None or folder.user_id != current_user.id:
            abort(403)
        stored_file.folder_id = folder.id
    else:
        stored_file.folder_id = None
    db.session.commit()
    flash("File moved.", "success")
    return redirect(url_for("files.file_detail", file_id=file_id))


@bp.post("/files/<int:file_id>/delete")
@login_required
def delete_file(file_id):
    stored_file = owned_file_or_404(file_id)
    delete_stored_file(stored_file, current_user.id, request.remote_addr)
    flash("File deleted.", "success")
    return redirect(url_for("files.my_files"))


@bp.get("/files/<int:file_id>/download")
@login_required
def download_file(file_id):
    stored_file = db.session.get(StoredFile, file_id)
    if stored_file is None:
        abort(404)
    if not can_download_file(stored_file, current_user):
        abort(403)
    share = direct_share_for(stored_file, current_user)
    record_download(stored_file, current_user.id, share, "owner" if not share else "direct", request.remote_addr)
    flash("Your download has started.", "success")
    return file_download_response(stored_file)


@bp.get("/files/<int:file_id>/preview")
@login_required
def preview_file(file_id):
    stored_file = db.session.get(StoredFile, file_id)
    if stored_file is None:
        abort(404)
    share = direct_share_for(stored_file, current_user)
    if stored_file.owner_id != current_user.id and share is None and not current_user.is_admin:
        abort(403)
    if stored_file.extension in TEXT_EXTENSIONS:
        return render_template(
            "text_preview.html",
            file=stored_file,
            content=read_text_preview(stored_file),
            shared=stored_file.owner_id != current_user.id,
            download_url=url_for("files.download_file", file_id=stored_file.id) if can_download_file(stored_file, current_user) else None,
        )
    if stored_file.category in {"image", "video", "audio"} or stored_file.extension == "pdf":
        return file_download_response(stored_file, as_attachment=False)
    return render_template("preview_unavailable.html", file=stored_file)


@bp.post("/files/<int:file_id>/share-user")
@login_required
def share_with_user(file_id):
    stored_file = owned_file_or_404(file_id)
    form = ShareUserForm()
    if form.validate_on_submit():
        from ..models import User

        recipient = User.query.filter_by(email=form.email.data.strip().lower()).first()
        if recipient is None:
            flash("No active registered user has that email.", "danger")
        else:
            try:
                create_user_share(
                    stored_file,
                    recipient,
                    form.permission.data,
                    form.expires_days.data,
                    current_user.id,
                    request.remote_addr,
                )
                flash(f"File shared with {recipient.email}.", "success")
            except ShareError as exc:
                flash(str(exc), "danger")
    else:
        flash("Check the recipient email and permissions.", "danger")
    return redirect(url_for("files.file_detail", file_id=file_id))


@bp.post("/files/<int:file_id>/share-link")
@login_required
def create_share_link(file_id):
    stored_file = owned_file_or_404(file_id)
    form = ShareLinkForm()
    if form.validate_on_submit():
        try:
            share = create_link_share(
                stored_file,
                form.permission.data,
                form.expires_days.data,
                form.password.data,
                current_user.id,
                request.remote_addr,
            )
            flash("Sharing link generated. Copy it from the links section.", "success")
            return redirect(url_for("files.file_detail", file_id=file_id, created=share.token) + "#share-links")
        except ShareError as exc:
            flash(str(exc), "danger")
    else:
        flash("Check the link permission, expiry, and password.", "danger")
    return redirect(url_for("files.file_detail", file_id=file_id))


@bp.get("/history")
@login_required
def download_history():
    pagination = DownloadHistory.query.filter_by(user_id=current_user.id).order_by(
        DownloadHistory.downloaded_at.desc()
    ).paginate(page=request.args.get("page", 1, type=int), per_page=15, error_out=False)
    return render_template("history.html", downloads=pagination.items, pagination=pagination)
