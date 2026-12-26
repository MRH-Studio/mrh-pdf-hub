import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from PIL import Image
from pypdf import PdfReader


def upload(client, tool, pdf, opts=None, count=1, headers=None):
    return client.post(
        "/api/jobs",
        headers=headers,
        data={"tool": tool, "options": json.dumps(opts or {})},
        files=[
            ("files", ("fixture.pdf", pdf.read_bytes(), "application/pdf"))
            for _ in range(count)
        ],
    )


def test_free_daily_jobs_and_files(client, database, user, pdf, monkeypatch):
    from datetime import UTC, datetime

    from app import jobs, operations, runner, worker

    moment = datetime(2026, 1, 1, 18, 29, tzinfo=UTC)
    monkeypatch.setattr(jobs, "now", lambda: moment)
    monkeypatch.setattr(operations, "now", lambda: moment)
    monkeypatch.setattr(worker, "dispatch", runner.execute)
    limits = client.get("/api/session").json()["limits"]
    assert (limits["daily"], limits["files"]) == (10, 5)
    assert upload(client, "merge-pdf", pdf, count=6).status_code == 413
    assert client.get("/api/dashboard").json()["today"] == 0
    for index in range(10):
        key = {"Idempotency-Key": f"merge-request-{index:04d}"}
        response = upload(client, "merge-pdf", pdf, count=5, headers=key)
        assert response.status_code == 202, response.text
        identifier = response.json()["id"]
        if index == 0:
            assert upload(client, "rotate-pdf", pdf).status_code == 429
        worker.process(identifier)
        download = client.get(f"/api/jobs/{identifier}/download")
        assert download.status_code == 200
        assert len(PdfReader(io.BytesIO(download.content)).pages) == 15
        if index == 9:
            retry = upload(client, "merge-pdf", pdf, count=5, headers=key)
            assert retry.status_code == 202 and retry.json()["id"] == identifier
        assert client.get("/api/dashboard").json()["today"] == index + 1
    assert upload(client, "rotate-pdf", pdf).status_code == 429
    assert database.jobs.count_documents({"owner": user["_id"]}) == 10
    moment += timedelta(minutes=1)  # Midnight in Asia/Kolkata.
    assert client.get("/api/dashboard").json()["today"] == 0
    single = upload(client, "rotate-pdf", pdf)
    assert single.status_code == 202
    worker.process(single.json()["id"])
    assert client.get("/api/dashboard").json()["today"] == 1


@pytest.mark.parametrize("length", [11, 12, 13, 14, 15, 16, 40, 256, 257])
def test_password_boundaries_and_activation(client, database, length, monkeypatch):
    from app.identity import unseal
    from app.store import uid

    email = uid() + "@example.invalid"
    monkeypatch.setenv("OWNER_EMAIL", "boundary-notifications@example.invalid")
    password = ("Aa9!" * 65)[:length]
    creds = {"email": email, "password": password}
    proposed = {"password": password, "confirm": password}
    signup = client.post("/api/auth/signup", json={**proposed, "name": "Reader", "email": email})
    if length < 12 or length > 256:
        assert signup.status_code == 422
        assert client.post("/api/auth/reset", json={**proposed, "token": "x"*32}).status_code == 422
        assert client.post("/api/account/password", json={**proposed, "current": password[:256]}).status_code == 422
        return
    assert signup.status_code == 200
    assert client.post("/api/auth/login", json=creds).status_code == 401
    assert client.post("/api/auth/resend-verification", json=creds).status_code == 200
    messages = list(database.outbox.find({"to": email}).sort("created", 1))
    assert len(messages) == 2
    token = unseal(messages[-1]["body"]).split("#token=")[1]
    assert client.post("/api/auth/verify", json={"token": token}).status_code == 200
    assert client.post("/api/auth/login", json=creds).status_code == 200
    assert client.get("/api/session").json()["tier"] == "free"
    assert client.post("/api/account/password", json={**proposed, "current": password}).status_code == 200
    assert client.post("/api/auth/forgot", json={"email": email, "reason": "Test recovery"}).status_code == 200
    message = database.outbox.find_one({"to": email, "subject": "Reset your MRH PDF Hub password"})
    token = unseal(message["body"]).split("#token=")[1]
    assert client.post("/api/auth/reset", json={**proposed, "token": token}).status_code == 200
    assert client.post("/api/auth/login", json=creds).status_code == 200


