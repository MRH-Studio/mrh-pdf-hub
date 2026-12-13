"""Local document transformations. All input paths are assigned by the job service."""

import difflib
import io
import math
import re
import shutil
import subprocess
import zipfile

import pikepdf
import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageOps
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

Image.MAX_IMAGE_PIXELS = 24_000_000
OFFICE = {
    "word-to-pdf": ("word/document.xml", ".docx"),
    "excel-to-pdf": ("xl/workbook.xml", ".xlsx"),
    "powerpoint-to-pdf": ("ppt/presentation.xml", ".pptx"),
}
IMAGES = {"jpg-to-pdf", "scan-to-pdf"}
PAGE_TOOLS = {
    "split-pdf",
    "remove-pages",
    "extract-pages",
    "organize-pdf",
    "rotate-pdf",
}
OVERLAYS = {"edit-pdf", "add-watermark", "page-numbers", "sign-pdf"}
OCR = {
    "ocr-pdf",
    "scan-to-pdf",
    "advanced-ocr",
    "pdf-to-word-ocr",
    "pdf-to-excel-ocr",
    "pdf-to-powerpoint-ocr",
}
CHAIN = {
    "merge-pdf",
    "compress-pdf",
    "remove-pages",
    "extract-pages",
    "organize-pdf",
    "rotate-pdf",
    "add-watermark",
    "page-numbers",
    "protect-pdf",
    "crop-pdf",
    "repair-pdf",
}
AI = {
    "ai-pdf-summarizer",
    "ai-pdf-translator",
    "ai-chat-with-pdf",
    "ai-data-extraction",
    "ai-smart-split",
    "ai-smart-redaction",
}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def pages(expression, count):
    if not expression or expression == "all":
        return list(range(count))
    result = []
    for part in str(expression).split(","):
        match = re.fullmatch(r"\s*(\d+)(?:\s*-\s*(\d+))?\s*", part)
        need(match, "Use page numbers or ranges such as 1,3-5.")
        first, last = int(match[1]), int(match[2] or match[1])
        need(1 <= first <= last <= count, "A selected page is outside the document.")
        result.extend(range(first - 1, last))
        need(len(result) <= count, "Select each page at most once.")
    need(len(set(result)) == len(result), "Duplicate pages are not allowed.")
    return result


def verified_image(path):
    from PIL import UnidentifiedImageError

    formats = ("PNG", "JPEG", "WEBP")
    try:
        with Image.open(path, formats=formats) as im:
            need(im.width * im.height <= Image.MAX_IMAGE_PIXELS,
                 "Use a smaller PNG, JPG or WebP image.")
            im.verify()
        with Image.open(path, formats=formats) as im:
            return ImageOps.exif_transpose(im).convert("RGB")
    except UnidentifiedImageError as exc:
        raise ValueError("Use a valid PNG, JPG or WebP image.") from exc


def validate_input(tool, path, index, opts, max_pages):
    if tool in OFFICE:
        with zipfile.ZipFile(path) as z:
            members = z.infolist()
            need(
                len(members) < 5000 and sum(e.file_size for e in members) < 128_000_000,
                "Office archive exceeds safe expansion limits.",
            )
            need(
                OFFICE[tool][0] in z.namelist()
                and "[Content_Types].xml" in z.namelist(),
                "Upload the corresponding modern Office file.",
            )
            need(
                not any(
                    "vbaproject" in e.filename.lower()
                    or "/embeddings/" in e.filename.lower()
                    for e in members
                ),
                "Embedded objects and macros are unsupported.",
            )
            for e in members:
                if e.filename.endswith(".rels"):
                    from defusedxml.ElementTree import fromstring

                    need(
                        not any(
                            n.get("TargetMode") == "External"
                            and not n.get("Type", "").endswith("/hyperlink")
                            for n in fromstring(z.read(e))
                        ),
                        "Externally linked Office resources are unsupported.",
                    )
        return 0
    if tool in IMAGES or (index == 1 and tool in OVERLAYS):
        verified_image(path)
        return 1 if tool in IMAGES else 0
    if tool == "digital-signature" and index == 1:
        return 0
    if tool == "html-to-pdf":
        content = path.read_text("utf-8")
        need("<" in content and ">" in content, "Upload a UTF-8 HTML document.")
        return 0
    with path.open("rb") as f:
        need(b"%PDF-" in f.read(1024), "Expected a PDF file.")
    if tool == "repair-pdf":
        with pikepdf.open(path, attempt_recovery=True) as pdf:
            return len(pdf.pages)
    reader = PdfReader(path)
    if reader.is_encrypted:
        need(
            tool == "unlock-pdf"
            and opts.get("authorized") is True
            and reader.decrypt(opts.get("password", "")),
            "A valid password and authorization are required.",
        )
    count = len(reader.pages)
    need(0 < count <= max_pages, "The PDF exceeds the page limit or has no pages.")
    return count


