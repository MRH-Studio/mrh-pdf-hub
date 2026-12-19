import json
import os
import shutil
import smtplib
import socket
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import timedelta
from email.message import EmailMessage
from pathlib import Path

from cryptography.fernet import InvalidToken
from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError
from redis.exceptions import RedisError

from .capacity import worker_slots
from .events import event
from .identity import unseal
from .inference import document_answer
from .jobs import entitlement, finish, manifest
from .office import office_template
from .store import config, db, now, private_path, queue, transaction
from .tool_types import AI, OFFICE


def dispatch(payload):
    raw = json.dumps(payload).encode() + b"\n"
    path = os.getenv("ENGINE_SOCKET")
    if path:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(payload["timeout"] + 12)
            client.connect(path)
            client.sendall(raw)
            with client.makefile("rb") as stream:
                return json.loads(stream.readline(20000))
    from .supervise import execute_bounded

    return execute_bounded(payload)


def process(identifier):
    job = db.jobs.find_one_and_update(
        {"_id": identifier, "state": "queued"},
        {"$set": {"state": "running", "started": now(), "heartbeat": now(), "progress": 10}},
        return_document=ReturnDocument.AFTER,
    )
    if not job:
        return
    root = private_path(job["base"])

    def cancelled():
        return db.jobs.count_documents({"_id": identifier, "cancel": True}) > 0

    try:
        from .store import tier

        user = (
            db.users.find_one({"_id": job["owner"]}) if job["tier"] != "guest" else None
        )
        if job["tier"] != "guest" and (not user or user.get("blocked")):
            raise ValueError("Account unavailable.")
        group = tier(user)
        if group != job["tier"]:
            raise ValueError("Your plan changed. Submit the job again.")
        opts = unseal(job["secret"])
        policies = [entitlement(job["tool"], group), *manifest(job["tool"], opts, job["count"], job["limits"], group)]
        job["timeout"] = min(job["timeout"], *(p["timeout"] for p in policies))
        for policy in policies:
            for cap in ("mb", "pages"):
                if policy.get(cap):
                    job["limits"][cap] = min(job["limits"][cap], policy[cap])
        if any(path.stat().st_size > job["limits"]["mb"]*1_000_000 for path in (root / "Uploads").iterdir()):
            raise ValueError("File exceeds the current tool size limit.")
        payload = {k: job[k] for k in ("tool", "base", "count", "timeout", "limits")}
        result = dispatch({**payload, "options": opts})
        if cancelled():
            finish(identifier, "cancelled", "Cancelled.")
            return
        if result.get("error"):
            raise ValueError(result["error"])
        if job["tool"] in AI:
            excerpt = private_path(result["output"])
            name, answer = document_answer(
                job["tool"], json.loads(excerpt.read_text("utf-8")), opts
            )
            file = excerpt.with_name(name)
            file.write_text(answer, "utf-8")
            if job["tool"] == "ai-data-extraction":
                from .exports import structured_export

                file = structured_export(file, opts.get("export", "json"))
                name = file.name
            excerpt.unlink()
            result = {
                "name": name,
                "output": job["base"] + "/Processed/" + name,
                "output_bytes": file.stat().st_size,
            }
        if cancelled():
            finish(identifier, "cancelled", "Cancelled.")
        else:
            finish(identifier, "done", result={**result, "progress": 100})
    except (HTTPException, ValueError, TypeError, KeyError, OSError, RuntimeError, InvalidToken, PyMongoError) as exc:
        progress = root / "Temporary" / "progress"
        step = progress.read_text() if progress.exists() else "1"
        msg = (
            str(exc.detail)
            if isinstance(exc, HTTPException)
            else str(exc)
            if type(exc) is ValueError
            else "Processing failed or timed out."
        )
        finish(identifier, "failed", f"Step {step}: {msg[:240]}")
    finally:
        if sys.exc_info()[0] is not None:
            finish(identifier, "failed", "Document processing interrupted.")
        for folder in ("Uploads", "Temporary"):
            shutil.rmtree(root / folder, ignore_errors=True)
        if not any((root / folder).exists() for folder in ("Uploads", "Temporary")):
            def reconcile(s):
                row = db.jobs.find_one({"_id": identifier, "state": "done", "cleaned": {"$ne": True}},session=s)
                if not row or row["reserved_bytes"] <= row["output_bytes"]:
                    return
                difference = row["output_bytes"] - row["reserved_bytes"]
                db.jobs.update_one({"_id": identifier}, {"$inc": {"reserved_bytes": difference}}, session=s)
                for key in row["meter_keys"]:
                    db.meters.update_one({"_id": key}, {"$inc": {"bytes": difference}}, session=s)
            transaction(reconcile)


