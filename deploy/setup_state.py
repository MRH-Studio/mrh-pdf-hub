"""Initialize persistent private state before preflight, without logging secrets."""
import os
import stat
import subprocess
from deploy.paths import ROOT, DATA, validate_paths
from deploy.init_env import create
from deploy.runtime import overrides, KEYS

def main():
    validate_paths()
    selected = overrides(os.environ)
    missing = sorted(set(KEYS) - set(selected))
    if missing:
        raise SystemExit("Missing GitHub settings: " + ", ".join(missing))
    os.umask(0o077)
    if ROOT.resolve() != ROOT or DATA.resolve() != DATA:
        raise SystemExit("Unsafe deployment paths")
    path = ROOT / ".env"
    if not path.exists():
        existing = subprocess.check_output(["docker", "ps", "-aq", "--filter", "label=com.docker.compose.project=mrh-pdf-hub"], text=True).strip()
        if existing or (DATA.exists() and any(DATA.iterdir())):
            raise SystemExit("Existing installation: configure MRH_STATE_DIR and MRH_DATA_DIR to preserve original data and encryption key")
        ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
        create(path, production=True)
    if path.is_symlink() or not path.is_file() or stat.S_IMODE(path.stat().st_mode) not in (0o400, 0o600):
        raise SystemExit("Unsafe private deployment state")
    DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    print("Persistent deployment state ready")

if __name__ == "__main__":
    main()