def document_images(path, dpi=144):
    document = pdfium.PdfDocument(str(path))
    try:
        for page in document:
            try:
                w, h = page.get_size()
                scale = min(dpi / 72, math.sqrt(16_000_000 / max(1, w * h)))
                bitmap = page.render(scale=scale)
                try:
                    yield bitmap.to_pil().convert("RGB"), (w, h)
                finally:
                    bitmap.close()
            finally:
                page.close()
    finally:
        document.close()


def write_pdf(writer, path):
    with path.open("wb") as f:
        writer.write(f)
    return path


def archive(files, output):
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        for file in files:
            z.write(file, file.name)
    return output


def external(program, args, timeout=120, env=None):
    executable = shutil.which(program)
    need(executable, f"{program} is unavailable on this worker.")
    command = [executable, *map(str, args)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env) as proc:
        try:
            output, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            from .supervise import stop_native_tree

            stop_native_tree(proc)
            raise ValueError(f"{program} timed out while processing this document.") from None
        need(proc.returncode == 0, f"{program} could not process this document.")
        return output


def page_operation(tool, files, opts, folder):
    writer = PdfWriter()
    if tool == "merge-pdf":
        need(len(files) >= 2, "Choose at least two PDFs.")
        for file in files:
            writer.append(file, import_outline=False)
    else:
        reader = PdfReader(files[0])
        selected = pages(opts.get("pages"), len(reader.pages))
        if tool == "split-pdf":
            ranges = str(opts.get("pages") or "").split(",")
            groups = (
                [pages(s, len(reader.pages)) for s in ranges]
                if opts.get("pages") not in (None, "", "all")
                else [[i] for i in selected]
            )
            outputs = []
            for n, group in enumerate(groups, 1):
                part = PdfWriter()
                for i in group:
                    part.add_page(reader.pages[i])
                outputs.append(write_pdf(part, folder / f"part-{n}.pdf"))
            return archive(outputs, folder / "split.zip")
        if tool == "remove-pages":
            selected = [i for i in range(len(reader.pages)) if i not in selected]
        if tool == "rotate-pdf":
            angle = int(opts.get("angle", 90))
            need(angle in {90, 180, 270}, "Rotation must be 90, 180 or 270 degrees.")
            for i, page in enumerate(reader.pages):
                writer.add_page(page.rotate(angle) if i in selected else page)
        else:
            need(selected, "At least one page must remain.")
            for i in selected:
                writer.add_page(reader.pages[i])
    return write_pdf(writer, folder / "document.pdf")


