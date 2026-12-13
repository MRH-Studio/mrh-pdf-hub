import hashlib
import json
import os
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import HTTPException
from pymongo import MongoClient
from redis import Redis

BASE = Path(__file__).resolve().parent.parent
WEB = BASE / "web"
ROOT = Path(os.getenv("DATA_ROOT", BASE / ".private")).resolve()
CATALOG = {t["slug"]: t for t in json.loads((WEB / "catalog.json").read_text("utf-8"))}
ORIGIN = os.getenv("PUBLIC_ORIGIN", "http://127.0.0.1:8000").rstrip("/")
mongo = MongoClient(
    os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017/?replicaSet=rs0"),
    connect=False,
    tz_aware=True,
    serverSelectionTimeoutMS=2500,
)
db = mongo["mrh_pdf_hub"]
queue = Redis.from_url(
    os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"),
    socket_connect_timeout=3,
    socket_timeout=4,
)


def now():
    return datetime.now(UTC)


def uid():
    return secrets.token_hex(16)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def private_path(relative):
    path = (ROOT / relative).resolve()
    if path == ROOT or not path.is_relative_to(ROOT):
        raise ValueError("Invalid storage path")
    return path


def check(condition, message, status=400):
    if not condition:
        raise HTTPException(status, message)


def transaction(fn):
    with mongo.start_session() as session:
        return session.with_transaction(fn)


def audit(action, actor, details=None, session=None):
    db.audit.insert_one(
        {
            "_id": uid(),
            "action": action,
            "actor": actor,
            "details": details or {},
            "at": now(),
        },
        session=session,
    )


def config():
    row = db.settings.find_one({"_id": "site"})
    check(row, "Setup required. Run the database migration.", 503)
    return row


def active_plan(user):
    return (
        user.get("plan", "free")
        if user and user.get("expires", now() - timedelta(seconds=1)) > now()
        else "free"
    )


def tier(user):
    return (
        "guest" if not user else ("free" if active_plan(user) == "free" else "premium")
    )


def clean(row, fields):
    return {k: row[k] for k in fields.split() if k in row}
