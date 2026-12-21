import os

from .settings import Site
from .store import CATALOG, db, now


def migrate():
    # Materialize collections normally created lazily on the first user operation.
    existing = set(db.list_collection_names())
    for name in ("audit", "ai_events", "chats", "health", "meters", "refunds", "usage"):
        if name not in existing:
            db.create_collection(name)
    db.roles.update_one(
        {"_id": "super_admin"},
        {"$setOnInsert": {"scope": "owner administration"}},
        upsert=True,
    )
    for email in os.getenv("ADMIN_EMAILS", "").split(","):
        if email.strip():
            db.admin_users.update_one(
                {"_id": email.strip().casefold()},
                {
                    "$setOnInsert": {
                        "role": "super_admin",
                        "enabled": True,
                        "created": now(),
                    }
                },
                upsert=True,
            )
    db.settings.update_one(
        {"_id": "site"}, {"$setOnInsert": Site().model_dump()}, upsert=True
    )
    for key, value in Site().model_dump().items():
        db.settings.update_one(
            {"_id": "site", key: {"$exists": False}}, {"$set": {key: value}}
        )
    db.settings.update_one(
        {"_id": "site", "$or": [{"free.daily": {"$ne": 10}}, {"free.files": {"$ne": 5}}]},
        {"$set": {"free.daily": 10, "free.files": 5}, "$inc": {"revision": 1}},
    )
    for slug in CATALOG:
        db.tools.update_one(
            {"_id": slug},
            {"$setOnInsert": {"enabled": True, "timeout": 180}},
            upsert=True,
        )
    db.users.create_index("email", unique=True)
    db.orders.create_index("utr", unique=True, sparse=True)
    for collection in ("sessions", "tokens", "rates"):
        db[collection].create_index("expires", expireAfterSeconds=0)
    for collection in ("orders", "jobs", "tickets", "workflows"):
        db[collection].create_index([("owner", 1), ("created", -1)])
    db.jobs.create_index([("state", 1), ("created", 1)])
    db.outbox.create_index([("state", 1), ("next", 1)])
    db.migrations.update_one(
        {"_id": 1},
        {
            "$setOnInsert": {
                "applied": now(),
                "name": "initial catalog, policies, accounting and private records",
            }
        },
        upsert=True,
    )
    schemas = {
        "users": (
            {
                "email": "string",
                "hash": "string",
                "name": "string",
                "verified": "bool",
                "created": "date",
            },
            "email hash name verified created",
        ),
        "jobs": (
            {
                "owner": "string",
                "state": "string",
                "tool": "string",
                "created": "date",
                "input_bytes": ["int", "long"],
            },
            "owner state tool created input_bytes",
        ),
        "orders": (
            {
                "owner": "string",
                "status": "string",
                "payable": ["int", "long"],
                "currency": "string",
                "created": "date",
            },
            "owner status payable currency created",
        ),
        "workflows": (
            {"owner": "string", "nodes": "array", "name": "string"},
            "owner nodes name",
        ),
        "subscriptions": (
            {"owner": "string", "plan": "string", "start": "date", "end": "date"},
            "owner plan start end",
        ),
        "tickets": (
            {
                "owner": "string",
                "status": "string",
                "created": "date",
                "description": "string",
            },
            "owner status created description",
        ),
        "tools": ({"enabled": "bool", "timeout": "int"}, "enabled timeout"),
    }
    existing = set(db.list_collection_names())
    for name, (types, required) in schemas.items():
        schema = {
            "$jsonSchema": {
                "bsonType": "object",
                "required": required.split(),
                "properties": {
                    key: {"bsonType": value} for key, value in types.items()
                },
            }
        }
        if name in existing:
            db.command("collMod", name, validator=schema, validationLevel="strict")
        else:
            db.create_collection(name, validator=schema)
    db.migrations.update_one(
        {"_id": 2},
        {"$setOnInsert": {"applied": now(), "name": "document schema validation"}},
        upsert=True,
    )


if __name__ == "__main__":
    migrate()
