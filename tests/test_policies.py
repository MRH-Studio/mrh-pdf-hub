import json

import pytest
from fastapi import HTTPException


def test_nvidia_retries_and_credential_failures(client, database, monkeypatch):
    import httpx

    from app import inference

    settings = {
        "ai_enabled": True,
        "ai_model": "test",
        "ai_tokens": 250,
        "ai_global_daily": 500,
    }
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    with pytest.raises(HTTPException, match="unavailable"):
        inference.infer("support", "fixture", "test", settings)
    attempts = []
    monkeypatch.setenv("NVIDIA_API_KEY", "test-fixture")

    def respond(*args, **kwargs):
        attempts.append(1)
        return httpx.Response(429)

    monkeypatch.setattr(inference.httpx, "post", respond)
    monkeypatch.setattr(inference.time, "sleep", lambda _: None)
    with pytest.raises(HTTPException, match="rate limit"):
        inference.infer("support", "fixture", "test", settings)
    assert len(attempts) == 3


def test_migrations_preserve_owner_changes(client, database):
    from app.migrate import migrate

    database.settings.update_one(
        {"_id": "site"}, {"$set": {"announcement": "Owner message"}}
    )
    migrate()
    assert (
        database.settings.find_one({"_id": "site"})["announcement"] == "Owner message"
    )
    assert database.migrations.count_documents({}) == 2
    database.settings.update_one({"_id": "site"}, {"$set": {"announcement": ""}})


def test_step_compatibility(client, user):
    r = client.post(
        "/api/workflows",
        json={
            "name": "Bad chain",
            "nodes": [{"tool": "page-numbers"}, {"tool": "merge-pdf"}],
        },
    )
    assert r.status_code == 400
    r = client.post(
        "/api/workflows",
        json={
            "name": "Working chain",
            "nodes": [{"tool": "merge-pdf"}, {"tool": "compress-pdf"}],
        },
    )
    assert r.status_code == 200
    assert client.get("/api/workflows").json()[0]["_id"] == r.json()["id"]


def test_edit_existing_text_and_structured_exports(pdf, tmp_path):
    from pypdf import PdfReader

    from app.engine import run
    from app.exports import structured_export

    edited = run(
        "edit-pdf",
        [pdf],
        {"mode": "replace text", "original": "alpha", "text": "updated"},
        tmp_path / "edit",
    )
    assert "First page updated" in PdfReader(edited).pages[0].extract_text()
    for kind in ("csv", "xlsx"):
        source = tmp_path / ("data-" + kind + ".json")
        source.write_text(json.dumps([{"Name": "Alex", "Note": "=1+1"}]))
        target = structured_export(source, kind)
        if kind == "csv":
            assert "'=1+1" in target.read_text("utf-8-sig")
        else:
            from openpyxl import load_workbook

            assert load_workbook(target).active["B2"].value == "'=1+1"


@pytest.mark.parametrize("mode", ["timeout","invalid","unavailable","endpoint"])
def test_provider_failure_modes(client,database,monkeypatch,mode):
    import httpx

    from app import inference
    cfg={"ai_enabled":True,"ai_model":"fixture","ai_tokens":200,"ai_global_daily":500}
    monkeypatch.setenv("NVIDIA_API_KEY","test-fixture")
    monkeypatch.setattr(inference.time,"sleep",lambda _:None)
    calls=[]
    def respond(*args,**kwargs):
        calls.append(1)
        if mode=="timeout": raise httpx.ReadTimeout("fixture timeout")
        return httpx.Response(503 if mode=="unavailable" else 200,json={})
    monkeypatch.setattr(inference.httpx,"post",respond)
    if mode=="endpoint": monkeypatch.setenv("NVIDIA_BASE_URL","https://example.invalid/v1")
    with pytest.raises(HTTPException) as err:
        inference.infer("support","fixture","question",cfg)
    assert err.value.status_code==(502 if mode=="invalid" else 503)
    assert len(calls)=={"timeout":3,"invalid":1,"unavailable":3,"endpoint":0}[mode]