def overlay(tool, files, opts, folder):
    writer = PdfWriter(clone_from=files[0])
    selected = set(pages(opts.get("pages"), len(writer.pages)))
    replaced = 0
    for i, page in enumerate(writer.pages):
        if i in selected:
            if tool == "edit-pdf" and opts.get("mode") == "replace text":
                replaced += replace_text(page, opts)
                continue
            if page.rotation:
                page.transfer_rotation_to_content()
            w, h = map(float, (page.mediabox.width, page.mediabox.height))
            stream = io.BytesIO()
            c = Canvas(stream, pagesize=(w, h))
            size = max(
                6,
                min(120, int(opts.get("size", 28 if tool == "add-watermark" else 14))),
            )
            x, y = float(opts.get("x", 36)), float(opts.get("y", 48))
            c.setFont("Helvetica-Oblique" if tool == "sign-pdf" else "Helvetica", size)
            if tool == "page-numbers":
                label = (
                    str(opts.get("format", "{page} / {total}"))
                    .replace("{page}", str(i + int(opts.get("start", 1))))
                    .replace("{total}", str(len(writer.pages)))
                )
                c.drawCentredString(w / 2, y, label[:120])
            elif len(files) > 1:
                c.drawImage(
                    ImageReader(verified_image(files[1])),
                    x,
                    y,
                    width=min(w, 160),
                    height=min(h, 100),
                    preserveAspectRatio=True,
                )
            elif tool == "add-watermark":
                c.setFillAlpha(0.32)
                c.translate(w / 2, h / 2)
                c.rotate(32)
                need(opts.get("text"), "Enter watermark text or add an image.")
                c.drawCentredString(0, 0, str(opts["text"])[:240])
            elif tool == "edit-pdf" and opts.get("mode") in (
                "rectangle",
                "ellipse",
                "drawing",
            ):
                if opts["mode"] == "drawing":
                    points = opts.get("points", [])
                    need(2 <= len(points) <= 1000, "Provide 2–1000 drawing points.")
                    path = c.beginPath()
                    path.moveTo(*map(float, points[0]))
                    for point in points[1:]:
                        path.lineTo(*map(float, point))
                    c.drawPath(path)
                else:
                    width, height = map(
                        float, (opts.get("width", 100), opts.get("height", 50))
                    )
                    if opts["mode"] == "ellipse":
                        c.ellipse(x, y, x + width, y + height)
                    else:
                        c.rect(x, y, width, height)
            elif tool == "edit-pdf" and opts.get("mode") == "annotation":
                from pypdf.annotations import Text

                writer.add_annotation(
                    i,
                    Text(
                        rect=(x, y, x + 22, y + 22),
                        text=str(opts.get("text", ""))[:2000],
                    ),
                )
                continue
            else:
                need(opts.get("text"), "Enter text or add a signature image.")
                c.drawString(x, y, str(opts["text"])[:1800])
            c.showPage()
            c.save()
            stream.seek(0)
            page.merge_page(PdfReader(stream).pages[0])
    if opts.get("mode") == "replace text":
        need(
            replaced,
            "No editable match. Replacement supports simple Latin text runs with standard fonts.",
        )
    return write_pdf(writer, folder / "document.pdf")


def replace_text(page, opts):
    from pypdf.generic import TextStringObject

    original = opts.get("original", "")
    replacement = opts.get("text", "")
    need(
        original and original.isascii() and replacement.isascii(),
        "Use simple Latin text for replacement.",
    )
    stream = page.get_contents()
    if stream is None:
        return 0
    changed = 0
    fonts = page.get("/Resources", {}).get_object().get("/Font", {})
    simple = False
    for operands, operator in stream.operations:
        if operator == b"Tf":
            font = fonts.get_object().get(operands[0]) if fonts else None
            simple = bool(
                font
                and font.get_object().get("/Subtype") == "/Type1"
                and font.get_object().get("/Encoding", "/StandardEncoding")
                in ("/WinAnsiEncoding", "/StandardEncoding", "/MacRomanEncoding")
            )
        elif (
            simple
            and operator == b"Tj"
            and isinstance(operands[0], TextStringObject)
            and original in operands[0]
        ):
            operands[0] = TextStringObject(operands[0].replace(original, replacement))
            changed += 1
    if changed:
        page.replace_contents(stream)
    return changed


def raster_pdf(file, opts, folder, redact=False):
    target = folder / "document.pdf"
    c = Canvas(str(target), pageCompression=1)
    regions = opts.get("regions", [])
    if redact:
        need(
            opts.get("confirmed") is True and 0 < len(regions) <= 1000,
            "Review and confirm at least one redaction region.",
        )
        total = len(PdfReader(file).pages)
        for region in regions:
            x, y, w, h = map(float, region["rect"])
            need(
                1 <= int(region["page"]) <= total
                and min(x, y) >= 0
                and min(w, h) > 0
                and x + w <= 1
                and y + h <= 1,
                "Use normalized top-left page rectangles.",
            )
    for i, (im, (w, h)) in enumerate(document_images(file, opts.get("dpi", 144)), 1):
        if redact:
            for region in regions:
                if int(region["page"]) == i:
                    x, y, rw, rh = map(float, region["rect"])
                    ImageDraw.Draw(im).rectangle(
                        (
                            int(x * im.width),
                            int(y * im.height),
                            math.ceil((x + rw) * im.width),
                            math.ceil((y + rh) * im.height),
                        ),
                        fill="black",
                    )
        c.setPageSize((w, h))
        buffer = io.BytesIO()
        im.save(buffer, "JPEG", quality=opts.get("quality", 90))
        buffer.seek(0)
        c.drawImage(ImageReader(buffer), 0, 0, w, h)
        c.showPage()
    c.save()
    return target


