import html
import json
import threading

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pymongo.errors import PyMongoError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import billing, identity, jobs, operations
from .events import event
from .store import CATALOG, ORIGIN, ROOT, WEB, config, db

app = FastAPI(
    title="MRH PDF Hub API",
    version="1.0",
    description="MRHStudio PDF, accounts, subscriptions, workflows and private document processing.",
    docs_url=None,
    redoc_url=None,
)


@app.on_event("startup")
def start_background_workers():
    from . import worker

    stop = threading.Event()
    app.state.background_stop = stop
    app.state.background = [
        threading.Thread(
            target=worker.main,
            args=(role, stop),
            name="mrh-" + role,
            daemon=True,
        )
        for role in ("worker", "housekeeping")
    ]
    for thread in app.state.background:
        thread.start()


@app.on_event("shutdown")
def stop_background_workers():
    if hasattr(app.state, "background_stop"):
        app.state.background_stop.set()


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        maximum = (
            502_000_000
            if scope["path"] == "/api/jobs"
            else 6_000_000
            if headers.get(b"content-type", b"").startswith(b"multipart/")
            else 160_000
        )
        try:
            declared = int(headers.get(b"content-length", 0))
        except ValueError:
            declared = maximum + 1
        if declared > maximum:
            return await JSONResponse({"detail": "Request too large."}, 413)(
                scope, receive, send
            )
        total = 0

        async def bounded():
            nonlocal total
            event = await receive()
            total += len(event.get("body", b""))
            if total > maximum:
                raise StarletteHTTPException(413, "Request too large.")
            return event

        return await self.app(scope, bounded, send)


app.add_middleware(BodyLimit)


@app.middleware("http")
async def boundaries(request, call_next):
    path = request.url.path
    if path == "/api/admin" or path.startswith("/api/admin/"):
        try:
            await run_in_threadpool(identity.admin, request)
        except HTTPException as denied:
            event("security", "Owner access denied", denied.status_code)
            return JSONResponse({"detail": denied.detail}, denied.status_code)
        except PyMongoError:
            return JSONResponse({"detail": "The private database is unavailable."}, 503)
    if request.method not in ("GET", "HEAD", "OPTIONS") and (
        request.headers.get("x-mrh-request") != "1"
        or request.headers.get("origin", ORIGIN) != ORIGIN
    ):
        event("security", "Same-origin check denied", 403)
        return JSONResponse({"detail": "Same-origin request required."}, 403)
    if (
        request.method not in ("GET", "HEAD", "OPTIONS")
        and path.startswith("/api/")
        and not path.startswith("/api/admin/")
        and path not in ("/api/auth/logout", "/api/auth/login")
    ):
        try:
            cfg = await run_in_threadpool(config)
            if cfg["maintenance"]:
                return JSONResponse({"detail": cfg["maintenance_message"]}, 503)
        except PyMongoError:
            return JSONResponse({"detail": "The private database is unavailable."}, 503)
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, exc.status_code)
    response = await call_next(request)
    if response.status_code in (401, 403, 429):
        event("security", "Request denied", response.status_code)
    elif response.status_code >= 500 or path == "/health/ready":
        event("api", "Service status", response.status_code)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )
    response.headers["Cache-Control"] = (
        "public, max-age=3600"
        if path.startswith("/assets/") or path == "/catalog.json"
        else "private, no-store"
    )
    if path.startswith(
        (
            "/admin",
            "/api",
            "/dashboard",
            "/account",
            "/workflows",
            "/checkout",
            "/payment-status",
            "/reset",
            "/verify",
            "/help",
            "/job/",
        )
    ):
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@app.exception_handler(PyMongoError)
async def mongo_unavailable(request, exc):
    return JSONResponse(
        {"detail": "The private database is unavailable. Please try again shortly."},
        503,
    )


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse(
        {
            "detail": [
                {"msg": e["msg"], "field": ".".join(map(str, e["loc"]))}
                for e in exc.errors()
            ]
        },
        422,
    )


for module in (identity, jobs, billing, operations):
    app.include_router(module.router)


@app.get("/health/live")
def live():
    return {"service": "mrh-pdf-hub", "status": "live"}


@app.get("/health/ready")
def ready():
    db.command("ping")

    if hasattr(app.state, "background"):
        import socket
        from datetime import timedelta

        from .store import now

        if not all(t.is_alive() for t in app.state.background) or db.health.count_documents({
            "_id": {"$in": ["worker", "housekeeping"]},
            "host": socket.gethostname(),
            "seen": {"$gte": now() - timedelta(seconds=90)},
        }) != 2:
            raise HTTPException(503, "Waiting for worker heartbeats.")
    config()
    return {"status": "ready"}


