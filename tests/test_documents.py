import json
import shutil
import zipfile
from datetime import UTC

import pytest
from PIL import Image
from pypdf import PdfReader

from app.engine import pages, run, validate_input


@pytest.mark.parametrize(
    "slug,opts,expected",
    [
        ("merge-pdf", {}, 6),
        ("split-pdf", {"pages": "1-2,3"}, "zip"),
        ("compress-pdf", {"level": "high", "target_kb": 1}, 3),
        ("remove-pages", {"pages": "2"}, 2),
        ("extract-pages", {"pages": "2"}, 1),
        ("organize-pdf", {"pages": "3,1,2"}, 3),
        ("rotate-pdf", {"angle": 90}, 3),
        ("pdf-to-jpg", {}, "zip"),
        ("add-watermark", {"text": "Review"}, 3),
        ("page-numbers", {}, 3),
        ("pdf-to-word", {}, "office"),
        ("pdf-to-excel", {}, "office"),
        ("pdf-to-powerpoint", {}, "office"),
        ("edit-pdf", {"mode": "annotation", "text": "Note"}, 3),
        ("crop-pdf", {"margin": 12}, 3),
        ("repair-pdf", {}, 3),
        ("sign-pdf", {"text": "Test Reader"}, 3),
        ("compare-pdf", {}, "text"),
        ("pdf-to-markdown", {}, "text"),
        (
            "manual-pdf-redaction",
            {"confirmed": True, "regions": [{"page": 1, "rect": [0, 0, 1, 1]}]},
            3,
        ),
        ("ocr-pdf", {}, 3),
        ("advanced-ocr", {"psm": 6}, 3),
        ("pdf-to-word-ocr", {}, "office"),
        ("pdf-to-excel-ocr", {}, "office"),
        ("pdf-to-powerpoint-ocr", {}, "office"),
    ],
)
def test_documents(pdf, tmp_path, slug, opts, expected):
    if ("ocr" in slug) and not shutil.which("tesseract"):
        pytest.skip("Requires Tesseract.")
    files = [pdf, pdf] if slug in {"merge-pdf", "compare-pdf"} else [pdf]
    output = run(slug, files, opts, tmp_path / "result")
    assert output.stat().st_size > 0
    if isinstance(expected, int):
        doc = PdfReader(output)
        assert len(doc.pages) == expected
        if slug == "manual-pdf-redaction":
            assert not any(p.extract_text() for p in doc.pages)
            from app.engine import document_images

            im, _ = next(document_images(output))
            assert im.getpixel((50, 50)) == (0, 0, 0)
        if slug == "rotate-pdf":
            assert doc.pages[0].rotation == 90
        if slug == "organize-pdf":
            assert "Third page" in doc.pages[0].extract_text()
        if slug == "add-watermark":
            assert "Review" in doc.pages[0].extract_text()
        if slug == "compress-pdf":
            assert output.stat().st_size <= pdf.stat().st_size
    elif slug == "compare-pdf":
        assert output.read_text("utf-8") == "No text differences found."
    elif slug == "pdf-to-markdown":
        assert "## Page 3" in output.read_text("utf-8") and "Third page gamma" in output.read_text("utf-8")
    elif expected in ("office", "zip"):
        with zipfile.ZipFile(output) as z:
            assert z.testzip() is None
            assert (
                "[Content_Types].xml" in z.namelist()
                if expected == "office"
                else len(z.namelist()) >= 2
            )


def test_create_and_flatten_form(pdf, tmp_path):
    created = run(
        "pdf-forms", [pdf], {"mode": "create", "fields": {"Name": "Reader"}},
        tmp_path / "created",
    )
    assert PdfReader(created).get_fields()["Name"]["/V"] == "Reader"
    flattened = run("pdf-forms", [created], {"mode": "flatten"}, tmp_path / "flat")
    doc = PdfReader(flattened)
    assert len(doc.pages) == 3 and not doc.get_fields()
    assert "Reader" in doc.pages[0].extract_text()