def test_persistent_brand_and_events(client, tmp_path, monkeypatch):
    from app import events, main

    monkeypatch.setattr(main, "ROOT", tmp_path)
    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("MRH_FILE_LOGS", "1")
    for section in ("Application", "Security", "Workers"):
        (tmp_path / "Logs" / section).mkdir(parents=True)
    branding = tmp_path / "Branding"
    branding.mkdir()
    logo = branding / "brand.png"
    Image.new("RGB", (12, 12), "blue").save(logo)
    assert client.get("/assets/brand.png").content == logo.read_bytes()
    assert client.get("/assets/favicon.png").headers["content-type"] == "image/png"
    assert client.get("/assets/unknown.png").status_code == 404
    assert client.post("/api/auth/logout", headers={"origin": "https://example.invalid"}).status_code == 403
    assert "Same-origin check denied 403" in (tmp_path / "Logs/Security/access.log").read_text()
    for stream, path in (("api", "Application/api"), ("worker", "Workers/documents"), ("housekeeping", "Workers/housekeeping")):
        events.event(stream, "Starting")
        assert "Starting" in (tmp_path / "Logs" / (path + ".log")).read_text()
    for stream in ("security", "api", "worker", "housekeeping"):
        logger = events._logger(stream)
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)
            handler.close()
    events._logger.cache_clear()


def png(color="green"):
    out = io.BytesIO()
    Image.new("RGB", (28, 28), color).save(out, "PNG")
    return ("proof.png", out.getvalue(), "image/png")


def test_owner_boundary(client, owner_auth, database, monkeypatch):
    import re

    from app.main import app

    for template, operations in app.openapi()["paths"].items():
        if template.startswith("/api/admin/"):
            path = re.sub(r"\{[^}]+\}", "fixture", template)
            for method in operations.keys() & {"get", "post", "put", "patch", "delete"}:
                assert client.request(method.upper(), path).status_code == 403, (method, template)
    for path in [
        "/admin",
        "/admin/login",
        "/api/admin/overview",
        "/api/admin/settings",
    ]:
        expected = 200 if path.startswith("/admin") else 403
        assert client.get(path).status_code == expected
        for h in (
            {"Cf-Access-Jwt-Assertion": "invalid"},
            {"Cookie": "mrh_session=forged"},
            {"Cf-Access-Authenticated-User-Email": "owner@example.invalid"},
        ):
            assert client.get(path, headers=h).status_code == expected
        assert client.get(path, headers=owner_auth()).status_code == 200

    import os
    email = os.environ["ADMIN_EMAILS"]
    def denied():
        assert client.get("/api/admin/overview", headers=owner_auth()).status_code == 403

    monkeypatch.setenv("ADMIN_EMAILS", "different@example.invalid")
    denied()
    monkeypatch.setenv("ADMIN_EMAILS", email)
    database.admin_users.update_one({"_id": email}, {"$set": {"enabled": False}})
    denied()
    database.admin_users.update_one({"_id": email}, {"$set": {"enabled": True}})
    for fields in ({"verified": False}, {"verified": True, "blocked": True},
                   {"blocked": False, "version": 1}):
        database.users.update_one({"email": email}, {"$set": fields})
        denied()
    assert (
        client.post(
            "/api/auth/logout", headers={"Origin": "https://another.invalid"}
        ).status_code
        == 403
    )


