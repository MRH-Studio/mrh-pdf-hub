import io
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from .engine import (
    OFFICE,
    archive,
    document_images,
    external,
    need,
    verified_image,
    write_pdf,
)


def office_export(tool, texts, tables, folder, figures=None):
    if tool.startswith("pdf-to-word"):
        from docx import Document

        doc = Document()
        for i, text in enumerate(texts):
            if i:
                doc.add_page_break()
            doc.add_paragraph(text or "")
            if figures:
                from docx.shared import Inches

                for image, width in figures[i]:
                    doc.add_picture(image, width=Inches(min(6.2, width / 72)))
            for table in tables[i]:
                cols = max(map(len, table), default=0)
                if cols:
                    obj = doc.add_table(rows=0, cols=cols)
                    for row in table:
                        cells = obj.add_row().cells
                        for n, v in enumerate(row):
                            cells[n].text = str(v or "")
        file = folder / "document.docx"
        doc.save(file)
    elif tool.startswith("pdf-to-excel"):
        from openpyxl import Workbook

        book = Workbook()
        book.remove(book.active)
        for i, text in enumerate(texts):
            sheet = book.create_sheet(f"Page {i + 1}")
            for row in [row for table in tables[i] for row in table] or [
                [v] for v in text.splitlines()
            ]:
                sheet.append(
                    [
                        ("'" + str(v))
                        if str(v).startswith(("=", "+", "-", "@"))
                        else str(v or "")
                        for v in row
                    ]
                )
        file = folder / "document.xlsx"
        book.save(file)
    else:
        from pptx import Presentation
        from pptx.util import Inches

        pres = Presentation()
        for text in texts:
            slide = pres.slides.add_slide(pres.slide_layouts[6])
            frame = slide.shapes.add_textbox(
                Inches(0.4),
                Inches(0.4),
                pres.slide_width - Inches(0.8),
                pres.slide_height - Inches(0.8),
            ).text_frame
            frame.word_wrap = True
            frame.text = text
        file = folder / "document.pptx"
        pres.save(file)
    return file


def ocr(tool, files, opts, folder):
    lang = opts.get("language", "eng")
    need(lang in ("eng", "hin", "eng+hin"), "Choose English, Hindi or both.")
    mode = str(opts.get("psm", 3))
    need(mode in ("3", "4", "6", "11"), "Unsupported OCR layout.")
    source = (
        (verified_image(f) for f in files)
        if tool == "scan-to-pdf"
        else (im for im, _ in document_images(files[0], 200))
    )
    writer = PdfWriter()
    texts = []
    for i, im in enumerate(source):
        image = folder / f"scan-{i}.png"
        im.save(image, dpi=(200, 200))
        base = folder / f"text-{i}"
        external("tesseract", [image, base, "-l", lang, "--psm", mode, "pdf", "txt"])
        texts.append(base.with_suffix(".txt").read_text("utf-8").strip())
        writer.append(base.with_suffix(".pdf"))
    if tool.endswith("-ocr") and tool != "advanced-ocr":
        return office_export(tool, texts, [[] for _ in texts], folder)
    return write_pdf(writer, folder / "searchable.pdf")


