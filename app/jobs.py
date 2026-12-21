import asyncio
import json
import logging
import os
import re
from datetime import timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import Field
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as ParsedFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .identity import ip_id, principal, seal, user_required
from .settings import Model
from .store import (
    CATALOG,
    check,
    clean,
    config,
    db,
    digest,
    now,
    private_path,
    queue,
    tier,
    transaction,
    uid,
)
from .tool_types import AI, CHAIN, OVERLAYS

router = APIRouter(prefix="/api")
FINISHED = ("done", "failed", "cancelled")
ACTIVE = ("uploading", "queued", "running")


def entitlement(tool, group, trial=False):
    check(tool in CATALOG, "Unknown tool.", 404)
    check(
        not CATALOG[tool]["premium"]
        or group == "premium"
        or (trial and group == "free")
        or (tool == "automated-workflows" and group == "free"),
        "This tool requires Premium.",
        403,
    )
    row = db.tools.find_one({"_id": tool, "enabled": True})
    check(row, "This tool is temporarily unavailable.", 503)
    return row


def chain(nodes):
    check(
        isinstance(nodes, list) and 1 <= len(nodes) <= 10,
        "Use a sequence of 1–10 operations.",
    )
    for i, node in enumerate(nodes):
        check(
            isinstance(node, dict)
            and isinstance(node.get("tool"), str)
            and node.get("tool") in CHAIN
            and isinstance(node.get("options", {}), dict),
            "Unsupported workflow node.",
        )
        check(node["tool"] != "merge-pdf" or i == 0, "Merge must be the first node.")
        check(
            node["tool"] != "protect-pdf" or i == len(nodes) - 1,
            "Protect must be the final node.",
        )
    return nodes


class Workflow(Model):
    name: str = Field(min_length=1, max_length=100)
    nodes: list[dict] = Field(min_length=1, max_length=10)


@router.get("/workflows")
def workflows(request: Request):
    owner = user_required(request)["_id"]
    return list(
        db.workflows.find({"owner": owner}, {"secret": 0})
        .sort("created", -1)
        .limit(100)
    )


@router.post("/workflows")
@router.put("/workflows/{workflow_id}")
def save_workflow(data: Workflow, request: Request, workflow_id: str = ""):
    owner = user_required(request)["_id"]
    nodes = chain(data.nodes)
    check(
        all("password" not in n.get("options", {}) for n in nodes),
        "Provide passwords at execution time.",
    )
    record = {"owner": owner, "name": data.name, "nodes": nodes, "updated": now()}
    if workflow_id:
        check(
            db.workflows.update_one(
                {"_id": workflow_id, "owner": owner}, {"$set": record}
            ).matched_count,
            "Unknown workflow.",
            404,
        )
    else:
        check(
            db.workflows.count_documents({"owner": owner}) < 100,
            "Saved workflow limit reached.",
        )
        workflow_id = uid()
        db.workflows.insert_one({"_id": workflow_id, "created": now(), **record})
    return {"id": workflow_id}


@router.delete("/workflows/{workflow_id}")
def delete_workflow(workflow_id: str, request: Request):
    check(
        db.workflows.delete_one(
            {"_id": workflow_id, "owner": user_required(request)["_id"]}
        ).deleted_count,
        "Unknown workflow.",
        404,
    )
    return {"message": "Workflow deleted."}