def test_pending_registration_uses_the_verified_registration(client, database):
    from app.identity import unseal
    from app.store import uid

    email = uid() + "@example.invalid"
    first = "first fixture password"
    second = "second fixture password"
    for password in (first, second):
        response = client.post("/api/auth/signup", json={"name":"Reader","email":email,"password":password,"confirm":password})
        assert response.status_code == 200
    messages = list(database.outbox.find({"to":email}).sort("created", 1))
    tokens = [unseal(message["body"]).split("#token=")[1] for message in messages]
    assert len(tokens) == 2
    assert client.post("/api/auth/verify", json={"token":tokens[0]}).status_code == 400
    assert client.post("/api/auth/verify", json={"token":tokens[1]}).status_code == 200
    assert client.post("/api/auth/login",json={"email":email,"password":first}).status_code == 401
    assert client.post("/api/auth/login",json={"email":email,"password":second}).status_code == 200


def test_settings_revision_rejects_stale_saves(client, owner_auth):
    path = "/api/admin/settings"
    auth = owner_auth()
    current = client.get(path, headers=auth).json()
    headers = {**auth, "If-Match": str(current["revision"])}
    assert client.put(path, headers=headers, json=current["settings"]).status_code == 200
    assert client.put(path, headers=headers, json=current["settings"]).status_code == 409
    saved = client.get(path, headers=auth).json()
    assert saved["revision"] == current["revision"] + 1
    assert saved["settings"] == current["settings"]
    qr = client.post("/api/admin/payment-qr", headers=headers, files={"image": png()})
    assert qr.status_code == 409
    assert client.get(path, headers=auth).json() == saved


def test_admin_record_pages_and_details(client, owner_auth):
    path = "/api/admin/records/tools"
    auth = owner_auth()
    legacy = client.get(path, headers=auth).json()
    assert isinstance(legacy, list)
    first = client.get(path, headers=auth, params={"page": 1, "size": 5, "summary": True}).json()
    second = client.get(path, headers=auth, params={"page": 2, "size": 5}).json()
    assert first["summary"]["Records"] == first["total"] == len(legacy)
    assert len(first["items"]) == len(second["items"]) == 5
    assert {r["_id"] for r in first["items"]}.isdisjoint(r["_id"] for r in second["items"])
    found = client.get(path, headers=auth, params={"page": 1, "q": "Merge PDF"}).json()
    assert "merge-pdf" in {r["_id"] for r in found["items"]}
    detail = client.get(path, headers=auth, params={"identifier": "merge-pdf"}).json()
    assert len(detail) == 1 and detail[0]["_id"] == "merge-pdf"


def test_owner_manages_write_only_inference_credential(client, database, owner_auth):
    from app.identity import unseal

    key = "fixture-inference-key"
    path = "/api/admin/nvidia-credential"
    assert client.put(path,json={"key":key}).status_code == 403
    try:
        assert client.put(path,headers=owner_auth(),json={"key":key}).status_code == 200
        settings = client.get("/api/admin/settings",headers=owner_auth())
        assert settings.json()["nvidia_key_configured"]
        ciphertext = database.settings.find_one({"_id":"site"})["nvidia_credential"]
        assert unseal(ciphertext) == key
        for response in (settings, client.get("/api/session"),client.get("/api/admin/records/audit",headers=owner_auth())):
            assert key not in response.text and ciphertext not in response.text
    finally:
        database.settings.update_one({"_id":"site"},{"$unset":{"nvidia_credential":""}})


def test_nested_tool_page_policy_and_retained_storage(client, database, user, pdf):
    from app.worker import process

    options = {"nodes":[{"tool":"rotate-pdf","options":{"angle":90}}]}
    configured = database.tools.find_one({"_id":"rotate-pdf"})
    try:
        database.tools.update_one({"_id":"rotate-pdf"},{"$set":{"pages":1}})
        result = upload(client,"automated-workflows",pdf,options)
        assert result.status_code == 202
        process(result.json()["id"])
        assert client.get("/api/jobs/"+result.json()["id"]).json()["state"] == "failed"
        assert client.get("/api/session").json()["trials"] == 2
    finally:
        database.tools.replace_one({"_id":"rotate-pdf"},configured)
    result = upload(client,"automated-workflows",pdf,options)
    assert result.status_code == 202
    process(result.json()["id"])
    job = database.jobs.find_one({"_id":result.json()["id"]})
    assert job["state"] == "done" and job["reserved_bytes"] == job["output_bytes"]