def deliver():
    item = db.outbox.find_one_and_update(
        {"state": {"$in": ["queued", "sending"]}, "next": {"$lte": now()}},
        {
            "$set": {"state": "sending", "next": now() + timedelta(minutes=10)},
            "$inc": {"attempts": 1},
        },
        return_document=ReturnDocument.AFTER,
    )
    if not item:
        return
    try:
        msg = EmailMessage()
        msg["From"] = os.environ["SMTP_USER"]
        msg["To"] = item["to"]
        msg["Subject"] = item["subject"]
        msg["Message-ID"] = f"<{item['_id']}@mrh-pdf-hub.local>"
        msg.set_content(unseal(item["body"]))
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            smtp.send_message(msg)
        db.outbox.update_one(
            {"_id": item["_id"]},
            {"$set": {"state": "sent", "sent": now()}, "$unset": {"body": ""}},
        )
    except (OSError, KeyError, ValueError, InvalidToken):
        db.outbox.update_one(
            {"_id": item["_id"]},
            {
                "$set": {
                    "state": "failed" if item["attempts"] >= 4 else "queued",
                    "next": now() + timedelta(minutes=2 ** item["attempts"]),
                }
            },
        )


def cleanup():
    for job in db.jobs.find(
        {
            "state": {"$in": ["uploading", "running"]},
            "heartbeat": {"$lt": now() - timedelta(minutes=25)},
        }
    ).limit(100):
        finish(
            job["_id"],
            "failed",
            "Worker or upload interrupted.",
            expected=(job["state"],),
        )
    for job in db.jobs.find(
        {"expires": {"$lte": now()}, "cleaned": {"$ne": True}}
    ).limit(100):
        path = private_path(job["base"])
        if path.exists():
            shutil.rmtree(path)

        def clear(s, job=job):
            row = db.jobs.find_one_and_update(
                {"_id": job["_id"], "cleaned": {"$ne": True}},
                {"$set": {"cleaned": True}},
                session=s,
            )
            if row:
                for key in row["meter_keys"]:
                    db.meters.update_one(
                        {"_id": key},
                        {"$inc": {"bytes": -row["reserved_bytes"]}},
                        session=s,
                    )

        transaction(clear)
    cfg = config()
    cutoff = now() - timedelta(days=cfg["guest_log_days"])
    db.jobs.delete_many({"tier": "guest", "cleaned": True, "created": {"$lt": cutoff}})
    db.usage.delete_many({"tier": "guest", "updated": {"$lt": cutoff}})
    db.meters.delete_many({"active": 0, "bytes": 0, "updated": {"$lt": cutoff}})
    db.audit.delete_many({"at": {"$lt": now() - timedelta(days=cfg["audit_days"])}})
    db.orders.update_many(
        {"status": "Awaiting Payment", "expires": {"$lt": now()}},
        {"$set": {"status": "Expired"}},
    )
    from .identity import mail

    for user in db.users.find(
        {"plan": {"$in": ["monthly", "yearly"]}, "expires": {"$lte": now()}}
    ).limit(100):

        def expire(s, user=user):
            row = db.users.find_one_and_update(
                {"_id": user["_id"], "expires": user["expires"], "plan": user["plan"]},
                {"$set": {"plan": "free"}},
                session=s,
            )
            if row:
                mail(
                    row["email"],
                    "Your Premium period has ended",
                    "Your Free plan is active. Your saved workflows remain in your account.",
                    s,
                )

        transaction(expire)


