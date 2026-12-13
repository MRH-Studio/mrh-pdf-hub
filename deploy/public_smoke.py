"""Exercise a guest PDF job through the configured origin."""

import io
import os
import time

import httpx


def verify_pdf(origin):
    from pypdf import PdfReader, PdfWriter

    with httpx.Client(
        base_url=origin, headers={"X-MRH-Request": "1"}, trust_env=False
    ) as web:
        for _ in range(120):
            try:
                if web.get("/health/ready").status_code == 200:
                    break
            except httpx.ConnectError:
                pass
            time.sleep(0.5)
        else:
            raise RuntimeError("PDF Hub readiness timed out")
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

    identifier = verify_pdf(os.environ["PUBLIC_ORIGIN"])
    if not db.jobs.count_documents({"_id": identifier, "state": "done"}):
        raise RuntimeError("Public PDF job did not run on this deployment")