def test_entitlements(client, database, user):
    from fastapi import HTTPException

    from app.jobs import entitlement
    from app.store import CATALOG

    assert len(CATALOG) == 44 and sum(not i["premium"] for i in CATALOG.values()) == 14
    for slug, t in CATALOG.items():
        assert entitlement(slug, "premium")
        if not t["premium"]:
            assert entitlement(slug, "free") and entitlement(slug, "guest")
        elif slug != "automated-workflows":
            with pytest.raises(HTTPException):
                entitlement(slug, "free")
    assert client.get("/api/session").json()["trials"] == 2
    assert (
        client.post(
            "/api/help/chat", json={"consent": True, "question": "Account?"}
        ).status_code
        == 503
    )


def test_trial_reservations_and_outputs(client, database, user, pdf):
    from app.store import now, private_path
    from app.worker import cleanup, process

    slug = "automated-workflows"

    def start(opts):
        return upload(client, slug, pdf, {"nodes": opts})

    invalid = start([{"tool": "extract-pages", "options": {"pages": "87"}}])
    assert invalid.status_code == 202, invalid.text
    process(invalid.json()["id"])
    assert client.get("/api/session").json()["trials"] == 2
    failed = client.get("/api/jobs/" + invalid.json()["id"]).json()
    assert failed["state"] == "failed" and "Step 1" in failed["message"]
    nodes = [
        {"tool": "rotate-pdf", "options": {"angle": 90}},
        {"tool": "crop-pdf", "options": {"margin": 4}},
    ]
    assert upload(client, "crop-pdf", pdf).status_code == 403
    for _ in range(2):
        with ThreadPoolExecutor(2) as ex:
            results = list(ex.map(lambda _: start(nodes), range(2)))
        assert sorted(r.status_code for r in results) == [202, 429]
        ident = next(r.json()["id"] for r in results if r.status_code == 202)
        process(ident)
        row = database.jobs.find_one({"_id": ident})
        assert row["state"] == "done", row.get("message")
        assert (
            len(
                PdfReader(
                    io.BytesIO(client.get("/api/jobs/" + ident + "/download").content)
                ).pages
            )
            == 3
        )
    assert start(nodes).status_code == 403
    assert client.get("/api/session").json()["trials"] == 0
    database.jobs.update_one(
        {"_id": ident}, {"$set": {"expires": now() - timedelta(minutes=1)}}
    )
    assert client.get("/api/jobs/" + ident + "/download").status_code == 410
    cleanup()
    assert not private_path(row["base"]).exists()


def test_guest_limits_and_ownership(client, pdf, database):
    from app.worker import process

    assert client.get("/api/tickets").status_code == 401
    assert client.post("/api/help/chat", json={"question": "Help"}).status_code == 401
    assert client.get("/api/session").json()["limits"]["mb"] == 5
    ids = []
    for _ in range(2):
        r = upload(client, "merge-pdf", pdf, count=2)
        assert r.status_code == 202, r.text
        ids.append(r.json()["id"])
        process(ids[-1])
    assert upload(client, "rotate-pdf", pdf).status_code == 429
    client.cookies.clear()
    client.get("/api/session")
    assert client.get("/api/jobs/" + ids[0] + "/download").status_code == 404
    assert upload(client, "rotate-pdf", pdf).status_code == 429
    assert database.jobs.count_documents({"tier": "guest", "state": "done"}) >= 2


