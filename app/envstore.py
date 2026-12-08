"""Environment files stored encrypted at rest (Fernet / AES). Decrypted only for the length of a run."""
from __future__ import annotations

import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet

from . import settings

_fernet = Fernet(settings.ENCRYPTION_KEY.encode())
ENV_DIR = settings.DATA_DIR / "envs"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def _path(name: str) -> Path:
    if not NAME_RE.match(name):
        raise ValueError("environment name: lowercase letters, digits, '-' or '_' (max 32)")
    return ENV_DIR / f"{name}.env.enc"


def list_envs() -> list[str]:
    return sorted(p.name.removesuffix(".env.enc") for p in ENV_DIR.glob("*.env.enc"))


def save(name: str, content: str) -> None:
    _path(name).write_bytes(_fernet.encrypt(content.encode()))


def read(name: str) -> str:
    p = _path(name)
    if not p.exists():
        raise FileNotFoundError(name)
    return _fernet.decrypt(p.read_bytes()).decode()


def delete(name: str) -> None:
    _path(name).unlink(missing_ok=True)


def keys_only(name: str) -> list[str]:
    """Variable names without values — safe to show to testers."""
    return [line.split("=", 1)[0].strip() for line in read(name).splitlines()
            if "=" in line and not line.lstrip().startswith("#")]


@contextmanager
def decrypted_file(name: str):
    """Write the decrypted env to a private temp file for one run, then delete it."""
    fd, path = tempfile.mkstemp(prefix=f"{name}-", suffix=".env", dir=settings.DATA_DIR / "tmp")
    try:
        os.chmod(path, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(read(name))
        yield path
    finally:
        Path(path).unlink(missing_ok=True)
