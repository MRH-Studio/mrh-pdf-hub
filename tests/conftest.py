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
    from datetime import timedelta
    from types import SimpleNamespace

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    from app import identity
    from app.store import now

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    issuer = "https://test-team.cloudflareaccess.com"
    monkeypatch.setenv("CF_ACCESS_ISSUER", issuer)
    monkeypatch.setenv("CF_ACCESS_AUDIENCE", "app-fixture")
    monkeypatch.setenv("ADMIN_EMAILS", "owner@example.invalid")
    database.admin_users.update_one(
        {"_id": "owner@example.invalid"},
        {"$set": {"enabled": True, "role": "super_admin"}},
        upsert=True,
    )
    monkeypatch.setattr(
        identity,
        "jwks",
        lambda _: SimpleNamespace(
            get_signing_key_from_jwt=lambda _: SimpleNamespace(key=key.public_key())
        ),
    )

    def header(email="owner@example.invalid", aud="app-fixture", expires=600, token_issuer=None):
        return {
            "Cf-Access-Jwt-Assertion": jwt.encode(
                {
                    "email": email,
                    "aud": aud,
                    "iss": token_issuer or issuer,
                    "sub": "subject",
                    "iat": now(),
                    "exp": now() + timedelta(seconds=expires),
                },
                key,
                algorithm="RS256",
            )
        }

    return header


