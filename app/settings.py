"""Runner settings, loaded from config/runner.env (see config/runner.env.example)."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / "config" / "runner.env")

SUITE_PATH = Path(os.getenv("SUITE_PATH", ROOT.parent / "qa-automation-showcase")).resolve()
TESTS_DIR = os.getenv("TESTS_DIR", "tests")
PYTHON = os.getenv("PYTHON_BIN", "python")
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data")).resolve()
CI_REPORTS_DIR = Path(os.getenv("CI_REPORTS_DIR", DATA_DIR / "ci-reports")).resolve()
USERS_FILE = ROOT / "config" / "users.json"
SESSION_HOURS = int(os.getenv("SESSION_HOURS", "8"))

for d in (DATA_DIR, DATA_DIR / "envs", DATA_DIR / "runs", DATA_DIR / "tmp", CI_REPORTS_DIR):
    d.mkdir(parents=True, exist_ok=True)


def _key(name: str, make) -> str:
    """Use the value from runner.env, or create one once and keep it in data/.keys (git-ignored)."""
    if os.getenv(name):
        return os.environ[name]
    store = DATA_DIR / ".keys"
    keys = dict(line.split("=", 1) for line in store.read_text().splitlines() if "=" in line) if store.exists() else {}
    if name not in keys:
        keys[name] = make()
        store.write_text("\n".join(f"{k}={v}" for k, v in keys.items()) + "\n")
        store.chmod(0o600)
    return keys[name]


SECRET_KEY = _key("SECRET_KEY", lambda: secrets.token_hex(32))
ENCRYPTION_KEY = _key("ENCRYPTION_KEY", lambda: Fernet.generate_key().decode())
