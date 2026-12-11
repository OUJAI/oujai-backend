import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.models.db_models import User
from app.models.domain import UserRole


ROLE_PERMISSIONS: dict[UserRole, set[str]] = {
    UserRole.ADMIN: {"beds:read", "beds:write", "episodes:write", "alerts:ack", "users:manage", "forecasts:read"},
    UserRole.BED_MANAGER: {"beds:read", "beds:write", "episodes:write", "alerts:ack", "forecasts:read"},
    UserRole.NURSE: {"beds:read", "beds:write", "alerts:ack", "forecasts:read"},
    UserRole.DOCTOR: {"beds:read", "episodes:write", "alerts:ack", "forecasts:read"},
    UserRole.VIEWER: {"beds:read", "forecasts:read"},
}

VALID_DEPARTMENTS = frozenset({"ER", "ICU", "GW"})

# Keep these module-level names stable for tests and operational diagnostics.
JWT_SECRET_KEY = settings.jwt_secret_key or ""
JWT_ALGORITHM = settings.jwt_algorithm
ACCESS_TOKEN_EXPIRE_MINUTES = settings.access_token_expire_minutes
_PASSWORD_ITERATIONS = 310_000
_bearer = HTTPBearer(auto_error=False)


def has_permission(role: UserRole, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())


def get_accessible_department(user: User) -> str | None:
    """Return the user's department scope; None means hospital-wide ADMIN access."""
    try:
        role = UserRole[user.role]
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User role is not recognized.",
        )

    if role is UserRole.ADMIN:
        return None

    if user.assigned_department not in VALID_DEPARTMENTS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A valid department assignment is required.",
        )

    return user.assigned_department


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters.")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("ascii"), _PASSWORD_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256\u0024{_PASSWORD_ITERATIONS}\u0024{salt}\u0024{digest}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, iterations, salt, expected = encoded.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("ascii"), int(iterations)
        ).hex()
        return hmac.compare_digest(actual, expected)
    except (TypeError, ValueError):
        return False


def create_access_token(user_id: UUID | str) -> tuple[str, int]:
    if not JWT_SECRET_KEY or len(JWT_SECRET_KEY) < 32:
        raise RuntimeError("JWT_SECRET_KEY must be configured with at least 32 characters.")
    if JWT_ALGORITHM != "HS256":
        raise RuntimeError("Only HS256 is supported for JWT signing.")
    if ACCESS_TOKEN_EXPIRE_MINUTES <= 0:
        raise RuntimeError("ACCESS_TOKEN_EXPIRE_MINUTES must be positive.")

    expires_in = ACCESS_TOKEN_EXPIRE_MINUTES * 60
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
    token = jwt.encode(
        {"sub": str(user_id), "exp": expires_at},
        JWT_SECRET_KEY,
        algorithm="HS256",
    )
    return token, expires_in


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized
    if not JWT_SECRET_KEY or len(JWT_SECRET_KEY) < 32 or JWT_ALGORITHM != "HS256":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        )
    try:
        payload = jwt.decode(
            credentials.credentials, JWT_SECRET_KEY, algorithms=["HS256"]
        )
        subject = payload.get("sub")
        user_id = UUID(subject)
    except (JWTError, TypeError, ValueError):
        raise unauthorized

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


def require_permission(permission: str) -> Callable:
    def dependency(user: User = Depends(get_current_user)) -> User:
        try:
            role = UserRole[user.role]
        except KeyError:
            raise HTTPException(status_code=403, detail="User role is not recognized.")
        if not has_permission(role, permission):
            raise HTTPException(status_code=403, detail="Insufficient permissions.")
        return user

    return dependency
