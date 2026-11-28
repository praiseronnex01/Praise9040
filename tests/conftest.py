import shutil
from types import SimpleNamespace

import pytest

from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.models import User


@pytest.fixture()
def app(tmp_path):
    application = create_app(TestingConfig)
    application.config.update(UPLOAD_FOLDER=str(tmp_path / "uploads"))
    with application.app_context():
        db.create_all()
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()
    shutil.rmtree(application.config["UPLOAD_FOLDER"], ignore_errors=True)


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def owner(app):
    with app.app_context():
        user = User(full_name="File Owner", email="owner@example.com")
        user.set_password("OwnerPass123!")
        db.session.add(user)
        db.session.commit()
        return SimpleNamespace(id=user.id, email=user.email, full_name=user.full_name)


@pytest.fixture()
def recipient(app):
    with app.app_context():
        user = User(full_name="File Recipient", email="recipient@example.com")
        user.set_password("RecipientPass123!")
        db.session.add(user)
        db.session.commit()
        return SimpleNamespace(id=user.id, email=user.email, full_name=user.full_name)


@pytest.fixture()
def admin(app):
    with app.app_context():
        user = User(full_name="System Admin", email="admin@example.com", role="admin")
        user.set_password("AdminPass123!")
        db.session.add(user)
        db.session.commit()
        return SimpleNamespace(id=user.id, email=user.email, full_name=user.full_name)


def login(client, email, password):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=True)