def test_payments(client, user, database, owner_auth):
    hdr = owner_auth()
    assert client.post("/api/orders", json={"plan": "monthly"}).status_code == 503
    assert (
        client.post(
            "/api/admin/payment-qr", headers=hdr, files={"image": png()}
        ).status_code
        == 200
    )
    cfg = client.get("/api/admin/settings", headers=hdr).json()["settings"]
    cfg.update(checkout_confirmed=True, upi_id="fixture@upi", recipient="MRH Test")
    cfg["monthly"]["discount"].update(enabled=True, kind="percent", value=10)
    assert client.put("/api/admin/settings", headers=hdr, json=cfg).status_code == 200

    def new():
        r = client.post("/api/orders", json={"plan": "monthly"})
        assert r.status_code == 201, r.text
        return "/api/orders/" + r.json()["id"]

    order = new()
    cfg["monthly"]["paise"] = 20000
    client.put("/api/admin/settings", headers=hdr, json=cfg)
    assert client.get("/api/plans").json()["plans"][1]["payable"] == 18000
    assert client.get(order).json()["payable"] == 8910
    assert client.post(order + "/proof", data={"utr": "REF12345678"}).status_code == 422
    assert (
        client.post(
            order + "/proof", data={"utr": "REF12345678"}, files={"screenshot": png()}
        ).status_code
        == 200
    )
    assert client.get("/api/session").json()["tier"] == "free"
    other = new()
    assert (
        client.post(
            other + "/proof", data={"utr": "REF12345678"}, files={"screenshot": png()}
        ).status_code
        == 409
    )
    rev = order.replace("/api/orders", "/api/admin/orders") + "/review"
    decision = {
        "action": "approve",
        "reason": "Matched bank entry",
        "bank_verified": True,
        "bank_amount_paise": 8910,
        "bank_utr": "REF12345678",
        "bank_recipient": "fixture@upi",
    }
    with ThreadPoolExecutor(2) as ex:
        replies = list(
            ex.map(lambda _: client.post(rev, headers=hdr, json=decision), range(2))
        )
    assert all(r.status_code == 200 for r in replies)
    assert database.subscriptions.count_documents({"owner": user["_id"]}) == 1
    assert client.get("/api/session").json()["plan"] == "monthly"
    assert len(PdfReader(io.BytesIO(client.get(order + "/receipt").content)).pages) == 1
    assert (
        client.post(
            other + "/proof", data={"utr": "REF98765432"}, files={"screenshot": png()}
        ).status_code
        == 200
    )
    assert (
        client.post(
            other.replace("/api/orders", "/api/admin/orders") + "/review",
            headers=hdr,
            json={"action": "reject", "reason": "No matching bank credit"},
        ).status_code
        == 200
    )
    assert client.get(other).json()["status"] == "Rejected"
    old_qr=client.get(order+"/qr").content
    old_expiry=database.users.find_one({"_id":user["_id"]})["expires"]
    assert client.post("/api/admin/payment-qr",headers=hdr,files={"image":png("blue")}).status_code==200
    assert client.post("/api/orders",json={"plan":"monthly"}).status_code==503
    assert client.get(order+"/qr").content==old_qr
    assert client.put("/api/admin/settings",headers=hdr,json=cfg).status_code==200
    renewal=new()
    assert client.get(renewal+"/qr").content!=old_qr
    assert client.post(renewal+"/proof",data={"utr":"RENEW123456"},files={"screenshot":png()}).status_code==200
    review_path=renewal.replace("/api/orders","/api/admin/orders")+"/review"
    payment={**decision,"bank_utr":"RENEW123456","bank_amount_paise":18000}
    assert client.post(review_path,headers=hdr,json={**payment,"bank_verified":False}).status_code==400
    assert client.post(review_path,headers=hdr,json=payment).status_code==200
    sub=database.subscriptions.find_one({"_id":renewal.rsplit("/",1)[-1]})
    assert sub["start"]==old_expiry and sub["end"]>old_expiry
    from app.store import now

    database.users.update_one(
        {"_id": user["_id"]}, {"$set": {"expires": now() - timedelta(seconds=1)}}
    )
    assert client.get("/api/session").json()["tier"] == "free"


