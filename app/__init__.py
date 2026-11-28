import getpass
from pathlib import Path

import click
from dotenv import load_dotenv
from flask import Flask, current_app, flash, redirect, render_template, request, url_for
from flask_login import LoginManager, current_user, logout_user
from werkzeug.exceptions import RequestEntityTooLarge

from .config import BASE_DIR, Config, ProductionConfig
from .extensions import csrf, db, limiter, login_manager
from .models import Notification, User
from .blueprints import admin, auth, files, main, sharing
from .security import log_activity


def create_app(config_object=None):
    load_dotenv(BASE_DIR / ".env")
    if config_object is None:
        import os

        config_object = ProductionConfig if os.environ.get("APP_ENV") == "production" else Config

    app = Flask(__name__, instance_path=str(BASE_DIR / "instance"))
    app.config.from_object(config_object)
    if app.config.get("APP_ENV") == "production":
        if app.config.get("SECRET_KEY") == "development-only-change-this-key":
            raise RuntimeError("Set a strong SECRET_KEY before starting in production.")
        if not app.config.get("TRUSTED_HOSTS"):
            raise RuntimeError("Set TRUSTED_HOSTS before starting in production.")

    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Sign in to continue."
    login_manager.login_message_category = "info"
    login_manager.session_protection = "strong"
    csrf.init_app(app)
    limiter.init_app(app)

    app.register_blueprint(main.bp)
    app.register_blueprint(auth.bp)
    app.register_blueprint(files.bp)
    app.register_blueprint(sharing.bp)
    app.register_blueprint(admin.bp)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    @app.before_request
    def enforce_active_account():
        if current_user.is_authenticated and not current_user.is_active:
            logout_user()
            flash("Your account has been suspended.", "danger")
            return redirect(url_for("auth.login"))

    @app.context_processor
    def inject_globals():
        unread = 0
        if current_user.is_authenticated:
            unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
        return {"app_name": app.config["APP_NAME"], "unread_notifications": unread}

    @app.template_filter("filesize")
    def filesize(value):
        value = float(value or 0)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if value < 1024 or unit == "TB":
                return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
            value /= 1024

    @app.template_filter("datetime")
    def format_datetime(value):
        return value.strftime("%b %d, %Y · %I:%M %p") if value else ""

    @app.template_filter("date")
    def format_date(value):
        return value.strftime("%b %d, %Y") if value else ""

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; media-src 'self' blob:; font-src 'self'; "
            "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
            "frame-ancestors 'none'"
        )
        if request.endpoint not in {"static"}:
            response.headers["Cache-Control"] = "no-store"
        if app.config["APP_ENV"] == "production" and request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.endpoint in {"files.preview_file", "sharing.public_preview"} and response.mimetype in {
            "application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp",
            "video/mp4", "video/webm", "video/quicktime", "audio/mpeg", "audio/wav",
        }:
            response.headers["Content-Security-Policy"] += "; sandbox"
        return response

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("error.html", code=403, title="Access denied", message="You do not have permission to access this resource."), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("error.html", code=404, title="Page not found", message="The page or file you requested could not be found."), 404

    @app.errorhandler(410)
    def gone(error):
        return render_template("error.html", code=410, title="Link unavailable", message="This sharing link has expired or been revoked."), 410

    @app.errorhandler(RequestEntityTooLarge)
    def upload_too_large(error):
        flash("The upload is too large. Check the per-file and total upload limits.", "danger")
        return redirect(request.url)

    @app.errorhandler(429)
    def rate_limited(error):
        flash("Too many requests. Please wait a moment and try again.", "warning")
        return render_template("error.html", code=429, title="Slow down", message="Too many requests were made from this connection."), 429

    @app.cli.command("init-db")
    def init_db():
        db.create_all()
        click.echo("Database tables created.")

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--full-name", default="Administrator")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin(email, full_name, password):
        email = email.strip().lower()
        if len(password) < 8:
            raise click.ClickException("The password must contain at least 8 characters.")
        if User.query.filter_by(email=email).first():
            raise click.ClickException("An account with that email already exists.")
        user = User(full_name=full_name.strip(), email=email, role="admin", storage_quota_bytes=app.config["DEFAULT_STORAGE_QUOTA"])
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Administrator account created for {email}.")

    @app.cli.command("ensure-admin")
    def ensure_admin():
        import os

        email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        password = os.environ.get("ADMIN_PASSWORD", "")
        full_name = os.environ.get("ADMIN_FULL_NAME", "Administrator").strip() or "Administrator"
        if not email and not password:
            return
        if not email or not password:
            raise click.ClickException("Set both ADMIN_EMAIL and ADMIN_PASSWORD.")
        if len(password) < 8:
            raise click.ClickException("The password must contain at least 8 characters.")
        user = User.query.filter_by(email=email).first()
        if user is None:
            user = User(full_name=full_name, email=email, role="admin", storage_quota_bytes=app.config["DEFAULT_STORAGE_QUOTA"])
            user.set_password(password)
            db.session.add(user)
        else:
            user.role = "admin"
        db.session.commit()
        click.echo(f"Administrator account ready for {email}.")

    return app