@app.get("/api/tools")
def list_tools():
    flags = {r["_id"]: r["enabled"] for r in db.tools.find({})}
    return [{**t, "enabled": flags.get(slug, False)} for slug, t in CATALOG.items()]


@app.get("/api/policy/{name}")
def policy(name: str):
    return {"content": config()["policies"].get(name, "")}


@app.get("/assets/{name}.png", include_in_schema=False)
def brand_image(name: str):
    if name not in ("brand", "favicon", "toolkit"):
        raise HTTPException(404, "Unknown branding image.")
    file = ROOT / "images" / "branding" / (name + ".png")
    return FileResponse(file if file.is_file() and not file.is_symlink() else WEB / "assets" / file.name)


app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")
PUBLIC = {
    "": "Home",
    "tools": "All PDF Tools",
    "convert": "Convert PDF",
    "edit": "Edit PDF",
    "compress": "Compress PDF",
    "merge-split": "Merge & Split",
    "ai-tools": "AI Tools",
    "get-started": "Get Started Free",
    "premium": "Subscription Plans",
    "privacy": "Privacy Policy",
    "terms": "Terms of Service",
    "refund-policy": "Refund Policy",
    "cookies": "Cookie Policy",
    "cancellation": "Subscription Cancellation",
    "retention": "File Retention",
    "contact": "Contact and Support",
}
PRIVATE = {
    "signup",
    "login",
    "forgot",
    "reset",
    "verify",
    "checkout",
    "account",
    "dashboard",
    "workflows",
    "workflows/builder",
    "help",
}


@app.get("/catalog.json", include_in_schema=False)
def catalog():
    return FileResponse(WEB / "catalog.json")


@app.get("/robots.txt", include_in_schema=False)
def robots():
    return Response(
        "User-agent: *\nAllow: /\n"
        + "".join(
            "Disallow: /" + p + "\n"
            for p in ["admin", "api", "job/", "payment-status/", *sorted(PRIVATE)]
        )
        + "Sitemap: "
        + ORIGIN
        + "/sitemap.xml\n",
        media_type="text/plain",
    )


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap():
    paths = [*PUBLIC, *["tools/" + k for k in CATALOG]]
    return Response(
        '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(
            "<url><loc>" + html.escape(ORIGIN + "/" + p) + "</loc></url>" for p in paths
        )
        + "</urlset>",
        media_type="application/xml",
    )


@app.get("/{path:path}", include_in_schema=False)
def shell(path: str, request: Request):
    path = path.rstrip("/")
    private = path in PRIVATE or path.startswith(("payment-status/", "job/"))
    if path == "admin" or path.startswith("admin/"):
        try:
            actor = identity.admin(request)
        except HTTPException as denied:
            if denied.status_code in (401, 403):
                return FileResponse(WEB / "admin-login.html")
            raise
        from .store import audit

        audit("Admin console opened", actor)
        return HTMLResponse((WEB / "admin.html").read_text("utf-8").replace("{{timezone}}", html.escape(config()["application_timezone"], quote=True)).replace("{{administrator}}", html.escape(actor, quote=True)))
    item = (
        CATALOG.get(path.removeprefix("tools/")) if path.startswith("tools/") else None
    )
    if not private and path not in PUBLIC and not item:
        raise HTTPException(404, "Page not found.")
    title = (item["name"] if item else PUBLIC.get(path, "Account")) + " · MRH PDF Hub"
    description = (
        item["description"]
        if item
        else "Merge, split, compress, convert and edit documents with MRHStudio’s PDF toolkit."
    )
    out = (
        (WEB / "index.html")
        .read_text("utf-8")
        .replace("MRH PDF Hub · All Your PDF Tools. One Hub.", html.escape(title))
        .replace(
            "Merge, split, compress, convert and edit documents with MRHStudio’s PDF toolkit.",
            html.escape(description, quote=True),
        )
    )
    if not private:
        out = out.replace(
            "</head>",
            '<link rel="canonical" href="'
            + html.escape(ORIGIN + "/" + path, quote=True)
            + '"></head>',
        )
        schema = {
            "@context": "https://schema.org",
            "@type": "WebApplication",
            "name": item["name"] if item else "MRH PDF Hub",
            "applicationCategory": "BusinessApplication",
            "operatingSystem": "Web browser",
            "url": ORIGIN + "/" + path,
            "publisher": {"@type": "Organization", "name": "MRHStudio"},
        }
        out = out.replace(
            "</head>",
            '<script type="application/ld+json">'
            + json.dumps(schema).replace("<", "\\u003c")
            + "</script></head>",
        )
    return HTMLResponse(out)