def test_recovery_and_tickets(client, database, user):
    from app.identity import unseal

    assert (
        client.post(
            "/api/auth/forgot",
            json={"email": user["email"], "reason": "Lost passphrase"},
        ).status_code
        == 200
    )
    entry = database.outbox.find_one(
        {"to": user["email"], "subject": "Reset your MRH PDF Hub password"}
    )
    token = unseal(entry["body"]).split("#token=")[1]
    notice = database.outbox.find_one(
        {"subject": "MRH PDF Hub · Recovery requested", "to": "owner@example.invalid"}
    )
    assert user["email"] in unseal(notice["body"]) and token not in unseal(
        notice["body"]
    )
    assert "recovery" not in client.get("/api/dashboard").json()
    t = client.post(
        "/api/tickets",
        json={
            "category": "Other",
            "description": "Please review my problem",
            "include_chat": True,
        },
    )
    assert t.status_code == 200 and database.outbox.find_one(
        {"subject": "New support ticket"}
    )
    data = {
        "password": "a second passphrase",
        "confirm": "a second passphrase",
        "token": token,
    }
    assert client.post("/api/auth/reset", json=data).status_code == 200
    assert client.post("/api/auth/reset", json=data).status_code == 400
    assert client.get("/api/dashboard").status_code == 401


def test_tools_limits_and_batch(client, database, user, pdf, owner_auth):
    from app.store import now, private_path
    from app.worker import process

    with pytest.raises(ValueError):
        private_path("../escape")
    database.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"plan": "yearly", "expires": now() + timedelta(days=7)}},
    )
    r = upload(
        client,
        "batch-processing",
        pdf,
        {"operation": "rotate-pdf", "options": {"angle": 90}},
        2,
    )
    assert r.status_code == 202
    process(r.json()["id"])
    assert client.get("/api/jobs/" + r.json()["id"]).json()["name"] == "batch.zip"
    hdr = owner_auth()
    assert (
        client.put(
            "/api/admin/tools/rotate-pdf",
            headers=hdr,
            json={"enabled": False, "timeout": 90},
        ).status_code
        == 200
    )
    assert upload(client, "rotate-pdf", pdf).status_code == 503
    assert (
        upload(client, "batch-processing", pdf, {"operation": "rotate-pdf"}).status_code
        == 503
    )
    client.put(
        "/api/admin/tools/rotate-pdf",
        headers=hdr,
        json={"enabled": True, "timeout": 180},
    )
    cfg = client.get("/api/admin/settings", headers=hdr).json()["settings"]
    cfg["premium"]["pages"] = 1
    client.put("/api/admin/settings", headers=hdr, json=cfg)
    too_big = upload(client, "page-numbers", pdf)
    process(too_big.json()["id"])
    assert client.get("/api/jobs/" + too_big.json()["id"]).json()["state"] == "failed"


@pytest.mark.parametrize(
    "slug",
    [
        "ai-pdf-summarizer",
        "ai-pdf-translator",
        "ai-chat-with-pdf",
        "ai-data-extraction",
        "ai-smart-split",
        "ai-smart-redaction",
    ],
)
def test_nvidia_contract(slug, client, user, pdf, database, monkeypatch):
    import httpx

    from app import inference
    from app.store import now
    from app.worker import process

    database.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"plan": "yearly", "expires": now() + timedelta(days=2)}},
    )
    database.settings.update_one(
        {"_id": "site"},
        {
            "$set": {
                "ai_enabled": True,
                "ai_model": "fixture-model",
                "premium.pages": 500,
            }
        },
    )
    monkeypatch.setenv("NVIDIA_API_KEY", "fixture")

    def transport(url, headers, json, **kw):
        assert (
            url.startswith("https://integrate.api.nvidia.com/")
            and "First page alpha" in json["messages"][1]["content"]
        )
        answers = {
            "ai-smart-split": '{"sections":[{"start":2,"title":"Chapter two"}]}',
            "ai-smart-redaction": '{"matches":[{"page":1,"text":"alpha"}]}',
            "ai-data-extraction": '{"field":"alpha"}',
        }
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": answers.get(slug, "Page 1: alpha")}}
                ]
            },
        )

    monkeypatch.setattr(inference.httpx, "post", transport)
    r = upload(client, slug, pdf, {"consent": True, "question": "alpha"})
    assert r.status_code == 202, r.text
    process(r.json()["id"])
    assert client.get("/api/jobs/" + r.json()["id"]).json()["state"] == "done"
    output = client.get("/api/jobs/" + r.json()["id"] + "/download")
    assert output.status_code == 200
    if slug == "ai-data-extraction":
        assert output.json() == {"field": "alpha"}
    elif slug == "ai-smart-split":
        assert {"start": 2, "title": "Chapter two"} in output.json()["sections"]
    elif slug == "ai-smart-redaction":
        candidate = output.json()["candidates"][0]
        assert candidate["text"] == "alpha" and candidate["regions"][0]["page"] == 1
    else:
        assert "Source pages used:" in output.text and "Page 1: alpha" in output.text


