"""Install checksum-verified Linux dump and restore clients from MongoDB's release manifest."""
import hashlib
import platform
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

RELEASE = "100.20.1"
PLATFORMS = {
    "x86_64": ("debian12-x86_64", "8f25dcd1d769560fae1b5e724dc0c5eba54f2410dd293a9bab62be055507e521"),
    "aarch64": ("ubuntu2204-arm64", "02e492384155af7d0623148668bc9eaf228529c32555e33d450b3ec18c8dcdd0"),
}


def install(folder):
    build, expected = PLATFORMS[platform.machine()]
    name = f"mongodb-database-tools-{build}-{RELEASE}"
    with tempfile.TemporaryFile() as tmp:
        with urllib.request.urlopen(f"https://fastdl.mongodb.org/tools/db/{name}.tgz", timeout=90) as response:
            shutil.copyfileobj(response, tmp)
        tmp.seek(0)
        if hashlib.file_digest(tmp, "sha256").hexdigest() != expected:
            raise ValueError("Database tools checksum mismatch")
        tmp.seek(0)
        folder.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=tmp, mode="r:gz") as archive:
            for binary in ("mongodump", "mongorestore"):
                member = archive.getmember(f"{name}/bin/{binary}")
                if not member.isfile():
                    raise ValueError("Expected a regular executable")
                with archive.extractfile(member) as source, (folder / binary).open("wb") as out:
                    shutil.copyfileobj(source, out)
                (folder / binary).chmod(0o755)


if __name__ == "__main__":
    install(Path(sys.argv[1]))
