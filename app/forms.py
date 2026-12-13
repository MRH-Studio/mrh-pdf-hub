import io

from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject
from reportlab.pdfgen.canvas import Canvas

from .engine import need, write_pdf


def edit_form(source, opts, out):
    reader = PdfReader(source)
    existing = reader.get_fields() or {}
    fields = opts.get("fields", {})
    mode = opts.get("mode", "fill")
    need(
        isinstance(fields, dict) and len(fields) <= 100,
        "Use up to 100 named text fields.",
    )
    writer = PdfWriter(clone_from=reader)
    if mode == "create":
        need(
            fields and not set(fields).intersection(existing),
            "Choose new, unique field names.",
        )
        page_number = int(opts.get("page", 1)) - 1
        need(0 <= page_number < len(writer.pages), "Choose a valid form page.")
        page = writer.pages[page_number]
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        x, y = float(opts.get("x", 36)), float(opts.get("y", 72))
        width, height = float(opts.get("width", 140)), float(opts.get("height", 22))
        packet = io.BytesIO()
        overlay = Canvas(packet, pagesize=(w, h))
        for name, value in fields.items():
            need(
                isinstance(name, str)
                and 0 < len(name) <= 100
                and min(x, y) >= 0
                and min(width, height) > 0
                and x + width <= w
                and y + height <= h,
                "A field name or position is invalid.",
            )
            overlay.acroForm.textfield(
                name=name,
                value=str(value),
                x=x,
                y=y,
                width=width,
                height=height,
                fontSize=12,
            )
            y -= height + 6
        overlay.showPage()
        overlay.save()
        packet.seek(0)
        form = PdfReader(packet)
        page.merge_page(form.pages[0])
        if "/AcroForm" not in writer.root_object:
            writer.root_object[NameObject("/AcroForm")] = form.trailer["/Root"][
                "/AcroForm"
            ].clone(writer, ignore_fields=["/Fields"])
        writer.reattach_fields()
    else:
        need(
            mode in ("fill", "flatten") and existing,
            "Choose a PDF containing fillable fields.",
        )
        need(set(fields) <= set(existing), "Supply matching PDF form field names.")
        if mode == "flatten":
            need(
                all(field.get("/FT") == "/Tx" for field in existing.values()),
                "Flattening supports text-only forms.",
            )
            fields = {
                name: fields.get(name, field.get("/V", ""))
                for name, field in existing.items()
            }
        need(fields, "Supply values for the form fields.")
        writer.update_page_form_field_values(
            None,
            {str(k): str(v) for k, v in fields.items()},
            auto_regenerate=False,
            flatten=mode == "flatten",
        )
        if mode == "flatten":
            writer.remove_annotations("/Widget")
            writer.root_object.pop("/AcroForm", None)
    return write_pdf(writer, out)