def test_all_catalog_job_boundaries(client, user, database, pdf):
    """Exercise each tool's public submission, authorization, quota and retention paths."""
    from fastapi import HTTPException
    from fastapi.testclient import TestClient

    from app.engine import AI
    from app.jobs import entitlement
    from app.main import app
    from app.store import CATALOG, now, private_path
    from app.worker import cleanup

    site = database.settings.find_one({"_id": "site"})
    database.settings.update_one(
        {"_id": "site"},
        {"$set": {"ai_enabled": True, "ai_model": "fixture", "premium.concurrent": 1}},
    )
    database.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"plan": "monthly", "expires": now() + timedelta(days=2)}},
    )
    ids = []
    try:
        with TestClient(app, headers={"X-MRH-Request": "1"}) as other:
            other.get("/api/session")
            for slug in CATALOG:
                for tier in ("guest", "free"):
                    allowed = not CATALOG[slug]["premium"] or (
                        slug == "automated-workflows" and tier == "free"
                    )
                    if allowed:
                        assert entitlement(slug, tier)["_id"] == slug
                    else:
                        with pytest.raises(HTTPException) as rejected:
                            entitlement(slug, tier)
                        assert rejected.value.status_code == 403
                options = {"consent": True} if slug in AI else {}
                if slug == "automated-workflows":
                    options = {"nodes": [{"tool": "rotate-pdf"}]}
                if slug == "batch-processing":
                    options = {"operation": "rotate-pdf"}
                count = 2 if slug in {"merge-pdf", "compare-pdf"} else 1
                bad = client.post(
                    "/api/jobs",
                    data={"tool": slug, "options": "[]"},
                    files={"files": ("test.pdf", pdf.read_bytes())},
                )
                assert bad.status_code == 400, slug
                reply = upload(client, slug, pdf, options, count)
                assert reply.status_code == 202, (slug, reply.text)
                identifier = reply.json()["id"]
                path = "/api/jobs/" + identifier
                ids.append(identifier)
                assert upload(client, slug, pdf, options, count).status_code == 429, (
                    slug
                )
                assert other.get(path + "/download").status_code == 404, slug
                assert client.get(path).json()["state"] == "queued"
                assert client.post(path + "/cancel").status_code == 200
                assert client.get(path + "/download").status_code == 410
            database.jobs.update_many(
                {"_id": {"$in": ids}},
                {"$set": {"expires": now() - timedelta(seconds=1)}},
            )
            cleanup()
            for job in database.jobs.find({"_id": {"$in": ids}}):
                assert job["cleaned"] and not private_path(job["base"]).exists(), job[
                    "tool"
                ]
    finally:
        database.settings.replace_one({"_id": "site"}, site)


