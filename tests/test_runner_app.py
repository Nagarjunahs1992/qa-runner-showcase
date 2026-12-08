"""Tests for the runner itself: auth, roles, 'Run by' rule, encryption, discovery and a real run."""
import time

import pytest
from fastapi.testclient import TestClient

from app import envstore, settings
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def login(client, user, pw):
    client.cookies.clear()
    r = client.post("/login", data={"username": user, "password": pw}, follow_redirects=False)
    assert r.status_code == 303
    return client


def test_pages_require_login(client):
    client.cookies.clear()
    assert client.get("/", follow_redirects=False).headers["location"] == "/login"
    assert client.get("/api/tests").status_code == 401


def test_wrong_password_rejected(client):
    assert client.post("/login", data={"username": "admin", "password": "nope"}).status_code == 401


def test_env_files_are_encrypted_at_rest():
    envstore.save("qa", "BASE_URL=http://x\nADMIN_PASSWORD=super-secret\n")
    raw = (settings.DATA_DIR / "envs" / "qa.env.enc").read_bytes()
    assert b"super-secret" not in raw
    assert envstore.read("qa").endswith("super-secret\n")
    assert envstore.keys_only("qa") == ["BASE_URL", "ADMIN_PASSWORD"]


def test_tester_cannot_read_or_edit_env_values(client):
    login(client, "tester", "Tester@1234")
    assert client.get("/api/admin/envs/qa").status_code == 403
    assert client.put("/api/admin/envs/qa", json={"content": "x=1"}).status_code == 403
    envs = client.get("/api/envs").json()
    assert {"name": "qa", "keys": ["BASE_URL", "ADMIN_PASSWORD"]} in envs   # names only, no values


def test_discovery_groups_by_folder_with_descriptions(client):
    login(client, "tester", "Tester@1234")
    data = client.get("/api/tests").json()
    assert data["total"] == 3
    smoke = data["folders"][0]
    assert smoke["name"] == "smoke" and smoke["count"] == 3
    tests = smoke["files"][0]["tests"]
    assert tests[0]["description"] == "Runner passes the decrypted env file."
    assert {t["param"] for t in tests} == {None, "1", "2"}


@pytest.mark.parametrize("run_by", ["", "   ", "a"])
def test_run_by_is_mandatory(client, run_by):
    login(client, "tester", "Tester@1234")
    tests = [t["id"] for t in client.get("/api/tests").json()["folders"][0]["files"][0]["tests"]]
    r = client.post("/api/runs", json={"env": "qa", "run_by": run_by, "tests": tests})
    assert r.status_code == 422 and "Run by" in r.json()["detail"]


def test_unknown_tests_and_env_rejected(client):
    login(client, "tester", "Tester@1234")
    assert client.post("/api/runs", json={"env": "nope", "run_by": "Asha", "tests": ["x"]}).status_code == 422
    assert client.post("/api/runs", json={"env": "qa", "run_by": "Asha", "tests": ["tests/x.py::y"]}).status_code == 422


def test_full_run_produces_report_and_counts(client):
    login(client, "tester", "Tester@1234")
    tests = [t["id"] for t in client.get("/api/tests").json()["folders"][0]["files"][0]["tests"]]
    run = client.post("/api/runs", json={"env": "qa", "run_by": "Asha", "tests": tests}).json()
    for _ in range(60):
        detail = client.get(f"/api/runs/{run['id']}").json()
        if detail["status"] not in ("queued", "running"):
            break
        time.sleep(0.5)
    assert detail["status"] == "passed", detail["log"]
    assert detail["results"]["passed"] == 3 and detail["run_by"] == "Asha"
    assert detail["has_report"]
    assert client.get(f"/api/runs/{run['id']}/report").status_code == 200
    assert not list((settings.DATA_DIR / "tmp").iterdir()), "decrypted env file must be deleted after the run"


def test_admin_can_upload_and_edit_env(client):
    login(client, "admin", "Admin@1234")
    r = client.post("/api/admin/envs/upload", files={"file": ("staging.env", b"BASE_URL=https://s\n")})
    assert r.json() == {"saved": "staging"}
    assert client.put("/api/admin/envs/staging", json={"content": "BASE_URL=https://s2\n"}).status_code == 200
    assert client.get("/api/admin/envs/staging").json()["content"] == "BASE_URL=https://s2\n"
    assert client.put("/api/admin/envs/Bad Name", json={"content": ""}).status_code == 422
