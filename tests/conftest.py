import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="qa-runner-test-"))

# a tiny fake suite so the runner's own tests don't depend on the real automation repo
SUITE = TMP / "suite"
(SUITE / "tests" / "smoke").mkdir(parents=True)
(SUITE / "tests" / "smoke" / "test_demo.py").write_text(
    'import os, pytest\n'
    'def test_env_file_is_passed():\n    """Runner passes the decrypted env file."""\n'
    '    assert open(os.environ["ENV_FILE"]).read().startswith("BASE_URL=")\n'
    '@pytest.mark.parametrize("n", [1, 2])\n'
    'def test_numbers(n):\n    """Parametrised example."""\n    assert n > 0\n')
(SUITE / "pytest.ini").write_text("[pytest]\n")

os.environ.update(DATA_DIR=str(TMP / "data"), SUITE_PATH=str(SUITE), PYTHON_BIN=sys.executable,
                  SECRET_KEY="test-secret", ENCRYPTION_KEY="")
sys.path.insert(0, str(ROOT))


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(TMP, ignore_errors=True)
