"""Shows what changed in the automation repo since the last fetch / last run."""
from __future__ import annotations

import subprocess

from . import settings


def _git(*args: str, timeout: int = 60) -> str:
    out = subprocess.run(["git", *args], cwd=settings.SUITE_PATH, capture_output=True, text=True, timeout=timeout)
    if out.returncode:
        raise RuntimeError(out.stderr.strip() or out.stdout.strip())
    return out.stdout.strip()


def enabled() -> bool:
    try:
        return _git("rev-parse", "--is-inside-work-tree") == "true"
    except Exception:
        return False


def head() -> str:
    return _git("rev-parse", "--short", "HEAD") if enabled() else ""


def status(fetch: bool = False) -> dict:
    if not enabled():
        return {"enabled": False}
    info = {"enabled": True, "branch": _git("rev-parse", "--abbrev-ref", "HEAD"), "head": head(),
            "head_message": _git("log", "-1", "--pretty=%s"), "incoming": [], "changed_files": [], "error": None}
    try:
        upstream = _git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    except RuntimeError:
        info["error"] = "no upstream branch configured"
        return info
    if fetch:
        try:
            _git("fetch", "--quiet")
        except RuntimeError as exc:
            info["error"] = f"fetch failed: {exc}"
    log = _git("log", "--pretty=%h|%an|%ar|%s", f"HEAD..{upstream}")
    info["incoming"] = [dict(zip(("sha", "author", "when", "message"), l.split("|", 3))) for l in log.splitlines() if l]
    if info["incoming"]:
        info["changed_files"] = _git("diff", "--name-status", f"HEAD...{upstream}").splitlines()
    return info


def pull() -> str:
    return _git("pull", "--ff-only")


def changes_between(old: str, new: str) -> list[str]:
    if not (enabled() and old and new and old != new):
        return []
    try:
        return _git("diff", "--name-status", old, new).splitlines()
    except RuntimeError:
        return []
