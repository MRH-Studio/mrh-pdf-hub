import csv
import io
import os
import shutil
from datetime import timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import psutil
from fastapi import APIRouter, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import Field

from .identity import admin, limit, mail, principal, user_required
from .inference import infer
from .jobs import public_job
from .settings import Model, QueueWeights, Site
from .store import (
    CATALOG,
    ROOT,
    active_plan,
    audit,
    check,
    clean,
    config,
    db,
    now,
    private_path,
    tier,
    transaction,
    uid,
)

router = APIRouter(prefix="/api")


def rows(collection, filter=None, fields=None, sort="created"):
    return list(db[collection].find(filter or {}, fields).sort(sort, -1).limit(125))


@router.get("/session")
def session(request: Request, response: Response):
    _, user = principal(request, response)
    cfg = config()
    group = tier(user)
    trial = (
        max(
            0,
            user.get("trial_limit", cfg["trials"])
            - user.get("trials_used", 0)
            - user.get("trials_held", 0),
        )
        if user
        else 0
    )
    return {
        "user": clean(user, "_id name email activated expires") if user else None,
        "tier": group,
        "plan": active_plan(user),
        "limits": cfg[group],
        "trials": trial,
        "announcement": cfg["announcement"],
        "maintenance": cfg["maintenance"],
        "maintenance_message": cfg["maintenance_message"],
    }


@router.get("/dashboard")
def dashboard(request: Request):
    user = user_required(request)
    owner = user["_id"]
    date = now().astimezone(ZoneInfo(config()["reset_timezone"])).date().isoformat()
    return {
        "jobs": [public_job(j) for j in rows("jobs", {"owner": owner})],
        "orders": [
            clean(o, "_id plan payable status created")
            for o in rows("orders", {"owner": owner})
        ],
        "workflows": rows("workflows", {"owner": owner}, {"name": 1, "created": 1}),
        "tickets": rows(
            "tickets", {"owner": owner}, {"category": 1, "status": 1, "created": 1}
        ),
        "today": (db.usage.find_one({"_id": date + ":owner:" + owner}) or {}).get(
            "count", 0
        ),
    }


class Chat(Model):
    question: str = Field(min_length=2, max_length=2000)
    consent: bool = False


@router.post("/help/chat")
def chat(data: Chat, request: Request):
    user = user_required(request)
    check(data.consent, "Consent is required to send your message to NVIDIA.")
    cfg = config()
    limit("support:" + user["_id"], cfg["support_daily"], 86400)
    answer = infer("support", cfg["faq"], data.question, cfg)
    db.chats.insert_one(
        {
            "_id": uid(),
            "owner": user["_id"],
            "created": now(),
            "question": data.question,
            "answer": answer,
        }
    )
    return {"answer": answer}


class Ticket(Model):
    category: Literal["Account", "Payments", "PDF tools", "Other"] = "PDF tools"
    priority: Literal["Normal", "Low", "High"] = "Normal"
    description: str = Field(min_length=5, max_length=4500)
    include_chat: bool = False


@router.post("/tickets")
def ticket(data: Ticket, request: Request):
    user = user_required(request)
    limit("ticket:" + user["_id"], 12, 86400)
    identifier = uid()

    def create(s):
        context = (
            list(
                db.chats.find(
                    {"owner": user["_id"]},
                    {"question": 1, "answer": 1, "_id": 0},
                    session=s,
                )
                .sort("created", -1)
                .limit(3)
            )
            if data.include_chat
            else []
        )
        db.tickets.insert_one(
            {
                "_id": identifier,
                "owner": user["_id"],
                "status": "Open",
                "created": now(),
                "updated": now(),
                "replies": [],
                "context": context,
                **data.model_dump(exclude={"include_chat"}),
            },
            session=s,
        )
        mail(
            os.getenv("OWNER_EMAIL"),
            "New support ticket",
            f"{identifier} · {data.category} · {data.priority}",
            s,
        )
        mail(
            user["email"],
            "Support ticket opened",
            f"Your support ticket {identifier} is open. View replies in your dashboard.",
            s,
        )

    transaction(create)
    return {"id": identifier}


