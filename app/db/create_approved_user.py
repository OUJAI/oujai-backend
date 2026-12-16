"""Create an approved-schema application user using migration-owner credentials.

Passwords are prompted interactively and are never accepted as CLI arguments or
stored in shell history. Run only after the approved schema and role catalogue
have been migrated and seeded.
"""
import argparse
import getpass
import hashlib
import hmac
import re
import secrets

import psycopg

from app.core.config import resolve_database_url

APPROVED_ROLES = ("ADMIN", "ER_OPERATOR", "ICU_OPERATOR", "GW_OPERATOR")
PASSWORD_ITERATIONS = 310_000
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters.")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("ascii"), PASSWORD_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt}${digest}"


def create_user(name: str, email: str, role_name: str, password: str) -> int:
    normalized_email = email.strip().lower()
    if not name.strip() or len(name.strip()) > 100:
        raise ValueError("Name must contain 1 to 100 characters.")
    if len(normalized_email) > 254 or not EMAIL_PATTERN.fullmatch(normalized_email):
        raise ValueError("A valid email address is required.")
    if role_name not in APPROVED_ROLES:
        raise ValueError("Role is not part of the approved role catalogue.")

    database_url = resolve_database_url("migration")
    if database_url is None or not database_url.drivername.startswith("postgresql"):
        raise RuntimeError("PostgreSQL migration-owner credentials are required.")
    dsn = database_url.render_as_string(hide_password=False).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )

    with psycopg.connect(dsn) as connection:
        role_row = connection.execute(
            "SELECT role_id FROM role WHERE name = %s",
            (role_name,),
        ).fetchone()
        if role_row is None:
            raise RuntimeError("Approved roles are not seeded; run the approved directory seed first.")

        row = connection.execute(
            """
            INSERT INTO app_user (role_id, name, email, password_hash, is_active)
            VALUES (%s, %s, %s, %s, TRUE)
            RETURNING user_id
            """,
            (role_row[0], name.strip(), normalized_email, hash_password(password)),
        ).fetchone()
        user_id = int(row[0])

    return user_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an OUJAI approved-schema user.")
    parser.add_argument("--name", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--role", required=True, choices=APPROVED_ROLES)
    args = parser.parse_args()

    password = getpass.getpass("New password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if not hmac.compare_digest(password, confirmation):
        raise SystemExit("Passwords do not match.")
    try:
        user_id = create_user(args.name, args.email, args.role, password)
    except (ValueError, RuntimeError, psycopg.Error) as exc:
        raise SystemExit(str(exc)) from exc

    print("Approved user created successfully.")
    print(f"user_id: {user_id}")
    print(f"email: {args.email.strip().lower()}")
    print(f"role: {args.role}")


if __name__ == "__main__":
    main()
