"""Build a pristine LibreOffice profile before dispatching user documents."""

import os
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def office_template():
    if os.getenv("MRH_LOW_MEMORY") == "1":
        yield
        return
    if os.getenv("ENGINE_SOCKET") and not os.getenv("MRH_ENGINE_SERVER"):
        yield
        return
    if not shutil.which("soffice") or os.getenv("MRH_OFFICE_TEMPLATE"):
        yield
        return
    from .engine import external

    with TemporaryDirectory(prefix="mrh-office-init-") as folder:
        profile = Path(folder) / "profile"
        try:
            external(
                "soffice",
                [
                    "-env:UserInstallation=" + profile.as_uri(),
                    "--headless",
                    "--nologo",
                    "--norestore",
                    "--terminate_after_init",
                ],
                timeout=180,
                env=dict(os.environ, SAL_DISABLE_OPENCL="1", SAL_DISABLESKIA="1"),
            )
            if (profile / "user").is_dir():
                os.environ["MRH_OFFICE_TEMPLATE"] = str(profile)
        except (OSError, ValueError):
            # Other document formats and per-job cold initialization remain available.
            print(
                "Office preinitialization unavailable; using private cold profiles.",
                flush=True,
            )
        try:
            yield
        finally:
            os.environ.pop("MRH_OFFICE_TEMPLATE", None)