def reserve(job, settings, limits, user, ip):
    group = job["tier"]
    date = now().astimezone(ZoneInfo(settings["reset_timezone"])).date().isoformat()

    def apply(s):
        keys = ["owner:" + job["owner"]]
        if group == "guest":
            keys.append("ip:" + ip)
        db.jobs.insert_one({**job, "meter_keys": keys}, session=s)
        for key in keys:
            daily = db.usage.find_one_and_update(
                {"_id": date + ":" + key},
                {"$inc": {"count": 1}, "$set": {"updated": now(), "tier": group}},
                upsert=True,
                return_document=ReturnDocument.AFTER,
                session=s,
            )
            check(
                daily["count"] <= limits["daily"], "Daily operation limit reached.", 429
            )
            usage = db.meters.find_one_and_update(
                {"_id": key},
                {
                    "$inc": {"active": 1, "bytes": job["reserved_bytes"]},
                    "$set": {"updated": now()},
                },
                upsert=True,
                return_document=ReturnDocument.AFTER,
                session=s,
            )
            check(
                usage["active"] <= limits["concurrent"],
                "A job is already active. Wait for an available slot and try again.",
                429,
            )
            check(
                usage["bytes"] <= limits["storage_mb"] * 1000000,
                "Private storage limit reached.",
                429,
            )
        if job["tool"] in AI:
            usage = db.usage.find_one_and_update(
                {"_id": date + ":ai:" + job["owner"]},
                {"$inc": {"count": 1}, "$set": {"updated": now()}},
                upsert=True,
                return_document=ReturnDocument.AFTER,
                session=s,
            )
            check(
                usage["count"] <= limits["ai"], "Daily document AI limit reached.", 429
            )
            if job.get("ai_tool_daily"):
                usage = db.usage.find_one_and_update(
                    {"_id": f"{date}:ai:{job['owner']}:{job['tool']}"},
                    {"$inc": {"count": 1}, "$set": {"updated": now()}},
                    upsert=True, return_document=ReturnDocument.AFTER, session=s,
                )
                check(usage["count"] <= job["ai_tool_daily"], "Daily limit for this AI tool reached.", 429)
        if job["trial"]:
            result = db.users.update_one(
                {
                    "_id": job["owner"],
                    "$expr": {
                        "$lt": [
                            {"$add": ["$trials_used", "$trials_held"]},
                            {"$ifNull": ["$trial_limit", settings["trials"]]},
                        ]
                    },
                },
                {"$inc": {"trials_held": 1}},
                session=s,
            )
            check(
                result.modified_count,
                "Workflow trials used. Upgrade to run another workflow.",
                403,
            )

    transaction(apply)


def finish(job_id, state, message="", result=None, expected=("running",)):
    def apply(s):
        previous = db.jobs.find_one({"_id": job_id, "state": {"$in": list(expected)}},session=s)
        if not previous:
            return False
        cancelled = previous.get("cancel") and state == "done"
        final_state = "cancelled" if cancelled else state
        reserved = previous["reserved_bytes"]
        if final_state == "cancelled" and previous["state"] == "queued":
            # No processor claimed this job. Only the uploaded bytes await expiry.
            reserved = previous["input_bytes"]
        job = db.jobs.find_one_and_update(
            {"_id": job_id, "state": {"$in": list(expected)}},
            {
                "$set": {
                    "state": final_state,
                    "reserved_bytes": reserved,
                    "message": "Cancelled." if cancelled else message,
                    "finished": now(),
                    "expires": now()
                    + timedelta(
                        minutes=previous["limits"]["minutes"] if final_state == "done" else 1
                    ),
                    **({} if cancelled else (result or {})),
                },
                "$unset": {"secret": ""},
            },
            session=s,
        )
        if not job:
            return False
        for key in job["meter_keys"]:
            db.meters.update_one({"_id": key}, {"$inc": {"active": -1, "bytes": reserved - previous["reserved_bytes"]}}, session=s)
        if job["trial"]:
            db.users.update_one(
                {"_id": job["owner"]},
                {"$inc": {"trials_held": -1, "trials_used": int(final_state == "done")}},
                session=s,
            )
        return True

    return transaction(apply)


def manifest(tool, options, count, limits, group):
    check(isinstance(options, dict), "Options must be an object.")
    inner = tool
    policies = []
    if tool == "automated-workflows":
        nodes = chain(options.get("nodes"))
        for node in nodes:
            policies.append(entitlement(node["tool"], group, trial=True))
        inner = nodes[0]["tool"]
    if tool == "batch-processing":
        inner = options.get("operation")
        check(
            isinstance(inner, str) and inner in CHAIN - {"merge-pdf"}
            and isinstance(options.get("options", {}), dict),
            "Select a compatible batch operation.",
        )
        policies.append(entitlement(inner, group))
        check(1 <= count <= limits["batch"], "Batch size exceeds the configured limit.")
    elif inner == "merge-pdf" or inner in ("jpg-to-pdf", "scan-to-pdf"):
        check(
            (2 if inner == "merge-pdf" else 1) <= count <= limits["files"],
            "Choose the required number of input files.",
        )
    elif inner == "compare-pdf":
        check(count == 2, "Choose two PDFs.")
    elif inner in OVERLAYS or inner == "digital-signature":
        check(1 <= count <= 2, "Choose a PDF and optionally a supporting file.")
    else:
        check(count == 1, "This operation accepts one file.")
    return policies


