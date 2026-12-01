"""Set a user's password from the command line, e.g. when the admin password is forgotten.

    python -m api.reset_password admin MyNewPassword
    python -m api.reset_password ali NewPass123

Uses the same database as the API (DATABASE_URL, default ./data/oods.db).
With Docker:
    docker compose exec backend python -m api.reset_password admin MyNewPassword
"""
import sys

from api.db import Database


def main(argv) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 1
    username, password = argv[1], argv[2]
    if len(password) < 6:
        print("Password must be at least 6 characters.")
        return 1
    if Database().set_password(username, password):
        print(f"Password changed for '{username}'. Log in with the new password.")
        return 0
    print(f"No user called '{username}'.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
