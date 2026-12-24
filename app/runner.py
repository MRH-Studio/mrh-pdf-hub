"""One bounded document execution in the network-isolated engine container."""

import json
import os
import sys
from pathlib import Path


def execute(payload):
    from pypdf import PdfReader

    from .engine import AI, archive, need, run, validate_input

    root = Path(os.environ.get("DATA_ROOT", ".private")).resolve()
    base = (root / "pdfs" / Path(payload["base"]).relative_to("PDF")).resolve()
    need(base.is_relative_to(root / "pdfs"), "Invalid job directory.")
    tmp = base / "Temporary"
    opts = payload["options"]
    files = [base / "Uploads" / str(i) for i in range(payload["count"])]
    tool = payload["tool"]
    nodes = (
        opts["nodes"]
        if tool == "automated-workflows"
        else [{"tool": tool, "options": opts}]
    )
    maximum = payload["limits"]["pages"]

    def report(i):
        file = tmp / "progress.new"
        file.write_text(str(i))
        file.replace(tmp / "progress")

    for i, node in enumerate(nodes, 1):
        operation = node["tool"]
        settings = dict(node.get("options", {}))
        if (
            operation == "protect-pdf"
            and tool == "automated-workflows"
            and "password" in opts
        ):
            settings["password"] = opts["password"]
        report(i)
        folder = tmp / f"step-{i}"
        folder.mkdir(exist_ok=True)
        if operation == "batch-processing":
            target = settings["operation"]
            options = settings.get("options", {})
            need(
                sum(validate_input(target, f, 0, options, maximum) for f in files)
                <= maximum,
                "Batch page limit exceeded.",
            )
            results = []
            for j, f in enumerate(files, 1):
                output = run(target, [f], options, folder / str(j), maximum)
                named = folder / f"document-{j}{output.suffix}"
                output.replace(named)
                results.append(named)
            output = archive(results, folder / "batch.zip")
        else:
            need(
                sum(
                    validate_input(operation, f, j, settings, maximum)
                    for j, f in enumerate(files)
                )
                <= maximum,
                "Total page limit exceeded.",
            )
            if operation in AI:
                excerpts = []
                if operation == "ai-smart-redaction":
                    import pdfplumber

                    with pdfplumber.open(files[0]) as pdf:
                        for p, page in enumerate(pdf.pages, 1):
                            words = [
                                {
                                    "s": w["text"],
                                    "rect": [
                                        w["x0"] / page.width,
                                        w["top"] / page.height,
                                        (w["x1"] - w["x0"]) / page.width,
                                        (w["bottom"] - w["top"]) / page.height,
                                    ],
                                }
                                for w in page.extract_words()[:2000]
                            ]
                            excerpts.append(
                                {
                                    "page": p,
                                    "text": " ".join(w["s"] for w in words)[:10000],
                                    "words": words,
                                }
                            )
                else:
                    for p, page in enumerate(PdfReader(files[0]).pages, 1):
                        excerpts.append(
                            {"page": p, "text": (page.extract_text() or "")[:10000]}
                        )
                output = folder / "excerpts.json"
                output.write_text(json.dumps(excerpts, ensure_ascii=False), "utf-8")
            else:
                output = run(operation, files, settings, folder, maximum)
        need(
            output.stat().st_size <= payload["limits"]["aggregate_mb"] * 1000000,
            "Result exceeds the plan output size limit.",
        )
        files = [output]
    dest = base / "Processed" / output.name
    output.replace(dest)
    return {
        "output": str(dest.relative_to(root).as_posix()),
        "name": dest.name,
        "output_bytes": dest.stat().st_size,
    }


def main():
    data = json.load(sys.stdin)
    if os.name == "posix":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (2300 * 1024**2, 2300 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (data["timeout"], data["timeout"] + 5))
        resource.setrlimit(resource.RLIMIT_FSIZE, (512_000_000, 512_000_000))
    try:
        print(json.dumps(execute(data)))
    except Exception as exc:
        # Native parser errors can include file paths or document contents.
        message = (
            str(exc)[:240]
            if type(exc) is ValueError
            else "This file could not be processed by the document engine."
        )
        print(json.dumps({"error": message}))
        import traceback
        frame = traceback.extract_tb(exc.__traceback__)[-1]
        print(
            f"Worker error: {type(exc).__name__} at "
            f"{Path(frame.filename).name}:{frame.lineno} "
            f"in {frame.name}",
            file=sys.stderr,
            flush=True,
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
