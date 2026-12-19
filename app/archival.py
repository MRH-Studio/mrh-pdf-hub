"""Create an image-only PDF/A-2b and validate it before releasing the result."""

import io
import os
import shutil
import subprocess

import pikepdf
from defusedxml.ElementTree import fromstring
from PIL import ImageCms

from .engine import document_images, need


def archival(source, folder):
    validator = os.getenv("VERAPDF_CLI") or shutil.which("verapdf")
    need(validator, "The veraPDF validator is unavailable on this worker.")
    file = folder / "archive.pdf"
    with pikepdf.Pdf.new() as doc:
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        profile = doc.make_stream(icc)
        profile.N = 3
        profile.Alternate = pikepdf.Name.DeviceRGB
        intent = doc.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.OutputIntent,
                S=pikepdf.Name.GTS_PDFA1,
                OutputConditionIdentifier="sRGB",
                Info="sRGB",
                DestOutputProfile=profile,
            )
        )
        doc.Root.OutputIntents = pikepdf.Array([intent])
        for im, (w, h) in document_images(source, 160):
            page = doc.add_blank_page(page_size=(w, h))
            encoded = io.BytesIO()
            im.save(encoded, "JPEG", quality=92)
            pixels = doc.make_stream(encoded.getvalue())
            pixels.Type = pikepdf.Name.XObject
            pixels.Subtype = pikepdf.Name.Image
            pixels.Width, pixels.Height = im.size
            pixels.BitsPerComponent = 8
            pixels.ColorSpace = pikepdf.Array([pikepdf.Name.ICCBased, profile])
            pixels.Filter = pikepdf.Name.DCTDecode
            page.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im=pixels))
            page.Contents = doc.make_stream(
                f"q {w:.5f} 0 0 {h:.5f} 0 0 cm /Im Do Q\n".encode("ascii")
            )
        with doc.open_metadata(set_pikepdf_as_editor=False) as meta:
            meta["pdfaid:part"] = "2"
            meta["pdfaid:conformance"] = "B"
            meta["dc:format"] = "application/pdf"
        doc.save(file, min_version="1.7", preserve_pdfa=True)
    launcher = (
        [
            "java",
            "-Xms16m",
            "-Xmx96m" if os.getenv("MRH_LOW_MEMORY") == "1" else "-Xmx256m",
            "-XX:+UseSerialGC",
            "-XX:ActiveProcessorCount=2",
            "-XX:MaxMetaspaceSize=192m",
            "-XX:CompressedClassSpaceSize=64m",
            "-XX:ReservedCodeCacheSize=48m",
            "-jar",
            validator,
        ]
        if str(validator).endswith(".jar")
        else [validator]
    )
    result = subprocess.run(
        [*launcher, "--format", "xml", "--flavour", "2b", str(file)],
        capture_output=True,
        timeout=120,
        check=False,
    )
    need(
        result.returncode == 0
        and any(
            x.get("isCompliant") == "true" for x in fromstring(result.stdout).iter()
        ),
        "Archival validation failed. No PDF/A output was released.",
    )
    return file
