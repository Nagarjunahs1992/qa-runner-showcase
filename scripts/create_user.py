"""Add or update an account:  python scripts/create_user.py <username> <admin|tester>"""
import getpass
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import auth, settings  # noqa: E402

if len(sys.argv) != 3 or sys.argv[2] not in auth.ROLES:
    sys.exit("usage: python scripts/create_user.py <username> <admin|tester>")
username, role = sys.argv[1], sys.argv[2]
password = getpass.getpass(f"Password for {username}: ")
if len(password) < 8:
    sys.exit("password must be at least 8 characters")
users = auth.load_users()
users[username] = {"username": username, "role": role, "password_hash": auth.hash_password(password)}
settings.USERS_FILE.write_text(json.dumps({"users": list(users.values())}, indent=2))
print(f"saved {username} ({role}) to {settings.USERS_FILE}")
