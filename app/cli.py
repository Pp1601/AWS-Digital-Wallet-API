"""Operator commands: python -m app.cli create-admin --email E (password in ADMIN_PASSWORD)."""

import argparse
import os
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError

from app.auth import service
from app.db import SessionLocal
from app.errors import DomainError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create-admin").add_argument("--email", required=True)
    args = parser.parse_args(argv)

    try:
        # same check as the API: an address that login rejects would be a useless admin
        email = TypeAdapter(EmailStr).validate_python(args.email.strip()).lower()
    except ValidationError:
        print("invalid email", file=sys.stderr)
        return 2

    with SessionLocal() as session:
        user = service.find_by_email(session, email)
        if user:
            user.role = "admin"
            message = f"promoted {email}"
        else:
            password = os.environ.get("ADMIN_PASSWORD")
            if password is None:
                print("set ADMIN_PASSWORD to create a new admin", file=sys.stderr)
                return 2
            try:
                service.register(session, email, password, role="admin")
            except DomainError as exc:
                print(exc.message, file=sys.stderr)
                return 2
            message = f"created admin {email}"
        session.commit()
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
