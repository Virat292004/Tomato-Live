"""Interactive operator setup. Run inside the API container with a terminal."""

from getpass import getpass

from .auth import Login, hasher
from .core import transaction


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


if __name__ == "__main__":
    main()