def compress(file, opts, folder):
    level = opts.get("level", "medium")
    need(level in {"low", "medium", "high", "maximum"}, "Choose a compression level.")
    output = folder / "compressed.pdf"
    with pikepdf.open(file) as pdf:
        pdf.save(
            output,
            compress_streams=True,
            recompress_flate=True,
            object_stream_mode=pikepdf.ObjectStreamMode.generate,
        )
    if level != "low":
        # Re-encode eligible raster images while keeping page text and vectors intact.
        writer = PdfWriter(clone_from=file)
        quality = {"medium": 72, "high": 48, "maximum": 28}[level]
        for page in writer.pages:
            for item in page.images:
                if (
                    item.indirect_reference
                    and item.image
                    and item.image.mode in ("RGB", "L")
                    and item.image.width * item.image.height <= Image.MAX_IMAGE_PIXELS
                ):
                    item.replace(item.image, quality=quality)
        candidate = write_pdf(writer, folder / "candidate.pdf")
        if candidate.stat().st_size < output.stat().st_size:
            candidate.replace(output)
    target = opts.get("target_kb")
    if target and level != "maximum" and output.stat().st_size > int(target) * 1000:
        sub = folder / "stronger"
        sub.mkdir()
        smaller = compress(file, {"level": "maximum"}, sub)
        if smaller.stat().st_size < output.stat().st_size:
            shutil.copyfile(smaller, output)
    if output.stat().st_size > file.stat().st_size:
        shutil.copyfile(file, output)
    return output


def run(tool, files, opts, folder, max_pages=500):
    from .formats import convert, ocr, sign_certificate

    folder.mkdir(exist_ok=True, parents=True)
    need(files, "Choose a file.")
    if tool in PAGE_TOOLS or tool == "merge-pdf":
        return page_operation(tool, files, opts, folder)
    if tool in OVERLAYS:
        return overlay(tool, files, opts, folder)
    if tool == "compress-pdf":
        return compress(files[0], opts, folder)
    if tool == "manual-pdf-redaction":
        return raster_pdf(files[0], opts, folder, True)
    if tool in OCR:
        return ocr(tool, files, opts, folder)
    if tool == "digital-signature":
        return sign_certificate(files, opts, folder)
    output = folder / "document.pdf"
    if tool == "repair-pdf":
        with pikepdf.open(files[0], attempt_recovery=True) as pdf:
            pdf.save(output)
    elif tool == "protect-pdf" or tool == "unlock-pdf":
        password = opts.get("password", "")
        need(
            isinstance(password, str) and 1 <= len(password) <= 256, "Enter a password."
        )
        if tool == "protect-pdf":
            writer = PdfWriter(clone_from=files[0])
            writer.encrypt(password, algorithm="AES-256")
        else:
            need(
                opts.get("authorized") is True,
                "Confirm you are authorized to unlock this file.",
            )
            reader = PdfReader(files[0])
            need(
                reader.is_encrypted and reader.decrypt(password),
                "Could not unlock with that password.",
            )
            writer = PdfWriter(clone_from=reader)
        return write_pdf(writer, output)
    elif tool == "crop-pdf":
        writer = PdfWriter(clone_from=files[0])
        margin = float(opts.get("margin", 18))
        for i in pages(opts.get("pages"), len(writer.pages)):
            box = writer.pages[i].cropbox
            need(
                0 <= margin < min(float(box.width), float(box.height)) / 2,
                "Margin exceeds the page bounds.",
            )
            box.lower_left = (float(box.left) + margin, float(box.bottom) + margin)
            box.upper_right = (float(box.right) - margin, float(box.top) - margin)
        return write_pdf(writer, output)
    elif tool == "pdf-forms":
        from .forms import edit_form

        return edit_form(files[0], opts, output)
    elif tool == "compare-pdf":
        need(len(files) == 2, "Choose two PDFs to compare.")
        texts = [
            [
                line
                for page in PdfReader(f).pages
                for line in (page.extract_text() or "").splitlines()
            ]
            for f in files
        ]
        output = folder / "comparison.txt"
        output.write_text(
            "\n".join(
                difflib.unified_diff(
                    *texts, fromfile="First PDF", tofile="Second PDF", lineterm=""
                )
            )
            or "No text differences found.",
            "utf-8",
        )
    else:
        return convert(tool, files, opts, folder, max_pages)
    return output
