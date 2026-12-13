"""Create an owner-readable local environment. Refuse to replace existing secrets."""

import base64
import os
import secrets
from pathlib import Path

root = Path(__file__).resolve().parent.parent
values = {
    k: secrets.token_hex(32)
    for k in (
        "MONGO_ROOT_PASSWORD",
        "MONGO_APP_PASSWORD",
        "MONGO_BACKUP_PASSWORD",
        "REDIS_PASSWORD",
    )
}
values["DATA_KEY"] = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
with os.fdopen(
    os.open(root / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
    "w",
    encoding="utf-8",
    newline="\n",
) as out:
    for line in (root / ".env.example").read_text("utf-8").splitlines():
        key = line.split("=", 1)[0]
        out.write((key + "=" + values[key] if key in values else line) + "\n")
print("Created .env. Configure owner-controlled services before launch.")