class BoundedUpload(MultiPartParser):
    def __init__(self, request, limits):
        super().__init__(
            request.headers,
            request.stream(),
            max_files=limits["files"],
            max_fields=2,
            max_part_size=50000,
        )
        self.file_limit = limits["mb"] * 1000000
        self.aggregate_limit = limits["aggregate_mb"] * 1000000
        self.aggregate = 0
        self.part_bytes = 0

    def on_part_begin(self):
        super().on_part_begin()
        self.part_bytes = 0

    def on_part_data(self, data, start, end):
        if self._current_part.file is not None:
            self.part_bytes += end - start
            self.aggregate += end - start
            if (
                self.part_bytes > self.file_limit
                or self.aggregate > self.aggregate_limit
            ):
                raise MultiPartException(
                    "File or aggregate upload exceeds the plan limit."
                )
        super().on_part_data(data, start, end)


@router.post(
    "/jobs",
    status_code=202,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["tool", "files"],
                        "properties": {
                            "tool": {"type": "string"},
                            "options": {
                                "type": "string",
                                "description": "JSON-encoded tool options",
                            },
                            "files": {
                                "type": "array",
                                "items": {"type": "string", "format": "binary"},
                            },
                        },
                    }
                }
            },
        }
    },
)
async def create_job(request: Request, response: Response):
    owner, user = await run_in_threadpool(principal, request, response)
    settings = await run_in_threadpool(config)
    check(not settings["maintenance"], settings["maintenance_message"], 503)
    limits = settings[tier(user)]
    check(
        request.headers.get("content-type", "").startswith("multipart/form-data"),
        "Use a multipart file upload.",
        415,
    )
    try:
        data = await BoundedUpload(request, limits).parse()
    except MultiPartException as exc:
        check(False, str(exc), 413)
    try:
        files = data.getlist("files")
        tool = data.get("tool")
        options = data.get("options", "{}")
        check(
            isinstance(tool, str)
            and isinstance(options, str)
            and files
            and all(isinstance(f, ParsedFile) for f in files),
            "Provide a tool and supported input files.",
        )
        return await run_in_threadpool(
            store_job, owner, user, settings, request, tool, options, files
        )
    finally:
        await data.close()


