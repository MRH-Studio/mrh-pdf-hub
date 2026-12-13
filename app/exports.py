import csv
import json

from openpyxl import Workbook


def structured_export(source, kind):
    if kind == "json":
        return source
    if kind not in ("csv", "xlsx"):
        raise ValueError("Choose JSON, CSV or XLSX.")
    value = json.loads(source.read_text("utf-8"))
    if isinstance(value, dict):
        arrays = [v for v in value.values() if isinstance(v, list)]
        value = arrays[0] if len(value) == 1 and len(arrays) == 1 else [value]
    if not isinstance(value, list):
        value = [value]
    records = [item if isinstance(item, dict) else {"value": item} for item in value]
    columns = list(dict.fromkeys(key for item in records for key in item))

    def cell(value):
        text = (
            json.dumps(value, ensure_ascii=False)
            if isinstance(value, (dict, list))
            else str(value if value is not None else "")
        )
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text

    rows = [[cell(c) for c in columns]] + [
        [cell(row.get(c)) for c in columns] for row in records
    ]
    dest = source.with_suffix("." + kind)
    if kind == "xlsx":
        book = Workbook()
        for row in rows:
            book.active.append(row)
        book.save(dest)
    else:
        with dest.open("w", encoding="utf-8-sig", newline="") as out:
            csv.writer(out).writerows(rows)
    source.unlink()
    return dest
