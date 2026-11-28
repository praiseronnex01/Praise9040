import hashlib
import smtplib
import ssl
from email.message import EmailMessage
from functools import wraps

from flask import current_app, flash, redirect, url_for
from flask_login import current_user

from .extensions import db
from .models import Activity, Notification


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash("Administrator access is required.", "danger")
            return redirect(url_for("main.dashboard"))
        return view(*args, **kwargs)

    return wrapped


def log_activity(user_id, action, detail, ip_address=None, commit=True):
    db.session.add(Activity(user_id=user_id, action=action, detail=detail, ip_address=ip_address))
    if commit:
        db.session.commit()


def notify_user(user_id, title, message, type="info", link=None, commit=True):
    db.session.add(Notification(user_id=user_id, title=title, message=message, type=type, link=link))
    if commit:
        db.session.commit()


def hash_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def send_reset_email(recipient, reset_url):
    if current_app.config.get("MAIL_SUPPRESS_SEND") or not current_app.config.get("MAIL_SERVER"):
        return False

    message = EmailMessage()
    message["Subject"] = f"{current_app.config['APP_NAME']} password reset"
    message["From"] = current_app.config["MAIL_DEFAULT_SENDER"]
    message["To"] = recipient
    message.set_content(
        "A password reset was requested for your FileShare account.\n\n"
        f"Use this link within {current_app.config['PASSWORD_RESET_MINUTES']} minutes:\n{reset_url}\n\n"
        "If you did not request this reset, you can ignore this email."
    )

    host = current_app.config["MAIL_SERVER"]
    port = current_app.config["MAIL_PORT"]
    context = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=15)
        if current_app.config["MAIL_USE_TLS"]:
            server.starttls(context=context)
    try:
        if current_app.config["MAIL_USERNAME"]:
            server.login(current_app.config["MAIL_USERNAME"], current_app.config["MAIL_PASSWORD"])
        server.send_message(message)
    finally:
        server.quit()
    return True
