import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


class Config:
    APP_NAME = "FileShare"
    SECRET_KEY = os.environ.get("SECRET_KEY", "development-only-change-this-key")
    APP_ENV = os.environ.get("APP_ENV", "development")

    database_url = os.environ.get(
        "DATABASE_URL",
        "mysql+pymysql://fileshare:fileshare@127.0.0.1:3306/fileshare?charset=utf8mb4",
    )
    if database_url.startswith("mysql://"):
        database_url = database_url.replace("mysql://", "mysql+pymysql://", 1)
    SQLALCHEMY_DATABASE_URI = database_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", str(BASE_DIR / "instance" / "uploads"))
    MAX_FILE_SIZE = int(os.environ.get("MAX_FILE_SIZE_MB", "50")) * 1024 * 1024
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH_MB", "500")) * 1024 * 1024
    MAX_FILES_PER_UPLOAD = int(os.environ.get("MAX_FILES_PER_UPLOAD", "20"))
    DEFAULT_STORAGE_QUOTA = int(os.environ.get("DEFAULT_STORAGE_QUOTA_MB", "1024")) * 1024 * 1024

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = APP_ENV == "production"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = APP_ENV == "production"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 12

    WTF_CSRF_ENABLED = True
    RATELIMIT_ENABLED = True
    RATELIMIT_DEFAULT = "120 per minute; 2000 per day"
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    MAIL_SERVER = os.environ.get("MAIL_SERVER")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER", "no-reply@localhost")
    MAIL_SUPPRESS_SEND = os.environ.get("MAIL_SUPPRESS_SEND", "false").lower() == "true"

    PASSWORD_RESET_MINUTES = 30
    trusted_hosts = [host.strip() for host in os.environ.get("TRUSTED_HOSTS", "").split(",") if host.strip()]
    for provider_host in (os.environ.get("RENDER_EXTERNAL_HOSTNAME"), os.environ.get("RAILWAY_PUBLIC_DOMAIN")):
        if provider_host:
            trusted_hosts.append(provider_host)
    TRUSTED_HOSTS = list(dict.fromkeys(trusted_hosts))


class TestingConfig(Config):
    TESTING = True
    APP_ENV = "testing"
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    UPLOAD_FOLDER = str(BASE_DIR / "instance" / "test-uploads")
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    SESSION_COOKIE_SECURE = False
    REMEMBER_COOKIE_SECURE = False
    MAIL_SUPPRESS_SEND = True
    DEFAULT_STORAGE_QUOTA = 20 * 1024 * 1024


class ProductionConfig(Config):
    APP_ENV = "production"
