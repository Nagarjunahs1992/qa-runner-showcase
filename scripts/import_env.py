"""Encrypt an existing .env file into the runner:  python scripts/import_env.py path/to/local.env [name]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import envstore  # noqa: E402

if len(sys.argv) not in (2, 3):
    sys.exit("usage: python scripts/import_env.py <file.env> [name]")
src = Path(sys.argv[1])
name = sys.argv[2] if len(sys.argv) == 3 else src.stem
envstore.save(name, src.read_text())
print(f"encrypted {src} as environment '{name}'")