class Reply(Model):
    text: str = Field(min_length=1, max_length=3000)
    status: (
        Literal["Open", "In Progress", "Waiting for User", "Resolved", "Closed"] | None
    ) = None
    priority: Literal["Low", "Normal", "High"] | None = None


def update_ticket(identifier, data, actor, owner=None):
    def apply(s):
        query = {"_id": identifier}
        if owner:
            query["owner"] = owner
        row = db.tickets.find_one(query, session=s)
        check(row, "Unknown ticket.", 404)
        check(len(row["replies"]) < 300, "Ticket reply limit reached.")
        update = {
            "updated": now(),
            "status": ("Open" if owner else data.status or row["status"]),
        }
        if not owner and data.priority:
            update["priority"] = data.priority
        db.tickets.update_one(
            query,
            {
                "$set": update,
                "$push": {
                    "replies": {
                        "at": now(),
                        "by": "You" if owner else "MRHStudio",
                        "text": data.text,
                    }
                },
            },
            session=s,
        )
        user = db.users.find_one({"_id": row["owner"]}, session=s)
        address = os.getenv("OWNER_EMAIL") if owner else (user or {}).get("email")
        if address:
            mail(
                address,
                "Support ticket updated",
                f"Ticket {identifier} · {update['status']}. Check the dashboard for details.",
                s,
            )
        if not owner:
            audit(
                "Support ticket updated",
                actor,
                {"ticket": identifier, "status": update["status"]},
                s,
            )

    transaction(apply)
    return {"message": "Ticket updated."}


@router.get("/tickets")
def tickets(request: Request):
    return rows("tickets", {"owner": user_required(request)["_id"]}, {"attachment": 0})


@router.post("/tickets/{identifier}/reply")
def reply(identifier: str, data: Reply, request: Request):
    owner = user_required(request)["_id"]
    return update_ticket(identifier, data, owner, owner)


@router.post("/admin/tickets/{identifier}/reply")
def admin_reply(identifier: str, data: Reply, request: Request):
    return update_ticket(identifier, data, admin(request))


@router.post("/tickets/{identifier}/attachment")
def attach(identifier: str, request: Request, image: UploadFile):
    from .billing import save_image

    owner = user_required(request)["_id"]
    check(
        db.tickets.count_documents(
            {"_id": identifier, "owner": owner, "attachment": {"$exists": False}}
        ),
        "Ticket unavailable or already has an attachment.",
        409,
    )
    path = save_image(image, "Support/Attachments/" + identifier + "/" + uid() + ".png")
    if not db.tickets.update_one(
        {"_id": identifier, "owner": owner, "attachment": {"$exists": False}},
        {"$set": {"attachment": path, "has_attachment": True}},
    ).modified_count:
        private_path(path).unlink(missing_ok=True)
        check(False, "Attachment already exists.", 409)
    return {"message": "Attachment saved."}


@router.get("/tickets/{identifier}/attachment")
@router.get("/admin/tickets/{identifier}/attachment")
def attachment(identifier: str, request: Request):
    query = {"_id": identifier}
    if request.url.path.startswith("/api/admin/"):
        admin(request)
    else:
        query["owner"] = user_required(request)["_id"]
    row = db.tickets.find_one(query)
    check(row and row.get("attachment"), "Attachment unavailable.", 404)
    return FileResponse(private_path(row["attachment"]), media_type="image/png")


@router.get("/admin/settings")
def get_settings(request: Request):
    admin(request)
    cfg = config()
    return {
        "settings": {"queue_weights": QueueWeights().model_dump(), **{k: v for k, v in cfg.items() if k in Site.model_fields}},
        "qr_configured": bool(cfg.get("qr")),
        "nvidia_key_configured": bool(cfg.get("nvidia_credential") or os.getenv("NVIDIA_API_KEY")),
        "revision": cfg.get("revision", 0),
    }


class NvidiaCredential(Model):
    key: str = Field(min_length=8, max_length=4096)


@router.put("/admin/nvidia-credential")
def replace_nvidia_credential(data: NvidiaCredential, request: Request):
    from .identity import seal

    actor = admin(request)
    check(data.key.strip() == data.key and not any(c.isspace() for c in data.key), "Enter a valid NVIDIA key.")
    encrypted = seal(data.key)
    def apply(s):
        db.settings.update_one({"_id": "site"}, {"$set": {"nvidia_credential": encrypted}}, session=s)
        audit("NVIDIA credential replaced", actor, session=s)
    transaction(apply)
    return {"message": "NVIDIA credential saved."}