def convert(tool, files, opts, folder, max_pages):
    output = folder / "document.pdf"
    if tool in OFFICE:
        src = folder / ("original" + OFFICE[tool][1])
        shutil.copyfile(files[0], src)
        # LibreOffice creates deeply nested files in a new profile. On Windows
        # a short, private temporary path also works for deeply nested jobs.
        filters = {"word-to-pdf": "writer", "excel-to-pdf": "calc", "powerpoint-to-pdf": "impress"}
        with TemporaryDirectory(prefix="mrh-lo-", dir=None if os.name == "nt" else folder) as profile:
            template = os.getenv("MRH_OFFICE_TEMPLATE")
            if template:
                shutil.copytree(template, profile, dirs_exist_ok=True)
            external(
                "soffice",
                [
                    "-env:UserInstallation=" + Path(profile).resolve().as_uri(),
                    "--headless",
                    "--nologo",
                    "--nodefault",
                    "--nofirststartwizard",
                    "--norestore",
                    "--convert-to",
                    "pdf:" + filters[tool] + "_pdf_Export",
                    "--outdir",
                    folder.resolve(),
                    src.resolve(),
                ],
                timeout=180,
                env=dict(os.environ, SAL_DISABLE_OPENCL="1", SAL_DISABLESKIA="1"),
            )
        output = folder / "original.pdf"
        need(
            output.exists() and len(PdfReader(output).pages) <= max_pages,
            "Conversion failed or exceeded the page limit.",
        )
    elif tool == "jpg-to-pdf":
        c = Canvas(str(output))
        for f in files:
            im = verified_image(f)
            scale = min(1, 1440 / max(im.size))
            w, h = im.width * scale, im.height * scale
            c.setPageSize((w, h))
            c.drawImage(ImageReader(im), 0, 0, w, h)
            c.showPage()
        c.save()
    elif tool == "pdf-to-jpg":
        outputs = []
        for i, (im, _) in enumerate(document_images(files[0]), 1):
            file = folder / f"page-{i}.jpg"
            im.save(file, quality=90)
            outputs.append(file)
        return archive(outputs, folder / "pages.zip")
    elif tool == "pdf-to-powerpoint":
        from pptx import Presentation

        pres = Presentation()
        for im, (w, h) in document_images(files[0]):
            buf = io.BytesIO()
            im.save(buf, "PNG")
            buf.seek(0)
            slide = pres.slides.add_slide(pres.slide_layouts[6])
            scale = min(pres.slide_width / w, pres.slide_height / h)
            width, height = int(w * scale), int(h * scale)
            slide.shapes.add_picture(
                buf,
                (pres.slide_width - width) // 2,
                (pres.slide_height - height) // 2,
                width,
                height,
            )
        output = folder / "slides.pptx"
        pres.save(output)
    elif tool in ("pdf-to-word", "pdf-to-excel"):
        import pdfplumber

        with pdfplumber.open(files[0]) as pdf:
            figures = []
            if tool == "pdf-to-word":
                rendered = document_images(files[0], 100)
                for page, (im, (w, h)) in zip(pdf.pages, rendered):
                    drawings = []
                    for item in page.images[:40]:
                        box = (
                            max(0, int(item["x0"] * im.width / w)),
                            max(0, int(item["top"] * im.height / h)),
                            min(im.width, int(item["x1"] * im.width / w)),
                            min(im.height, int(item["bottom"] * im.height / h)),
                        )
                        if box[2] > box[0] and box[3] > box[1]:
                            image = (
                                folder / f"image-{page.page_number}-{len(drawings)}.jpg"
                            )
                            im.crop(box).save(image, "JPEG", quality=85)
                            drawings.append((str(image), item["width"]))
                    figures.append(drawings)
            return office_export(
                tool,
                [p.extract_text() or "" for p in pdf.pages],
                [p.extract_tables() for p in pdf.pages],
                folder,
                figures,
            )
    elif tool == "html-to-pdf":
        from bs4 import BeautifulSoup
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

        doc = BeautifulSoup(files[0].read_text("utf-8"), "html.parser")
        for el in doc(["script", "style", "iframe", "object", "link"]):
            el.decompose()
        styles = getSampleStyleSheet()
        story = []
        for element in doc.find_all(["h1", "h2", "h3", "p", "li", "tr", "pre"]):
            text = element.get_text(" ", strip=True)
            if text:
                style = "Heading2" if element.name.startswith("h") else "BodyText"
                story.extend([Paragraph(escape(text), styles[style]), Spacer(1, 5)])
        SimpleDocTemplate(str(output)).build(
            story
            or [Paragraph(escape(doc.get_text(" ", strip=True)), styles["BodyText"])]
        )
        need(
            len(PdfReader(output).pages) <= max_pages,
            "Converted output exceeds page limit.",
        )
    elif tool == "pdf-to-markdown":
        output = folder / "document.md"
        output.write_text(
            "\n\n".join(
                f"## Page {i + 1}\n\n{p.extract_text() or ''}"
                for i, p in enumerate(PdfReader(files[0]).pages)
            ),
            "utf-8",
        )
    elif tool == "pdf-to-pdfa":
        from .archival import archival

        return archival(files[0], folder)
    else:
        raise ValueError("Unsupported operation.")
    return output


def sign_certificate(files, opts, folder):
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign import signers
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko_certvalidator import ValidationContext

    if opts.get("mode") == "verify":
        with files[0].open("rb") as f:
            signatures = PdfFileReader(f).embedded_signatures
            need(signatures, "No certificate signatures found.")
            reports = []
            for signature in signatures:
                from pyhanko.keys import load_certs_from_pemder

                bundle = os.getenv("SIGNATURE_TRUST_BUNDLE")
                roots = list(load_certs_from_pemder([bundle])) if bundle else []
                context = ValidationContext(trust_roots=roots, allow_fetching=False)
                result = validate_pdf_signature(
                    signature,
                    signer_validation_context=context,
                    ts_validation_context=context,
                )
                reports.append(
                    {
                        "field": signature.field_name,
                        "intact": result.intact,
                        "cryptographically_valid": result.valid,
                        "trusted": result.trusted,
                    }
                )
        file = folder / "verification.json"
        file.write_text(json.dumps(reports, indent=2), "utf-8")
        return file
    need(len(files) == 2, "Add a PKCS#12 certificate after the PDF.")
    signer = signers.SimpleSigner.load_pkcs12(
        str(files[1]), passphrase=opts.get("password", "").encode()
    )
    need(signer, "Certificate or password is invalid.")
    output = folder / "signed.pdf"
    with files[0].open("rb") as src, output.open("wb") as dest:
        signers.sign_pdf(
            IncrementalPdfFileWriter(src),
            signers.PdfSignatureMetadata(field_name="MRHSignature"),
            signer=signer,
            output=dest,
        )
    return output
