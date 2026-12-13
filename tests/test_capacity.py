"""Exercise the real scheduler with independent authenticated users in the fixture database."""

import io
import json
import math
import os
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from pathlib import Path

import psutil
from fastapi import Response
from fastapi.testclient import TestClient
from pypdf import PdfReader


def office_inputs(folder):
    from docx import Document
    from openpyxl import Workbook
    from pptx import Presentation

    word = Document()
    word.add_paragraph("Capacity fixture")
    sheet = Workbook()
    sheet.active["A1"] = "Capacity fixture"
    slides = Presentation()
    slides.slides.add_slide(
        slides.slide_layouts[0]
    ).shapes.title.text = "Capacity fixture"
    inputs = []
    for tool, suffix, doc in (
        ("word", "docx", word),
        ("excel", "xlsx", sheet),
        ("powerpoint", "pptx", slides),
    ):
        file = folder / ("sample." + suffix)
        doc.save(file)
        inputs.append((tool + "-to-pdf", file))
    return inputs


def test_worker_capacity(database, user, pdf, tmp_path):
    from app.identity import COOKIE, issue
    from app.main import app
    from app.store import now, uid

    levels = [int(n) for n in os.getenv("MRH_LOAD_LEVELS", "1,5").split(",")]
    assert levels == sorted(set(levels)) and all(
        n in (1, 5, 10, 25, 50) for n in levels
    )
    cases = [[("rotate-pdf", pdf)] * n for n in levels]
    if os.getenv("MRH_BENCH_OFFICE") == "1":
        cases.append(office_inputs(tmp_path))
    report = []
    env = os.environ.copy()
    stop = tmp_path / "stop-worker"
    env["MRH_WORKER_STOP_FILE"] = str(stop)
    if not os.getenv("MRH_TEST_REDIS_URL"):
        env["PREVIEW_QUEUE"] = "mongo"
    heartbeat = {"_id": "worker", "seen": {"$gte": now()}}
    with subprocess.Popen(
        [sys.executable, "-m", "app.worker"],
        env=env,
        start_new_session=os.name == "posix",
    ) as proc:
        try:
            start = time.monotonic()
            for _ in range(2400):
                if database.health.find_one(heartbeat):
                    break
                assert proc.poll() is None
                time.sleep(0.1)
            assert database.health.find_one(heartbeat), "Worker startup timed out"
            startup = time.monotonic() - start
            for inputs in cases:
                clients = []
                for _tool, _file in inputs:
                    owner = {**user, "_id": uid(), "email": uid() + "@example.invalid"}
                    database.users.insert_one(owner)
                    response = Response()
                    issue(response, owner)
                    cookie = SimpleCookie(response.headers["set-cookie"])[COOKIE].value
                    clients.append(
                        TestClient(
                            app,
                            headers={"X-MRH-Request": "1"},
                            cookies={COOKIE: cookie},
                            client=(uid(), 50000),
                        )
                    )
                began = time.monotonic()
                barrier = threading.Barrier(len(inputs))

                def submit(item, barrier=barrier):
                    client, (tool, file) = item
                    body = file.read_bytes()
                    barrier.wait(timeout=60)
                    before = time.monotonic()
                    res = client.post(
                        "/api/jobs",
                        data={"tool": tool, "options": "{}"},
                        files={"files": (file.name, body)},
                    )
                    assert res.status_code == 202, (tool, res.status_code)
                    return res.json()["id"], time.monotonic() - before

                try:
                    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
                        submissions = list(
                            pool.map(submit, zip(clients, inputs, strict=True))
                        )
                    ids = [s[0] for s in submissions]
                    peak_rss = 0
                    peak_disk = 0
                    cpu_seconds = {}
                    host = psutil.Process(proc.pid)
                    for _ in range(2400):
                        assert proc.poll() is None
                        jobs = list(database.jobs.find({"_id": {"$in": ids}}))
                        rss = 0
                        for child in [host, *host.children(recursive=True)]:
                            try:
                                rss += child.memory_info().rss
                                cpu = child.cpu_times()
                                cpu_seconds[child.pid] = cpu.user + cpu.system
                            except (psutil.AccessDenied, psutil.NoSuchProcess):
                                continue
                        peak_rss = max(peak_rss, rss)
                        disk = 0
                        for row in jobs:
                            for path in (Path(env["DATA_ROOT"]) / row["base"]).rglob(
                                "*"
                            ):
                                try:
                                    if path.is_file():
                                        disk += path.stat().st_size
                                except FileNotFoundError:
                                    continue
                        peak_disk = max(peak_disk, disk)
                        if all(
                            j["state"] in ("done", "failed", "cancelled") for j in jobs
                        ):
                            break
                        time.sleep(0.25)
                    by_id = {j["_id"]: j for j in jobs}
                    completed = sum(j["state"] == "done" for j in jobs)
                    elapsed = time.monotonic() - began
                    records = []
                    for client, (tool, _file), (identifier, latency) in zip(
                        clients, inputs, submissions, strict=True
                    ):
                        job = by_id[identifier]
                        records.append(
                            {
                                "tool": tool,
                                "submit_s": round(latency, 3),
                                "state": job["state"],
                                "queue_s": round(
                                    (job["started"] - job["created"]).total_seconds(), 3
                                )
                                if job.get("started")
                                else None,
                                "processing_s": round(
                                    (job["finished"] - job["started"]).total_seconds(),
                                    3,
                                )
                                if job.get("finished") and job.get("started")
                                else None,
                            }
                        )
                        if job["state"] == "done":
                            result = client.get("/api/jobs/" + identifier + "/download")
                            assert result.status_code == 200
                            pages = PdfReader(io.BytesIO(result.content)).pages
                            if tool == "rotate-pdf":
                                assert pages[0].rotation == 90
                            else:
                                assert "Capacityfixture" in "".join(
                                    pages[0].extract_text().split()
                                )
                    report.append(
                        {
                            "users": len(inputs),
                            "elapsed_s": round(elapsed, 2),
                            "completed": completed,
                            "errors": len(inputs) - completed,
                            "host_cpu_count": os.cpu_count(),
                            "slots": database.health.find_one({"_id": "worker"})[
                                "slots"
                            ],
                            "peak_worker_tree_rss_mb": round(peak_rss / 1e6, 2),
                            "peak_job_disk_mb": round(peak_disk / 1e6, 3),
                            "sampled_worker_cpu_s": round(sum(cpu_seconds.values()), 2),
                            "startup_s": round(startup, 2),
                            "p95_submit_s": sorted(r["submit_s"] for r in records)[
                                math.ceil(0.95 * len(records)) - 1
                            ],
                            "jobs": records,
                        }
                    )
                    output = Path(
                        os.getenv("MRH_BENCH_REPORT", ".private/capacity-results.json")
                    )
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_text(json.dumps(report, indent=2), "utf-8")
                    assert completed == len(inputs), records
                finally:
                    for client in clients:
                        client.close()
        finally:
            stop.touch()
            if proc.poll() is None:
                try:
                    proc.wait(timeout=200)
                except subprocess.TimeoutExpired:
                    if os.name == "nt":
                        from app.supervise import stop_windows_tree

                        stop_windows_tree(proc)
                    else:
                        os.killpg(proc.pid, signal.SIGTERM)
                        proc.wait(timeout=30)
                    raise