def test_live_owner_controls(client, database, user, owner_auth, pdf):
    from app.worker import queue_cycle

    auth = owner_auth()
    path = "/api/admin/settings"
    old = database.settings.find_one({"_id": "site"})
    cfg = client.get(path, headers=auth).json()["settings"]
    try:
        expected = {
            "guest": (2, 5, 20, 1),
            "free": (10, 20, 200, 1),
            "premium": (100, 30, 500, 3),
        }
        for group, limits in expected.items():
            assert (
                tuple(cfg[group][key] for key in ("daily", "mb", "pages", "concurrent"))
                == limits
            )
        assert set(queue_cycle(cfg["queue_weights"])) == set(expected)
        cfg["queue_weights"] = {"guest": 2, "free": 3, "premium": 5}
        cfg["maintenance"] = True
        cfg["yearly"]["paise"] = 123400
        cfg["yearly"]["discount"].update(enabled=True, kind="paise", value=123)
        assert client.put(path, headers=auth, json=cfg).status_code == 200
        assert upload(client, "rotate-pdf", pdf).status_code == 503
        assert client.get("/api/plans").json()["plans"][2]["payable"] == 123277
        assert (
            client.get(path, headers=auth).json()["settings"]["queue_weights"]
            == cfg["queue_weights"]
        )
        cfg["maintenance"] = False
        assert client.put(path, headers=auth, json=cfg).status_code == 200
        ticket = client.post(
            "/api/tickets",
            json={"category": "Other", "description": "Please review my document job"},
        ).json()["id"]
        assert (
            client.post(
                "/api/admin/tickets/" + ticket + "/reply",
                headers=auth,
                json={
                    "text": "Checking this issue",
                    "status": "In Progress",
                    "priority": "High",
                },
            ).status_code
            == 200
        )
        assert client.get("/api/tickets").json()[0]["priority"] == "High"
        assert (
            client.post(
                "/api/tickets/" + ticket + "/reply",
                json={"text": "Thank you for checking"},
            ).status_code
            == 200
        )
        assert database.outbox.find_one(
            {"to": "owner@example.invalid", "subject": "Support ticket updated"}
        )
        account = "/api/admin/users/" + user["_id"]
        previous = None
        for action in ("grant", "extend", "revoke", "reset_trials", "block", "unblock"):
            assert (
                client.post(
                    account,
                    headers=auth,
                    json={
                        "action": action,
                        "reason": "Owner control verification",
                        "days": 2,
                    },
                ).status_code
                == 200
            )
            if action in ("grant", "extend"):
                assert client.get("/api/session").json()["tier"] == "premium"
                current = database.users.find_one({"_id": user["_id"]})["expires"]
                if action == "extend":
                    assert previous is not None and current > previous
                previous = current
            if action == "revoke":
                assert client.get("/api/session").json()["tier"] == "free"
            if action == "block":
                assert client.get("/api/dashboard").status_code == 401
        for kind in (
            "guest",
            "smtp",
            "recovery",
            "audit",
            "tickets",
            "ai",
            "users",
            "tools",
            "subscriptions",
            "payments",
        ):
            assert (
                client.get("/api/admin/records/" + kind, headers=auth).status_code
                == 200
            )
        assert (
            "RAM (%)"
            in client.get("/api/admin/overview", headers=auth).json()["metrics"]
        )
    finally:
        database.settings.replace_one({"_id": "site"}, old)


def test_concurrent_free_slot_and_size_limit(client, user, pdf, database):
    from app.store import now

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda _: upload(client, "rotate-pdf", pdf), range(3)))
    assert sorted(r.status_code for r in results) == [202, 429, 429]
    accepted = next(r for r in results if r.status_code == 202)
    client.post("/api/jobs/" + accepted.json()["id"] + "/cancel")
    old = database.settings.find_one({"_id": "site"})["free"]["mb"]
    try:
        database.settings.update_one({"_id": "site"}, {"$set": {"free.mb": 1}})
        large = client.post(
            "/api/jobs",
            data={"tool": "rotate-pdf"},
            files={"files": ("fixture.pdf", bytes(1_000_001))},
        )
        assert large.status_code == 413
        assert (
            database.jobs.count_documents(
                {"owner": user["_id"], "created": {"$lte": now()}}
            )
            == 1
        )
    finally:
        database.settings.update_one({"_id": "site"}, {"$set": {"free.mb": old}})
