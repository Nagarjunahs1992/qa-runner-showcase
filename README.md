# QA Runner Showcase

[![runner-tests](https://github.com/Nagarjunahs1992/qa-runner-showcase/actions/workflows/tests.yml/badge.svg)](https://github.com/Nagarjunahs1992/qa-runner-showcase/actions/workflows/tests.yml)

A small web app that lets **anyone on a QA team run the automation suite**, with no terminal, Python setup or
environment secrets on their laptop. Pick an environment, tick tests by folder, type your name, click Run, and get
a live console plus an HTML report.

It drives the companion framework [qa-automation-showcase](https://github.com/Nagarjunahs1992/qa-automation-showcase),
but works with any pytest suite.

> Written from scratch for this public showcase. No employer or customer code or data is included.

![Run tests](docs/screenshot-home.png)

## Why I built this pattern

On real teams the automation suite often runs from one person's laptop. Manual testers and leads can't trigger
it, and nobody knows who ran what, on which environment, against which version of the code. This runner fixes that:

| Problem | What the runner does |
|---|---|
| Only the author can run tests | Web UI with environment picker and test selection by folder, with counts |
| Secrets shared over chat | Environment files are **encrypted at rest** (Fernet / AES). Testers see variable *names* only |
| "Who ran this?" | **Run by** is mandatory and starts empty, so it's always typed by a person. Every run keeps env, account, run-by, commit, counts and report |
| "Which code did we test?" | Shows the commit, new commits not pulled yet, and files changed since the previous run |
| CI reports scattered on a server | Lists HTML reports that CI/CD pipelines drop into a reports folder |
| Long runs block each other | Single worker queue: runs execute one at a time; queued runs wait |

## Features

- **Login** with two roles: **admin** (manage environments, pull code) and **tester** (run tests, view results). Passwords are PBKDF2-hashed; sessions use signed, HTTP-only cookies.
- **Test discovery** via `pytest --collect-only`, grouped by folder with counts, test **descriptions from docstrings**, and parametrised cases labelled. Filter, select all, select a whole folder.
- **Runs**: queued → running → passed / failed. Live console, pass/fail/error/skip counts, failed test list, self-contained HTML report.
- **Environments (admin)**: upload a `.env`, edit in the browser, delete. Stored encrypted; decrypted to a private temp file only while a run executes, then deleted.
- **Git awareness**: branch and commit, *Check for updates* (fetch), incoming commits and changed files, *Pull latest* (admin).
- **CI/CD reports**: any `*.html` under `CI_REPORTS_DIR` appears in the list.
- **Tested**: `tests/` covers auth, roles, the "Run by" rule, encryption at rest, discovery and a real end-to-end run.

| Run details | Environments (admin) |
|---|---|
| ![Run](docs/screenshot-run.png) | ![Admin](docs/screenshot-admin.png) |

## Run it locally

```bash
# 1. get both repos side by side
git clone https://github.com/Nagarjunahs1992/qa-automation-showcase.git
git clone https://github.com/Nagarjunahs1992/qa-runner-showcase.git

# 2. install (one virtualenv is fine for both)
python -m venv .venv && source .venv/bin/activate
pip install -r qa-automation-showcase/requirements.txt -r qa-runner-showcase/requirements.txt
python -m playwright install chromium

# 3. start the demo app the tests run against
cd qa-automation-showcase && ./scripts/run_demo_app.sh &     # http://127.0.0.1:8000

# 4. configure the runner and import an environment (encrypted on import)
cd ../qa-runner-showcase
cp config/runner.env.example config/runner.env
python scripts/import_env.py ../qa-automation-showcase/config/environments/local.env local

# 5. start the runner
python -m uvicorn app.main:app --port 8080                     # http://127.0.0.1:8080
```

Demo accounts (change them with `python scripts/create_user.py <name> <admin|tester>`):

| Username | Password | Role |
|---|---|---|
| admin | Admin@1234 | admin |
| qa-lead | Lead@1234 | admin |
| tester | Tester@1234 | tester (shared team account) |

## Architecture

```mermaid
flowchart LR
  U[Browser<br>admin / tester] -->|login, select, Run by| API[FastAPI app]
  API --> D[discovery.py<br>pytest --collect-only + docstrings]
  API --> E[envstore.py<br>Fernet-encrypted .env files]
  API --> Q[runner.py<br>queue + worker]
  Q -->|ENV_FILE=temp decrypted file| P[pytest in automation repo]
  P --> R[(data/runs/&lt;id&gt;<br>report.html · junit.xml · output.log · meta.json)]
  API --> G[gitwatch.py<br>fetch · incoming commits · pull]
  CI[CI/CD pipelines] --> CR[(CI_REPORTS_DIR)] --> API
```

## Configuration (`config/runner.env`)

| Variable | Default | Purpose |
|---|---|---|
| `SUITE_PATH` | `../qa-automation-showcase` | Automation repo to run |
| `TESTS_DIR` | `tests` | Folder to discover |
| `PYTHON_BIN` | `python` | Interpreter used for pytest |
| `CI_REPORTS_DIR` | `./data/ci-reports` | Folder where CI drops HTML reports |
| `SECRET_KEY`, `ENCRYPTION_KEY` | auto-generated into `data/.keys` | Session signing and env encryption. Set them explicitly in production and back them up |
| `RUN_TIMEOUT_SECONDS` | `3600` | Kill a run that hangs |

## Production notes

Put it behind HTTPS (reverse proxy), set `SECRET_KEY`/`ENCRYPTION_KEY` from a secret store, run it as a service
(systemd or Docker), and back up `data/` (run history) and the keys. Losing `ENCRYPTION_KEY` means re-uploading
environment files.

---

Built by **Nagarjuna H S**, QA Manager · [Portfolio](https://nagarjunahs1992.github.io/portfolio) · [LinkedIn](https://www.linkedin.com/in/nagarjuna-hs/)
