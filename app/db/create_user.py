import argparse
from getpass import getpass

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.db_models import User


ROLES = ("ADMIN", "BED_MANAGER", "NURSE", "DOCTOR", "VIEWER")
DEPARTMENTS = ("ER", "ICU", "GW")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a local OUJAI application user.")
    parser.add_argument("--username", required=True)
    parser.add_argument("--role", required=True, choices=ROLES)
    parser.add_argument("--department", choices=DEPARTMENTS)
    args = parser.parse_args()

    if args.role != "ADMIN" and args.department is None:
        parser.error("A department is required for every non-ADMIN user.")

    password = getpass("Password (minimum 12 characters): ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        parser.error("Passwords do not match.")

    with SessionLocal() as db:
        existing = db.scalar(select(User).where(User.username == args.username))
        if existing is not None:
            parser.error("That username already exists.")
        user = User(
            username=args.username,
            password_hash=hash_password(password),
            role=args.role,
            assigned_department=args.department,
            is_active=True,
        )
        db.add(user)
        db.commit()

    print(f"Created {args.role} user: {args.username}")
    if args.role == "ADMIN":
        print("Access scope: all departments")
    else:
        print(f"Access scope: {args.department}")


if __name__ == "__main__":
    main()
