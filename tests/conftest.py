import os

import pytest
from cryptography.fernet import Fernet
from reportlab.pdfgen.canvas import Canvas


@pytest.fixture
def pdf(tmp_path):
    p = tmp_path / "sample.pdf"
    c = Canvas(str(p), pagesize=(360, 480))
    for text in ("First page alpha", "Second page beta", "Third page gamma"):
        c.setFont("Helvetica", 22)
        c.drawString(32, 400, text)
        c.showPage()
    c.save()
    return p


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    from deploy.atlas_sandbox import sandbox

    if not os.getenv("MRH_INTEGRATION"):
        pytest.skip("Set MRH_INTEGRATION=1 and ATLAS_TEST_URI for isolated Atlas testing.")
    root = tmp_path_factory.mktemp("mrh-services")
    with sandbox("suite") as (uri, _), pytest.MonkeyPatch.context() as patch:
        for k, v in {
            "MONGO_URI": uri,
            "DATA_ROOT": str(root / "data"),
            "DATA_KEY": Fernet.generate_key().decode(),
            "SMTP_USER": "test@example.invalid",
            "SMTP_PASSWORD": "fixture",
            "OWNER_EMAIL": "owner@example.invalid",
            "PUBLIC_ORIGIN": "http://testserver",
            "REDIS_URL": os.getenv("MRH_TEST_REDIS_URL", "redis://127.0.0.1:1/0"),
        }.items():
            patch.setenv(k, v)
        # Application modules are imported after the test-only service configuration is set.
        from app.migrate import migrate
        from app.store import db

        migrate()
        yield db


@pytest.fixture
def client(database):
    import secrets

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(
        app,
        headers={"X-MRH-Request": "1"},
        client=("test-" + secrets.token_hex(8), 50000),
    ) as session:
        yield session


@pytest.fixture
def user(client, database):
    from app.identity import unseal
    from app.store import uid

    email = uid() + "@example.invalid"
    secret = "example fixture passphrase"
    data = {
        "name": "Test Reader",
        "email": email,
        "password": secret,
        "confirm": secret,
    }
    assert client.post("/api/auth/signup", json=data).status_code == 200
    token = unseal(database.outbox.find_one({"to": email})["body"]).split("#token=")[1]
    assert client.post("/api/auth/verify", json={"token": token}).status_code == 200
    assert client.post("/api/auth/verify", json={"token": token}).status_code == 400
    assert (
        client.post(
            "/api/auth/login", json={"email": email, "password": secret}
        ).status_code
        == 200
    )
    return database.users.find_one({"email": email})


@pytest.fixture
def owner_auth(monkeypatch, database):
    from fastapi import Response

    from app.identity import issue
    from app.store import now, uid

    email = uid() + "@example.invalid"
    monkeypatch.setenv("ADMIN_EMAILS", email)
    owner = {"_id": uid(), "email": email, "verified": True, "name": "Owner",
             "hash": "disabled fixture", "created": now()}
    database.users.insert_one(owner)
    database.admin_users.insert_one({"_id": email, "enabled": True, "role": "super_admin"})
    response = Response()
    issue(response, owner)
    cookie = response.headers["set-cookie"].split(";", 1)[0]
    return lambda: {"Cookie": cookie}