@router.put("/admin/settings")
def set_settings(data: Site, request: Request):
    actor = admin(request)

    def apply(s):
        old = db.settings.find_one({"_id": "site"}, session=s)
        revision = request.headers.get("if-match")
        check(revision is None or revision == str(old.get("revision", 0)), "Settings changed. Reload before saving.", 409)
        check(
            not data.checkout_confirmed or old.get("qr"),
            "Upload the actual UPI QR first.",
        )
        new = data.model_dump()
        check(len(str(new["policies"])) <= 100000, "Policy content too long.")
        db.settings.update_one({"_id": "site"}, {"$set": new, "$inc": {"revision": 1}}, session=s)
        changes = {
            k: {"before": old.get(k), "after": v}
            for k, v in new.items()
            if old.get(k) != v
        }
        audit("Configuration updated", actor, changes, s)

    transaction(apply)
    return {"message": "Settings saved."}


class ToolPolicy(Model):
    enabled: bool
    timeout: int = Field(ge=10, le=900)
    mb: int | None = Field(default=None, ge=1, le=200)
    pages: int | None = Field(default=None, ge=1, le=2000)
    ai: int | None = Field(default=None, ge=1, le=500)
    tokens: int | None = Field(default=None, ge=128, le=8192)


@router.put("/admin/tools/{slug}")
def tool_policy(slug: str, data: ToolPolicy, request: Request):
    actor = admin(request)
    check(slug in CATALOG, "Unknown tool.", 404)

    def apply(s):
        db.tools.update_one({"_id": slug}, {"$set": data.model_dump()}, session=s)
        audit("Tool policy changed", actor, {"tool": slug, **data.model_dump()}, s)

    transaction(apply)
    return {"message": "Tool policy saved."}


class UserAction(Model):
    action: Literal["block", "unblock", "grant", "extend", "revoke", "reset_trials"]
    reason: str = Field(min_length=3, max_length=500)
    plan: Literal["monthly", "yearly"] = "monthly"
    days: int = Field(default=30, ge=1, le=730)


@router.post("/admin/users/{identifier}")
def manage_user(identifier: str, data: UserAction, request: Request):
    actor = admin(request)

    def apply(s):
        user = db.users.find_one({"_id": identifier}, session=s)
        check(user, "User not found.", 404)
        change = {}
        if data.action in ("grant", "extend"):
            start = (
                max(now(), user.get("expires", now()))
                if data.action == "extend"
                else now()
            )
            change.update(
                plan=data.plan,
                activated=now(),
                expires=start + timedelta(days=data.days),
            )
        elif data.action == "revoke":
            change.update(plan="free", expires=now())
        elif data.action == "reset_trials":
            check(not user.get("trials_held"), "Wait for in-flight workflows.", 409)
            change["trials_used"] = 0
        else:
            change["blocked"] = data.action == "block"
            change["version"] = user.get("version", 0) + 1
        db.users.update_one({"_id": identifier}, {"$set": change}, session=s)
        audit(
            "User " + data.action,
            actor,
            {"user": identifier, "reason": data.reason, **change},
            s,
        )

    transaction(apply)
    return {"message": "User updated."}


