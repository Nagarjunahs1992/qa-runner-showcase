"""Executes runs one at a time in a background worker and keeps their history on disk."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from . import envstore, gitwatch, settings

RUNS_DIR = settings.DATA_DIR / "runs"
_queue: "queue.Queue[str]" = queue.Queue()
_lock = threading.Lock()


def _meta_path(run_id: str) -> Path:
    return RUNS_DIR / run_id / "meta.json"


def load(run_id: str) -> dict:
    return json.loads(_meta_path(run_id).read_text())


def _save(meta: dict) -> None:
    with _lock:
        _meta_path(meta["id"]).write_text(json.dumps(meta, indent=2))


def history(limit: int = 50) -> list[dict]:
    metas = []
    for p in RUNS_DIR.glob("*/meta.json"):
        try:
            metas.append(json.loads(p.read_text()))
        except json.JSONDecodeError:
            continue
    return sorted(metas, key=lambda m: m["created"], reverse=True)[:limit]


def submit(env: str, run_by: str, tests: list[str], user: str) -> dict:
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    (RUNS_DIR / run_id).mkdir(parents=True)
    previous = next((m for m in history(1)), None)
    meta = {"id": run_id, "env": env, "run_by": run_by, "user": user, "tests": tests, "count": len(tests),
            "status": "queued", "created": time.time(), "started": None, "finished": None,
            "commit": gitwatch.head(), "results": None,
            "changes_since_last_run": gitwatch.changes_between(previous["commit"] if previous else "", gitwatch.head())}
    _save(meta)
    _queue.put(run_id)
    return meta


def _parse_junit(path: Path) -> dict:
    if not path.exists():
        return {}
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root)
    totals = {k: sum(int(s.get(k, 0)) for s in suites) for k in ("tests", "failures", "errors", "skipped")}
    failed = [f'{c.get("classname")}::{c.get("name")}' for s in suites for c in s.iter("testcase")
              if c.find("failure") is not None or c.find("error") is not None]
    totals["passed"] = totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"]
    totals["failed_tests"] = failed[:50]
    return totals


def _execute(run_id: str) -> None:
    meta = load(run_id)
    run_dir = RUNS_DIR / run_id
    meta.update(status="running", started=time.time())
    _save(meta)
    try:
        with envstore.decrypted_file(meta["env"]) as env_file:
            env = {**os.environ, "ENV_FILE": env_file, "ENV_NAME": meta["env"], "RUN_BY": meta["run_by"]}
            cmd = [settings.PYTHON, "-m", "pytest", *meta["tests"], "-p", "no:cacheprovider",
                   f"--html={run_dir / 'report.html'}", "--self-contained-html",
                   f"--junitxml={run_dir / 'junit.xml'}", f"--output={run_dir / 'artifacts'}"]
            with open(run_dir / "output.log", "w") as log:
                log.write(f"$ pytest {len(meta['tests'])} selected test(s) · env={meta['env']} · run by {meta['run_by']}\n\n")
                log.flush()
                proc = subprocess.run(cmd, cwd=settings.SUITE_PATH, env=env, stdout=log, stderr=subprocess.STDOUT,
                                      timeout=int(os.getenv("RUN_TIMEOUT_SECONDS", "3600")))
        meta["results"] = _parse_junit(run_dir / "junit.xml")
        meta["status"] = "passed" if proc.returncode == 0 else "failed"
    except subprocess.TimeoutExpired:
        meta["status"] = "timeout"
    except Exception as exc:  # environment missing, decrypt error, ...
        meta["status"] = "error"
        (run_dir / "output.log").open("a").write(f"\n[runner] {type(exc).__name__}: {exc}\n")
    meta["finished"] = time.time()
    _save(meta)


def _worker() -> None:
    while True:
        run_id = _queue.get()
        try:
            _execute(run_id)
        finally:
            _queue.task_done()


def start_worker() -> None:
    # runs interrupted by a restart are marked, not silently lost
    for m in history(1000):
        if m["status"] in ("queued", "running"):
            m["status"] = "interrupted"
            _save(m)
    threading.Thread(target=_worker, daemon=True, name="run-worker").start()


def log_tail(run_id: str, lines: int = 200) -> str:
    p = RUNS_DIR / run_id / "output.log"
    return "\n".join(p.read_text(errors="replace").splitlines()[-lines:]) if p.exists() else ""


def ci_reports(limit: int = 50) -> list[dict]:
    """HTML reports that CI/CD pipelines drop into CI_REPORTS_DIR (any sub-folders)."""
    files = sorted(settings.CI_REPORTS_DIR.rglob("*.html"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    return [{"path": str(p.relative_to(settings.CI_REPORTS_DIR)), "modified": p.stat().st_mtime,
             "size_kb": round(p.stat().st_size / 1024, 1)} for p in files]
