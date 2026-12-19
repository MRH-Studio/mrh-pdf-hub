"""Exercise a guest PDF job through the configured origin."""

import io
import os
import time

import httpx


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
        for _ in range(120):
            state = web.get(job).raise_for_status().json()["state"]
            if state in ("done", "cancelled", "failed"):
                break
            time.sleep(1)
        if state != "done":
            raise RuntimeError("Preview job ended in state " + state)
        pdf = PdfReader(
            io.BytesIO(web.get(job + "/download").raise_for_status().content)
        )
        if len(pdf.pages) != 1 or pdf.pages[0].rotation != 90:
            raise RuntimeError("Preview returned an incorrect rotation")
        print("API, worker and private rotated PDF verified.", flush=True)
        return accepted.json()["id"]


if __name__ == "__main__":
    from app.store import db

    try:
        identifier = verify_pdf(os.environ["PUBLIC_ORIGIN"])
    except httpx.HTTPStatusError as exc:
        raise SystemExit(
            f"PDF Hub smoke check returned HTTP {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise SystemExit("PDF Hub connectivity error " + type(exc).__name__) from None
    if not db.jobs.count_documents({"_id": identifier, "state": "done"}):
        raise RuntimeError("Public PDF job did not run on this deployment")
