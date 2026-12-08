"""QA Runner — a small web app that lets anyone on a QA team run the automation suite.

Run:  uvicorn app.main:app --port 8080
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from . import auth, discovery, envstore, gitwatch, runner, settings

BASE = Path(__file__).parent


@asynccontextmanager
async def lifespan(_: FastAPI):
    runner.start_worker()
    yield


app = FastAPI(title="QA Runner", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


# --------------------------------------------------------------------- pages
@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": None})


@app.post("/login")
def login(request: Request, username: str = Form(""), password: str = Form("")):
    user = auth.authenticate(username.strip(), password)
    if not user:
        return templates.TemplateResponse(request, "login.html", {"error": "Invalid username or password"}, status_code=401)
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie("session", auth.make_session(user), httponly=True, samesite="strict",
                    max_age=settings.SESSION_HOURS * 3600)
    return resp


@app.get("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie("session")
    return resp


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = auth.current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "index.html", {"user": user, "suite": settings.SUITE_PATH.name})


@app.get("/runs/{run_id}", response_class=HTMLResponse)
def run_page(request: Request, run_id: str):
    user = auth.current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "run.html", {"user": user, "run_id": run_id})


@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    user = auth.current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    if user["role"] != "admin":
        raise HTTPException(403, "admin only")
    return templates.TemplateResponse(request, "admin.html", {"user": user})


# ----------------------------------------------------------------------- api
@app.get("/api/me")
def me(user: dict = Depends(auth.require_user)):
    return user


@app.get("/api/tests")
def tests(refresh: bool = False, user: dict = Depends(auth.require_user)):
    if refresh:
        discovery.discover.cache_clear()
    try:
        return discovery.discover(gitwatch.head())
    except Exception as exc:
        raise HTTPException(500, f"could not collect tests: {exc}")


@app.get("/api/envs")
def envs(user: dict = Depends(auth.require_user)):
    return [{"name": n, "keys": envstore.keys_only(n)} for n in envstore.list_envs()]


class RunRequest(BaseModel):
    env: str
    run_by: str
    tests: list[str]


@app.post("/api/runs", status_code=201)
def create_run(body: RunRequest, user: dict = Depends(auth.require_user)):
    run_by = body.run_by.strip()
    if len(run_by) < 2:
        raise HTTPException(422, "'Run by' is required — enter your name")
    if body.env not in envstore.list_envs():
        raise HTTPException(422, f"unknown environment '{body.env}'")
    if not body.tests:
        raise HTTPException(422, "select at least one test")
    unknown = set(body.tests) - discovery.all_ids(gitwatch.head())
    if unknown:
        raise HTTPException(422, f"unknown tests: {sorted(unknown)[:3]}")
    return runner.submit(body.env, run_by, body.tests, user["username"])


@app.get("/api/runs")
def runs(user: dict = Depends(auth.require_user)):
    return [{k: v for k, v in m.items() if k != "tests"} for m in runner.history()]


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str, user: dict = Depends(auth.require_user)):
    try:
        meta = runner.load(run_id)
    except FileNotFoundError:
        raise HTTPException(404, "run not found")
    return {**meta, "log": runner.log_tail(run_id),
            "has_report": (runner.RUNS_DIR / run_id / "report.html").exists()}


@app.get("/api/runs/{run_id}/report")
def run_report(run_id: str, user: dict = Depends(auth.require_user)):
    path = (runner.RUNS_DIR / run_id / "report.html").resolve()
    if runner.RUNS_DIR.resolve() not in path.parents or not path.exists():
        raise HTTPException(404, "report not found")
    return FileResponse(path, media_type="text/html")


@app.get("/api/ci-reports")
def ci_reports(user: dict = Depends(auth.require_user)):
    return runner.ci_reports()


@app.get("/api/ci-reports/file/{path:path}")
def ci_report_file(path: str, user: dict = Depends(auth.require_user)):
    full = (settings.CI_REPORTS_DIR / path).resolve()
    if settings.CI_REPORTS_DIR not in full.parents or not full.is_file():
        raise HTTPException(404, "report not found")
    return FileResponse(full, media_type="text/html")


@app.get("/api/git")
def git_status(fetch: bool = False, user: dict = Depends(auth.require_user)):
    return gitwatch.status(fetch=fetch)


@app.post("/api/git/pull")
def git_pull(user: dict = Depends(auth.require_admin)):
    try:
        out = gitwatch.pull()
    except Exception as exc:
        raise HTTPException(409, str(exc))
    discovery.discover.cache_clear()
    return {"output": out, "head": gitwatch.head()}


# ---------------------------------------------------------------- admin api
@app.get("/api/admin/envs/{name}")
def env_read(name: str, user: dict = Depends(auth.require_admin)):
    try:
        return {"name": name, "content": envstore.read(name)}
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "environment not found")


class EnvBody(BaseModel):
    content: str


@app.put("/api/admin/envs/{name}")
def env_save(name: str, body: EnvBody, user: dict = Depends(auth.require_admin)):
    try:
        envstore.save(name, body.content)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return {"saved": name}


@app.post("/api/admin/envs/upload")
async def env_upload(file: UploadFile = File(...), name: str = Form(""), user: dict = Depends(auth.require_admin)):
    env_name = (name or Path(file.filename or "").stem).lower()
    content = (await file.read()).decode("utf-8", errors="strict")
    try:
        envstore.save(env_name, content)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return {"saved": env_name}


@app.delete("/api/admin/envs/{name}")
def env_delete(name: str, user: dict = Depends(auth.require_admin)):
    envstore.delete(name)
    return {"deleted": name}
