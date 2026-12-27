"""Exercise a guest PDF job through the configured origin."""

import io
import os
import time

import httpx


def wait_for_result(web, job):
    # Default processing limit (180s), engine IPC margin and cold queue startup.
    start = time.monotonic()
    previous = None
    while True:
        state = web.get(job).raise_for_status().json()["state"]
        elapsed = time.monotonic() - start
        if state not in ("queued", "running", "done", "failed", "cancelled"):
            raise RuntimeError("Unknown preview job state")
        if previous != state:
            print(f"Preview job {state} after {elapsed:.1f}s", flush=True)
            previous = state
        if state == "done":
            return
        if state in ("cancelled", "failed") or elapsed >= 240:
            raise RuntimeError("Preview job ended in state " + state)
        time.sleep(1 if elapsed < 10 else 3)


def verify_pdf(origin):
    from pypdf import PdfReader, PdfWriter

    with httpx.Client(
        base_url=origin, timeout=12, headers={"X-MRH-Request": "1"}, trust_env=False
    ) as web:
        last = "no response"
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            try:
                response = web.get("/health/ready")
                last = "HTTP " + str(response.status_code)
                if (
                    response.status_code == 200
                    and response.json().get("status") == "ready"
                ):
                    break
            except (httpx.TransportError, ValueError) as exc:
                last = type(exc).__name__
            time.sleep(0.5)
        else:
            raise RuntimeError("PDF Hub readiness timed out, last response " + last)
        page = web.get("/")
        if page.status_code != 200 or "MRH PDF Hub" not in page.text:
            raise RuntimeError(
                "PDF Hub homepage was not served by the configured origin"
            )
        print("Verified PDF Hub homepage and readiness.", flush=True)
        login = web.get("/admin").raise_for_status()
        if 'id="admin-login"' not in login.text or "/assets/admin.css" not in login.text:
            raise RuntimeError("Public origin did not serve the administrator sign-in page")
        if web.get("/api/admin/overview").status_code != 403:
            raise RuntimeError("Anonymous administration request was not denied")
        print("Administrator sign-in and protected API verified.", flush=True)
        web.get("/api/session").raise_for_status()
        writer = PdfWriter()
        writer.add_blank_page(width=240, height=320)
        source = io.BytesIO()
        writer.write(source)
        accepted = web.post(
            "/api/jobs",
            data={"tool": "rotate-pdf", "options": "{}"},
            files={"files": ("preview.pdf", source.getvalue(), "application/pdf")},
        )
        accepted.raise_for_status()
        job = "/api/jobs/" + accepted.json()["id"]
        wait_for_result(web, job)
        pdf = PdfReader(
            io.BytesIO(web.get(job + "/download").raise_for_status().content)
        )
        if len(pdf.pages) != 1 or pdf.pages[0].rotation != 90:
            raise RuntimeError("Preview returned an incorrect rotation")
        print("API, worker and private rotated PDF verified.", flush=True)
        return accepted.json()["id"]


if __name__ == "__main__":
    try:
        identifier = verify_pdf(os.environ["PUBLIC_ORIGIN"])
    except httpx.HTTPStatusError as exc:
        raise SystemExit(
            f"PDF Hub smoke check returned HTTP {exc.response.status_code}: {exc.response.text[:300]}"
        ) from None
    except httpx.HTTPError as exc:
        raise SystemExit("PDF Hub connectivity error " + type(exc).__name__) from None
    # Avoid loading a second FastAPI instance in the API cgroup during processing.
    from app.atlas import connect, settings

    uri, name = settings()
    db = connect(uri)[name]
    if not db.jobs.count_documents({"_id": identifier, "state": "done"}):
        raise RuntimeError("Public PDF job did not run on this deployment")

