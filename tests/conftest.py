import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from pymongo import MongoClient
from pymongo.errors import PyMongoError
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
    if not os.getenv("MRH_INTEGRATION"):
        pytest.skip(
            "Set MRH_INTEGRATION=1 to launch an isolated real MongoDB replica set."
        )
    mongo_bin = (
        os.getenv("MONGOD_BIN")
        or shutil.which("mongod")
        or next(iter(Path(".private/test-binaries").glob("**/mongod.exe")), None)
    )
    assert mongo_bin, "Install mongod or configure MONGOD_BIN."
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    root = tmp_path_factory.mktemp("mrh-services")
    dbpath = root / "db"
    dbpath.mkdir()
    logfile = (root / "mongod.log").open("wb")
    proc = subprocess.Popen(
        [
            str(mongo_bin),
            "--dbpath",
            str(dbpath),
            "--port",
            str(port),
            "--replSet",
            "testset",
            "--bind_ip",
            "127.0.0.1",
            "--oplogSize",
            "64",
            "--wiredTigerCacheSizeGB",
            "0.25",
        ],
        stdout=logfile,
        stderr=subprocess.STDOUT,
    )
    direct = MongoClient(
        f"mongodb://127.0.0.1:{port}/?directConnection=true",
        serverSelectionTimeoutMS=1000,
    )
    patch = pytest.MonkeyPatch()
    try:
        for _ in range(45):
            if proc.poll() is not None:
                raise RuntimeError(
                    (root / "mongod.log").read_text(errors="replace")[-2200:]
                )
            try:
                direct.admin.command("ping")
                break
            except PyMongoError:
                time.sleep(0.25)
        direct.admin.command(
            "replSetInitiate",
            {"_id": "testset", "members": [{"_id": 0, "host": f"127.0.0.1:{port}"}]},
        )
        for _ in range(90):
            if direct.admin.command("hello").get("isWritablePrimary"):
                break
            time.sleep(0.3)
        for k, v in {
            "MONGO_URI": f"mongodb://127.0.0.1:{port}/?replicaSet=testset",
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
    finally:
        direct.close()
        proc.terminate()
        proc.wait(timeout=30)
        logfile.close()
        patch.undo()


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