@router.get("/admin/overview")
def overview(request: Request):
    admin(request)
    users = db.users.count_documents({})
    active = {"expires": {"$gt": now()}, "plan": {"$in": ["monthly", "yearly"]}}
    premium = db.users.count_documents(active)
    verified = list(
        db.orders.aggregate(
            [
                {"$match": {"status": "Approved"}},
                {"$group": {"_id": None, "amount": {"$sum": "$payable"}}},
            ]
        )
    )

    def trend(collection, date_field, match, value):
        return list(
            db[collection].aggregate(
                [
                    {
                        "$match": {
                            **match,
                            date_field: {"$gte": now() - timedelta(days=30)},
                        }
                    },
                    {
                        "$group": {
                            "_id": {
                                "$dateToString": {
                                    "format": "%Y-%m-%d",
                                    "date": "$" + date_field,
                                }
                            },
                            "value": {"$sum": value},
                        }
                    },
                    {"$sort": {"_id": 1}},
                ]
            )
        )

    return {
        "metrics": {
            "Total users": users,
            "Free users": users - premium,
            "Premium users": premium,
            "Monthly subscribers": db.users.count_documents(
                {**active, "plan": "monthly"}
            ),
            "Yearly subscribers": db.users.count_documents(
                {**active, "plan": "yearly"}
            ),
            "Verified revenue (INR)": (verified[0]["amount"] if verified else 0) / 100,
            "Pending payments": db.orders.count_documents(
                {"status": {"$in": ["Pending Verification", "Under Review"]}}
            ),
            "Approved payments": db.orders.count_documents({"status": "Approved"}),
            "Completed jobs": db.jobs.count_documents({"state": "done"}),
            "Enabled tools": db.tools.count_documents({"enabled": True}),
            "Workflow runs": db.jobs.count_documents({"tool": "automated-workflows"}),
            "Queued jobs": db.jobs.count_documents({"state": "queued"}),
            "Failed jobs": db.jobs.count_documents({"state": "failed"}),
            "CPU (%)": psutil.cpu_percent(),
            "RAM (%)": psutil.virtual_memory().percent,
            "Disk free (GB)": round(
                shutil.disk_usage(ROOT if ROOT.exists() else ".").free / 1e9, 1
            ),
        },
        "growth": trend("users", "created", {}, 1),
        "recent_users": list(
            db.users.find({}, {"name": 1, "created": 1}).sort("created", -1).limit(5)
        ),
        "recent_orders": list(
            db.orders.find({}, {"status": 1, "payable": 1, "created": 1})
            .sort("created", -1)
            .limit(5)
        ),
        "revenue": trend("orders", "approved", {"status": "Approved"}, "$payable"),
        "worker": db.health.find_one({"_id": "worker"}),
    }


COLLECTIONS = {
    "ai": (
        "ai_events",
        "_id tool model created input_tokens output_tokens estimated_paise",
    ),
    "users": (
        "users",
        "_id name email verified blocked plan activated expires trials_used created",
    ),
    "subscriptions": ("subscriptions", "_id owner plan start end approved"),
    "payments": (
        "orders",
        "_id owner status plan created payable base discount recipient upi_id utr reason",
    ),
    "tools": ("tools", "_id enabled timeout mb pages ai tokens"),
    "tickets": (
        "tickets",
        "_id owner category priority description context replies status has_attachment created",
    ),
    "audit": ("audit", "_id actor action at details"),
    "smtp": ("outbox", "_id subject state attempts next created"),
    "guest": ("jobs", "_id state tool input_bytes output_bytes message created"),
    "recovery": ("audit", "_id action details at actor"),
    "jobs": (
        "jobs",
        "_id owner tier tool state created progress input_bytes output_bytes message",
    ),
}


@router.get("/admin/records/{kind}")
def records(kind: str, request: Request, q: str = ""):
    admin(request)
    check(kind in COLLECTIONS, "Unknown record type.", 404)
    collection, fields = COLLECTIONS[kind]
    query = (
        {"tier": "guest"}
        if kind == "guest"
        else {
            "action": {
                "$in": [
                    "Recovery requested",
                    "Recovery completed",
                    "Authenticated password change",
                ]
            }
        }
        if kind == "recovery"
        else {}
    )
    if q:
        import re

        query["$or"] = [
            {field: {"$regex": re.escape(q[:100]), "$options": "i"}}
            for field in ("_id", "email", "name", "status", "utr", "owner", "category")
        ]
    return rows(
        collection,
        query,
        {f: 1 for f in fields.split()},
        "at" if collection == "audit" else "created",
    )


@router.get("/admin/payments.csv")
def export_payments(request: Request):
    admin(request)
    out = io.StringIO()
    writer = csv.writer(out)
    fields = ["_id", "owner", "status", "plan", "payable", "currency", "utr"]
    writer.writerow(fields)
    for row in db.orders.find({}, sort=[("created", -1)]):
        writer.writerow([row.get(k, "") for k in fields])
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=transactions.csv"},
    )