def store_job(owner, user, settings, request, tool, options, files):
    group = tier(user)
    check(not settings["maintenance"], settings["maintenance_message"], 503)
    policy = entitlement(tool, group)
    limits = dict(settings[group])
    check(len(options) <= 50000, "Options are too large.", 413)
    try:
        opts = json.loads(options)
    except ValueError:
        check(False, "Invalid tool options.")
    policies = [policy, *manifest(tool, opts, len(files), limits, group)]
    for operation_policy in policies:
        for key in ("mb", "pages"):
            if operation_policy.get(key):
                limits[key] = min(limits[key], operation_policy[key])
    if tool in AI:
        check(
            opts.get("consent") is True,
            "Consent is required before sending text to NVIDIA.",
        )
        check(
            settings["ai_enabled"] and settings["ai_model"],
            "Document AI is unavailable.",
            503,
        )
    sizes = [f.size for f in files]
    check(
        all(n and n <= limits["mb"] * 1000000 for n in sizes)
        and sum(sizes) <= limits["aggregate_mb"] * 1000000,
        "File or aggregate upload size exceeds the plan limit.",
        413,
    )
    request_key = request.headers.get("Idempotency-Key")
    if request_key is None:
        identifier = uid()
    else:
        check(re.fullmatch(r"[A-Za-z0-9_-]{16,80}", request_key), "Invalid submission key.")
        identifier = digest(f"job:{owner}:{request_key}")[:32]
    relative = f"PDF/{'Guest' if group == 'guest' else 'Users'}/{owner}/{identifier}"
    # Reserve space for input plus the maximum retained result.
    job = {
        "_id": identifier,
        "owner": owner,
        "tier": group,
        "tool": tool,
        "state": "uploading",
        "trial": group == "free" and tool == "automated-workflows",
        "limits": limits,
        "timeout": min(p["timeout"] for p in policies),
        "ai_tool_daily": policy.get("ai"),
        "created": now(),
        "heartbeat": now(),
        "base": relative,
        "secret": seal(opts),
        "input_bytes": sum(sizes),
        "reserved_bytes": sum(sizes) + limits["aggregate_mb"] * 1000000,
        "count": len(files),
        "progress": 0,
    }
    job["steps"] = len(opts.get("nodes", [])) if tool == "automated-workflows" else 1
    try:
        reserve(job, settings, limits, user, ip_id(request))
    except DuplicateKeyError:
        existing = db.jobs.find_one({"_id": identifier, "owner": owner}, {"state": 1})
        if request_key is None or not existing:
            raise
        return {"id": identifier, "state": existing["state"]}
    try:
        root = private_path(relative)
        for sub in ("Uploads", "Temporary", "Processed"):
            (root / sub).mkdir(parents=True, exist_ok=True)
        for i, f in enumerate(files):
            total = 0
            with (root / "Uploads" / str(i)).open("xb") as dest:
                while block := f.file.read(65536):
                    total += len(block)
                    check(total <= sizes[i], "Upload limit exceeded.", 413)
                    dest.write(block)
        db.jobs.update_one(
            {"_id": identifier, "state": "uploading"},
            {"$set": {"state": "queued", "heartbeat": now()}},
        )
        try:
            if os.getenv("PREVIEW_QUEUE") != "mongo":
                queue.rpush("pdf:" + group, identifier)
        except RedisError:
            logging.getLogger(__name__).warning('Queue notification unavailable; worker will reconcile from MongoDB.')
    except Exception:
        finish(identifier, "failed", "Upload failed.", expected=("uploading", "queued"))
        raise
    return {"id": identifier, "state": "queued"}


def own_job(identifier, request):
    owner, _ = principal(request)
    job = db.jobs.find_one({"_id": identifier, "owner": owner})
    check(job, "Job not found.", 404)
    return job


def public_job(job):
    result = clean(
        job,
        "_id tool state progress message created finished expires input_bytes output_bytes step name",
    )
    if job["state"] == "running":
        progress = private_path(job["base"]) / "Temporary" / "progress"
        try:
            step = int(progress.read_text())
            result.update(
                step=step,
                progress=min(
                    95, 10 + int(75 * (step - 1) / max(1, job.get("steps", 1)))
                ),
            )
        except (FileNotFoundError, ValueError):
            pass
    return result


@router.get("/jobs/{identifier}")
def status(identifier: str, request: Request):
    return public_job(own_job(identifier, request))


@router.get("/jobs/{identifier}/events")
async def events(identifier: str, request: Request):
    await asyncio.to_thread(own_job, identifier, request)

    async def stream():
        for _ in range(300):
            row = await asyncio.to_thread(own_job, identifier, request)
            yield "data: " + json.dumps(public_job(row), default=str) + "\n\n"
            if row["state"] in FINISHED:
                break
            await asyncio.sleep(1)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@router.post("/jobs/{identifier}/cancel")
def cancel(identifier: str, request: Request):
    job = own_job(identifier, request)
    if not finish(identifier, "cancelled", "Cancelled.", expected=("queued",)):
        result = db.jobs.update_one(
            {"_id": identifier, "state": "running"}, {"$set": {"cancel": True}}
        )
        check(result.matched_count, "This job has already finished.", 409)
        (private_path(job["base"]) / "cancel").touch()
    return {"message": "Cancellation requested."}


@router.get("/jobs/{identifier}/download")
def download(identifier: str, request: Request):
    job = own_job(identifier, request)
    check(
        job["state"] == "done" and job.get("expires", now()) > now(),
        "Download expired or unavailable.",
        410,
    )
    file = private_path(job["output"])
    check(file.is_file(), "Output expired.", 410)
    return FileResponse(
        file, filename=job["name"], media_type="application/octet-stream"
    )
