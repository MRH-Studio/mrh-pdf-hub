import os
import socket
import threading
import time
from pathlib import Path


def test_desktop_mobile_and_guest_job(database, pdf, monkeypatch):
    import uvicorn
    from playwright.sync_api import expect, sync_playwright

    from app import identity, main
    from app.worker import process

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    monkeypatch.setattr(main, "ORIGIN", origin)
    monkeypatch.setattr(identity, "ORIGIN", origin)
    server = uvicorn.Server(
        uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    try:
        with sync_playwright() as pw:
            binary = os.getenv("BROWSER_EXECUTABLE")
            edge = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
            browser = pw.chromium.launch(
                executable_path=binary or (str(edge) if edge.exists() else None),
                headless=True,
            )
            tab = browser.new_page(viewport={"width": 1672, "height": 941})
            errors = []
            tab.on("pageerror", lambda e: errors.append(str(e)))
            tab.goto(origin)
            expect(
                tab.get_by_role("heading", name="All Your PDF Tools. One Hub.")
            ).to_be_visible()
            tab.wait_for_load_state("networkidle")
            assert tab.locator(".quick").count() == 5
            assert tab.locator(".tile").count() == 13
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            shots = Path(".private/qa")
            shots.mkdir(parents=True, exist_ok=True)
            tab.screenshot(path=str(shots / "desktop.png"), full_page=True)
            tab.get_by_role("button", name="Open All Tools menu").focus()
            tab.keyboard.press("Enter")
            expect(tab.locator(".mega")).to_be_visible()
            assert tab.locator(".mega .menu-item").count() == 44
            tab.keyboard.press("Escape")
            tab.get_by_role(
                "textbox", name="Search tools"
            ).count()  # Native search input also supports keyboard navigation.
            tab.locator("#search").fill("watermark")
            expect(tab.locator(".result").first).to_contain_text("Watermark")
            tab.keyboard.press("Escape")
            tab.get_by_role("link", name="Help", exact=True).click()
            expect(tab).to_have_url(origin + "/login?next=%2Fhelp")
            tab.goto(origin + "/tools?category=Security")
            expect(tab.locator(".tool-card").first).to_be_visible()
            from app.store import CATALOG

            assert tab.locator(".tool-card").count() == sum(
                t["category"] == "Security" for t in CATALOG.values()
            )
            tab.goto(origin + "/compress")
            tab.wait_for_load_state("networkidle")
            tab.locator("#picked").set_input_files(str(pdf))
            expect(tab.locator(".files")).to_contain_text("sample.pdf")
            tab.locator("#operation").get_by_role("button", name="Compress PDF").click()
            for _ in range(100):
                job = database.jobs.find_one(
                    {"tool": "compress-pdf", "state": "queued"}
                )
                if job:
                    break
                time.sleep(0.08)
            assert job
            process(job["_id"])
            expect(
                tab.get_by_role("link", name="Download compressed.pdf")
            ).to_be_visible(timeout=20000)
            with tab.expect_download() as download:
                tab.get_by_role("link", name="Download compressed.pdf").click()
            assert download.value.suggested_filename == "compressed.pdf"
            for width in (320, 360, 390, 768, 1024, 1440):
                tab.set_viewport_size({"width": width, "height": 850})
                tab.goto(origin)
                tab.wait_for_load_state("networkidle")
                assert tab.evaluate(
                    "document.documentElement.scrollWidth<=innerWidth"
                ), width
                if width == 390:
                    tab.screenshot(path=str(shots / "mobile.png"), full_page=True)
                    tab.get_by_role("button", name="Open navigation").click()
                    expect(tab.locator(".mobile-panel")).to_be_visible()
                    tab.keyboard.press("Escape")
            from app.identity import unseal
            from app.store import uid
            email = uid() + "@example.invalid"
            password = "Browser#12ab"
            tab.goto(origin + "/signup")
            tab.get_by_label("Full name").fill("Browser Reader")
            tab.get_by_label("Email address").fill(email)
            tab.get_by_label("New password", exact=True).fill(password)
            tab.get_by_label("Confirm password", exact=True).fill(password)
            tab.locator("#auth button[type=submit]").click()
            expect(tab.locator("#auth .status")).to_contain_text("verification email")
            token = unseal(database.outbox.find_one({"to": email})["body"]).split("#token=")[1]
            tab.goto(origin + "/verify#token=" + token)
            tab.locator("#auth button[type=submit]").click()
            expect(tab.locator("#auth .status")).to_contain_text("Email verified")
            tab.goto(origin + "/help")
            expect(tab).to_have_url(origin + "/login?next=%2Fhelp")
            tab.get_by_label("Email address").fill(email)
            tab.get_by_label("Password", exact=True).fill(password)
            tab.locator("#auth button[type=submit]").click()
            expect(tab.get_by_role("heading",name="Help & support")).to_be_visible()
            tab.goto(origin + "/dashboard")
            expect(tab.get_by_text("10 of 10 jobs remaining today", exact=False)).to_be_visible()
            expect(tab.get_by_text("Up to 5 files per job", exact=False)).to_be_visible()
            tab.goto(origin + "/help")
            tab.locator("#ticket textarea").fill("Could you help with my document?")
            tab.locator("#ticket button[type=submit]").click()
            expect(tab.locator("summary").filter(has_text="Open")).to_be_visible()
            tab.goto(origin + "/workflows/builder")
            tab.locator("#wf-name").fill("Browser workflow")
            tab.locator("#save").click()
            expect(tab.locator("#notice")).to_contain_text("Workflow saved")
            tab.goto(origin + "/workflows")
            expect(tab.get_by_text("Browser workflow",exact=True)).to_be_visible()
            for slug, item in CATALOG.items():
                tab.goto(origin + "/tools/" + slug)
                if slug == "automated-workflows":
                    expect(tab.locator("#wf-name")).to_be_visible()
                else:
                    expect(tab.locator("#operation button[type=submit]")).to_have_text(item["name"])
                    expect(tab.locator("#picked")).to_be_attached()
            # Reuse the verified native login. Neither the role nor the allowlist alone suffices.
            assert tab.request.get(origin + "/api/admin/overview").status == 403
            database.admin_users.insert_one({"_id": email, "enabled": True, "role": "super_admin"})
            assert tab.request.get(origin + "/api/admin/overview").status == 403
            monkeypatch.setenv("ADMIN_EMAILS", email)
            database.settings.update_one({"_id": "site"}, {"$set": {"maintenance": True}})
            try:
                tab.context.clear_cookies()
                tab.goto(origin + "/admin")
                tab.get_by_label("Email", exact=True).fill(email)
                tab.get_by_label("Password", exact=True).fill(password)
                tab.locator("#admin-login button[type=submit]").click()
                expect(tab).to_have_url(origin + "/admin")
            finally:
                database.settings.update_one({"_id": "site"}, {"$set": {"maintenance": False}})
            tab.reload()
            sections = tab.locator("[data-section]")
            expect(sections.first).to_be_visible()
            names = sections.all_text_contents()
            assert len(names) == 19
            for name in names:
                tab.get_by_role("button", name=name, exact=True).click()
                expect(tab.locator("#main h1")).to_have_text(name)
                expect(tab.locator("#admin-body").locator("form, .metric-grid").first).to_be_visible(timeout=20000)
            tab.get_by_role("button", name="Announcements", exact=True).click()
            announcement = tab.locator('[name="announcement"]')
            expect(announcement).to_be_visible()
            initial = announcement.input_value()
            announcement.fill("Release fixture announcement")
            tab.locator("#settings button[type=submit]").click()
            expect(tab.locator("#notice")).to_have_text("Saved. New requests use the updated settings.")
            assert database.settings.find_one({"_id":"site"})["announcement"] == "Release fixture announcement"
            database.settings.update_one({"_id":"site"},{"$set":{"announcement":initial}})
            tab.set_viewport_size({"width": 320, "height": 680})
            tab.get_by_role("button", name="Switch to dark theme").click()
            tab.reload()
            expect(tab.locator("body")).to_have_attribute("data-theme", "dark")
            for name in names:
                tab.get_by_role("button", name="Toggle sidebar").click()
                tab.locator("#mobile-nav").get_by_role("button", name=name, exact=True).click()
                expect(tab.locator("#admin-body .card").first).to_be_visible()
                assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            tab.get_by_role("button", name="Search administration").click()
            tab.get_by_label("Search sections or records").fill("merge")
            tab.get_by_role("button", name="Search Tools Management", exact=True).click()
            expect(tab.locator("#filter [name=q]")).to_have_value("merge")
            tab.locator("[data-row]").first.click()
            expect(tab.locator("#record-action")).to_be_visible()
            assert tab.locator("#drawer").evaluate("d => d.scrollWidth <= d.clientWidth")
            tab.keyboard.press("Escape")
            assert not errors, errors
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=8)
