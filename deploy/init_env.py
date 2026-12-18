"""Create an owner-readable local environment. Refuse to replace existing secrets."""

import argparse
import base64
import os
import secrets
import stat
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def create(path, production=False):
    values = {
        "REDIS_PASSWORD": secrets.token_hex(32),
        "DATA_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
    }
    if production:
        values["PUBLIC_ORIGIN"] = ""
    lines = []
    for line in (ROOT / ".env.example").read_text("utf-8").splitlines():
        key = line.split("=", 1)[0]
        lines.append(key + "=" + values[key] if key in values else line)
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
        "w",
        encoding="utf-8",
        newline="\n",
    ) as out:
        out.write("\n".join(lines) + "\n")


def production_env(root, data, installed):
    path = root / ".env"
    if root.resolve() != root or data.resolve() != data or path.is_symlink():
        raise SystemExit("Review production paths before deployment.")
    if not path.exists():
        if installed or (data.exists() and any(data.iterdir())):
            raise SystemExit(f"Existing Project-2 installation. Restore the original {path}.")
        create(path, production=True)
        raise SystemExit(
            f"Created {path} with private internal keys. Set production MONGO_URI, "
            "PUBLIC_ORIGIN, owner, SMTP, NVIDIA and Cloudflare settings on the VPS, "
            "then rerun Deploy on main."
        )
    if not path.is_file() or stat.S_IMODE(path.stat().st_mode) not in (0o400, 0o600):
        raise SystemExit(f"Require a private file at {path} with mode 0400 or 0600.")
    if not os.access(path, os.R_OK):
        raise SystemExit("The deployment account needs read access to its environment file.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--production", nargs=3, metavar=("ROOT", "DATA", "INSTALLED"))
    args = parser.parse_args()
    if args.production:
        directory, storage, existing = args.production
        production_env(Path(directory), Path(storage), bool(existing))
    else:
        create(ROOT / ".env")
        print("Created .env. Configure owner-controlled services before launch.")
