"""Persistent deployment paths independent of the checkout and runner account."""
import os
from pathlib import Path

ROOT = Path(os.environ.get("MRH_STATE_DIR") or Path.home() / ".local/state/mrh-pdf-hub").absolute()
DATA = Path(os.environ.get("MRH_DATA_DIR") or ROOT / "data").absolute()

# State contains release metadata; user data must never contain that state or source.
def validate_paths():
    source = Path(__file__).resolve().parents[1]
    if ROOT == DATA or DATA in ROOT.parents or DATA == source or DATA in source.parents or source in DATA.parents:
        raise SystemExit("Persistent data must be separate from deployment state and source")
