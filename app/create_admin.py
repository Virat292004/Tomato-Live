"""Interactive operator setup. Run inside the API container with a terminal."""

from getpass import getpass
import os
import sys

from argon2 import extract_parameters

from .auth import Login, hasher
from .core import transaction


def bootstrap():
    """Provision a missing operator only. Never promote or reset existing accounts."""
    email = os.environ["BOOTSTRAP_ADMIN_EMAIL"].strip().lower()
    digest = os.environ["BOOTSTRAP_ADMIN_HASH"]
    if "@" not in email or not digest.startswith("$argon2id$"):
        raise SystemExit("Invalid administrator configuration")
    extract_parameters(digest)
    with transaction() as db:
        created = db.one(
            """insert into users(role,email,password) values('ADMIN',%s,%s)
            on conflict do nothing returning id""",
            email,
            digest,
        )
    print("Created administrator." if created else "Existing account unchanged.")


def main():
    email = input("New admin email: ").strip().lower()
    password = getpass("New password (12+ characters): ")
    if len(password) < 12 or password != getpass("Repeat password: "):
        raise SystemExit("Password too short or confirmation mismatch.")
    if "@" not in email or len(email) > 200 or len(password) > 128:
        raise SystemExit("Use a valid email and a password up to 128 characters.")
    credentials = Login(email=email, password=password)
    with transaction() as db:
        created = db.one(
            """insert into users(role,email,password) values('ADMIN',%s,%s)
            on conflict do nothing returning id""",
            credentials.email,
            hasher.hash(credentials.password),
        )
        if not created:
            raise SystemExit("That email is already registered. No changes made.")
    print("Created administrator account.")


if __name__ == "__main__" and sys.argv[1:] == ["--from-hash"]:
    bootstrap()
elif __name__ == "__main__":
    main()
