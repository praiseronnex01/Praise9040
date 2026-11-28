import secrets
from datetime import timedelta
from urllib.parse import urlparse

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db, limiter
from ..forms import (
    ForgotPasswordForm,
    LoginForm,
    PasswordChangeForm,
    ProfileForm,
    RegistrationForm,
    ResetPasswordForm,
    SettingsForm,
)
from ..models import Notification, PasswordReset, User, utcnow
from ..security import hash_token, log_activity, notify_user, send_reset_email
from ..services.sharing import process_expired_shares


bp = Blueprint("auth", __name__)


def safe_next_url():
    next_url = request.args.get("next", "")
    parsed = urlparse(next_url)
    if not next_url or parsed.scheme or parsed.netloc:
        return url_for("main.dashboard")
    return next_url


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per hour")
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = RegistrationForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if User.query.filter_by(email=email).first():
            form.email.errors.append("An account with this email already exists.")
        else:
            user = User(
                full_name=form.full_name.data.strip(),
                email=email,
                storage_quota_bytes=current_app.config["DEFAULT_STORAGE_QUOTA"],
            )
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.commit()
            notify_user(user.id, "Welcome to FileShare", "Your account is ready. Upload your first file to get started.", "success", url_for("files.upload"))
            log_activity(user.id, "register", "Created an account", request.remote_addr)
            login_user(user)
            flash("Your account has been created.", "success")
            return redirect(url_for("main.dashboard"))
    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        if user is None or not user.check_password(form.password.data):
            flash("The email or password is incorrect.", "danger")
        elif not user.is_active:
            flash("This account is suspended. Contact an administrator.", "danger")
        else:
            login_user(user, remember=form.remember.data)
            session.permanent = bool(form.remember.data)
            log_activity(user.id, "login", "Signed in", request.remote_addr)
            flash(f"Welcome back, {user.full_name.split()[0]}.", "success")
            return redirect(safe_next_url())
    return render_template("auth/login.html", form=form)


@bp.post("/logout")
@login_required
def logout():
    log_activity(current_user.id, "logout", "Signed out", request.remote_addr)
    logout_user()
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("5 per hour")
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = ForgotPasswordForm()
    dev_reset_url = None
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email, is_active=True).first()
        if user:
            PasswordReset.query.filter_by(user_id=user.id, used_at=None).update({"used_at": utcnow()})
            raw_token = secrets.token_urlsafe(32)
            reset = PasswordReset(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=utcnow() + timedelta(minutes=current_app.config["PASSWORD_RESET_MINUTES"]),
            )
            db.session.add(reset)
            db.session.commit()
            reset_url = url_for("auth.reset_password", token=raw_token, _external=True)
            try:
                delivered = send_reset_email(user.email, reset_url)
            except Exception:
                delivered = False
                current_app.logger.exception("Password reset email could not be sent")
            if not delivered and current_app.config["APP_ENV"] != "production":
                dev_reset_url = reset_url
            log_activity(user.id, "password_reset_request", "Requested a password reset", request.remote_addr)
        flash("If an active account matches that email, a reset link has been sent.", "info")
    return render_template("auth/forgot_password.html", form=form, dev_reset_url=dev_reset_url)


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
@limiter.limit("10 per hour")
def reset_password(token):
    reset = PasswordReset.query.filter_by(token_hash=hash_token(token)).first()
    if reset is None or reset.used_at or reset.expires_at <= utcnow():
        flash("This password reset link is invalid or has expired.", "danger")
        return redirect(url_for("auth.forgot_password"))
    form = ResetPasswordForm()
    if form.validate_on_submit():
        user = db.session.get(User, reset.user_id)
        if user is None or not user.is_active:
            flash("This account cannot reset its password.", "danger")
            return redirect(url_for("auth.forgot_password"))
        user.set_password(form.password.data)
        reset.used_at = utcnow()
        PasswordReset.query.filter_by(user_id=user.id, used_at=None).update({"used_at": utcnow()})
        db.session.commit()
        notify_user(user.id, "Password changed", "Your password was reset successfully.", "security", url_for("auth.profile"))
        log_activity(user.id, "password_reset", "Reset account password", request.remote_addr)
        logout_user()
        session.clear()
        flash("Your password has been reset. Sign in with your new password.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html", form=form)


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    form = ProfileForm(obj=current_user)
    password_form = PasswordChangeForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        existing = User.query.filter(User.email == email, User.id != current_user.id).first()
        if existing:
            form.email.errors.append("That email is already in use.")
        elif email != current_user.email:
            if not form.current_password.data or not current_user.check_password(form.current_password.data):
                form.current_password.errors.append("Enter your current password to change your email.")
            else:
                current_user.email = email
                current_user.full_name = form.full_name.data.strip()
                db.session.commit()
                notify_user(current_user.id, "Profile updated", "Your email address was changed.", "security", url_for("auth.profile"))
                flash("Your profile has been updated.", "success")
                return redirect(url_for("auth.profile"))
        else:
            current_user.full_name = form.full_name.data.strip()
            db.session.commit()
            flash("Your profile has been updated.", "success")
            return redirect(url_for("auth.profile"))
    return render_template("auth/profile.html", form=form, password_form=password_form)


@bp.post("/profile/password")
@login_required
def change_password():
    form = PasswordChangeForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            flash("Your current password is incorrect.", "danger")
        else:
            current_user.set_password(form.new_password.data)
            db.session.commit()
            notify_user(current_user.id, "Password changed", "Your account password was changed.", "security", url_for("auth.profile"))
            log_activity(current_user.id, "password_change", "Changed account password", request.remote_addr)
            flash("Your password has been changed.", "success")
    else:
        flash("Check the password fields and try again.", "danger")
    return redirect(url_for("auth.profile"))


@bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    form = SettingsForm(obj=current_user)
    if form.validate_on_submit():
        current_user.theme = form.theme.data
        current_user.email_notifications = form.email_notifications.data
        db.session.commit()
        flash("Your preferences have been saved.", "success")
        return redirect(url_for("auth.settings"))
    return render_template("auth/settings.html", form=form)


@bp.route("/notifications")
@login_required
def notifications():
    process_expired_shares(current_user.id)
    items = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).limit(100).all()
    return render_template("auth/notifications.html", notifications=items)


@bp.post("/notifications/read-all")
@login_required
def mark_notifications_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    flash("All notifications marked as read.", "success")
    return redirect(url_for("auth.notifications"))