def test_passwords_forms_and_images(pdf, tmp_path):
    from reportlab.pdfgen.canvas import Canvas

    protected = run("protect-pdf", [pdf], {"password": "secret"}, tmp_path / "p")
    assert PdfReader(protected).is_encrypted
    with pytest.raises(ValueError):
        run(
            "unlock-pdf",
            [protected],
            {"password": "bad", "authorized": True},
            tmp_path / "bad",
        )
    opened = run(
        "unlock-pdf",
        [protected],
        {"password": "secret", "authorized": True},
        tmp_path / "u",
    )
    assert len(PdfReader(opened).pages) == 3
    form = tmp_path / "input-form.pdf"
    c = Canvas(str(form))
    c.acroForm.textfield(name="Name", x=30, y=50, width=100, height=24)
    c.showPage()
    c.save()
    result = run("pdf-forms", [form], {"fields": {"Name": "Reader"}}, tmp_path / "form")
    assert PdfReader(result).get_fields()["Name"]["/V"] == "Reader"
    image = tmp_path / "scan.png"
    Image.new("RGB", (140, 140), "white").save(image)
    assert (
        len(PdfReader(run("jpg-to-pdf", [image, image], {}, tmp_path / "images")).pages)
        == 2
    )
    if shutil.which("tesseract"):
        assert (
            len(PdfReader(run("scan-to-pdf", [image], {}, tmp_path / "scan")).pages)
            == 1
        )
    html = tmp_path / "file.html"
    html.write_text("<h1>Heading</h1><p>Local content</p>")
    assert (
        "Local content"
        in PdfReader(run("html-to-pdf", [html], {}, tmp_path / "html"))
        .pages[0]
        .extract_text()
    )


@pytest.mark.parametrize("slug", ["word-to-pdf", "excel-to-pdf", "powerpoint-to-pdf"])
def test_office_inputs(slug, tmp_path):
    if slug == "word-to-pdf":
        from docx import Document

        doc = Document()
        doc.add_paragraph("Office fixture")
        src = tmp_path / "document.docx"
        doc.save(src)
    elif slug == "excel-to-pdf":
        from openpyxl import Workbook

        doc = Workbook()
        doc.active["A1"] = "Office fixture"
        src = tmp_path / "document.xlsx"
        doc.save(src)
    else:
        from pptx import Presentation

        doc = Presentation()
        slide = doc.slides.add_slide(doc.slide_layouts[0])
        slide.shapes.title.text = "Office fixture"
        src = tmp_path / "document.pptx"
        doc.save(src)
    validate_input(slug, src, 0, {}, 10)
    if not shutil.which("soffice"):
        pytest.skip("Requires LibreOffice.")
    pages = PdfReader(run(slug, [src], {}, tmp_path / "out")).pages
    assert len(pages) == 1 and "Officefixture" in "".join(pages[0].extract_text().split())


def test_archival_validation(pdf, tmp_path):
    import os

    if not os.getenv("VERAPDF_CLI") and not shutil.which("verapdf"):
        pytest.skip("Requires the veraPDF validator.")
    assert len(PdfReader(run("pdf-to-pdfa", [pdf], {}, tmp_path / "out")).pages) == 3


def test_digital_signature(pdf, tmp_path):
    from datetime import datetime, timedelta

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "MRH test certificate")])
    at = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(123)
        .not_valid_before(at - timedelta(days=1))
        .not_valid_after(at + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    file = tmp_path / "test.p12"
    file.write_bytes(
        pkcs12.serialize_key_and_certificates(
            b"test", key, cert, None, serialization.BestAvailableEncryption(b"fixture")
        )
    )
    output = run(
        "digital-signature", [pdf, file], {"password": "fixture"}, tmp_path / "signed"
    )
    report = run(
        "digital-signature", [output], {"mode": "verify"}, tmp_path / "verified"
    )
    row = json.loads(report.read_text())[0]
    assert row["intact"] and row["cryptographically_valid"] and not row["trusted"]


def test_native_timeout_stops_child(tmp_path):
    import sys

    import psutil

    from app.engine import external

    marker = tmp_path / "native-child.pid"
    fixture = (
        "import subprocess,sys,time; from pathlib import Path; "
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(90)']); "
        "Path(sys.argv[1]).write_text(str(child.pid)); time.sleep(90)"
    )
    with pytest.raises(ValueError, match="timed out"):
        external(sys.executable, ["-c", fixture, str(marker)], timeout=4)
    pid = int(marker.read_text())
    if psutil.pid_exists(pid):
        assert psutil.Process(pid).status() == psutil.STATUS_ZOMBIE


def test_bounded_page_selection():
    for value in ("0", "19", "1-99999999", "2-1", "1,1"):
        with pytest.raises(ValueError):
            pages(value, 5)