def queue_cycle(weights):
    return tuple(
        tier
        for level in range(max(weights.values()))
        for tier in ("premium", "free", "guest")
        if weights[tier] > level
    )


def main(role=None, stop=None):
    from .settings import QueueWeights

    sequence = queue_cycle(QueueWeights().model_dump())
    role = role or ("housekeeping" if os.getenv("WORKER_TYPE") == "housekeeping" else "worker")
    event(role, "Starting")
    slots = worker_slots()

    with (
        ExitStack() as resources,
        ThreadPoolExecutor(max_workers=slots) as pool,
        ThreadPoolExecutor(max_workers=1) as initializer,
    ):
        warm = (
            initializer.submit(resources.enter_context, office_template())
            if role == "worker" and not os.getenv("ENGINE_SOCKET")
            else None
        )
        active = {}
        turn = 0
        maintenance_at = 0.0
        stop_file = os.getenv("MRH_WORKER_STOP_FILE")
        while not stop_file or not Path(stop_file).exists():
            if stop is not None and stop.is_set():
                break
            try:
                current = time.monotonic()
                if current >= maintenance_at:
                    db.health.update_one(
                        {"_id": role},
                        {
                            "$set": {
                                "seen": now(),
                                "slots": slots,
                                "host": socket.gethostname(),
                            }
                        },
                        upsert=True,
                    )
                    sequence = queue_cycle(
                        QueueWeights.model_validate(
                            config().get("queue_weights", {})
                        ).model_dump()
                    )
                    if stop is None or role == "housekeeping":
                        cleanup()
                    maintenance_at = current + 10
                if role == "housekeeping":
                    deliver()
                    time.sleep(2)
                    continue
                for identifier, (future, _) in list(active.items()):
                    if future.done():
                        del active[identifier]
                        if future.exception() is not None:
                            event(role, "Document worker error")
                            print(
                                "Document worker failed:",
                                type(future.exception()).__name__,
                                flush=True,
                            )
                if len(active) >= slots:
                    time.sleep(0.1)
                    continue
                if warm is not None and warm.done():
                    finished, warm = warm, None
                    finished.result()
                office_busy = warm is not None or any(
                    native for _, native in active.values()
                )
                for _ in sequence:
                    group = sequence[turn % len(sequence)]
                    turn += 1
                    criteria = {
                        "state": "queued",
                        "tier": group,
                        "_id": {"$nin": list(active)},
                    }
                    if office_busy:
                        criteria["tool"] = {"$nin": list(OFFICE)}
                    job = None
                    if os.getenv("PREVIEW_QUEUE") != "mongo":
                        try:
                            value = queue.lpop("pdf:" + group)
                        except RedisError:
                            value = None
                        if value and value.decode() not in active:
                            job = db.jobs.find_one(
                                {**criteria, "_id": value.decode()}, {"tool": 1}
                            )
                    if not job:
                        job = db.jobs.find_one(
                            criteria, {"tool": 1}, sort=[("created", 1)]
                        )
                    if job:
                        identifier = job["_id"]
                        active[identifier] = (
                            pool.submit(process, identifier),
                            job["tool"] in OFFICE,
                        )
                        break
                else:
                    time.sleep(1 if stop is not None else 0.2)
            except (PyMongoError, OSError, ValueError, RuntimeError) as exc:
                event(role, "Worker cycle error")
                print("Worker cycle failed:", type(exc).__name__, flush=True)
                time.sleep(3)


if __name__ == "__main__":
    main()
