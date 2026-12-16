"""Authentication and authorization for the approved integer-key schema.

This module is intentionally separate from legacy UUID-based authentication.
Tokens are explicitly typed so a legacy token cannot authenticate an approved
schema endpoint (or vice versa).
"""
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.contracts.approved_schema import ApplicationRole, department_scope_for_role
from app.core.config import settings
from app.db.session import get_db
from app.models.approved_models import AppUserRecord, RoleRecord

_PASSWORD_ITERATIONS = 310_000
_bearer = HTTPBearer(auto_error=False)
_APPROVED_ISSUER = "oujai-approved-api-v1"

APPROVED_ROLE_PERMISSIONS: dict[ApplicationRole, frozenset[str]] = {
    ApplicationRole.ADMIN: frozenset({"beds:read", "beds:write", "users:manage", "alerts:read", "alerts:manage"}),
    ApplicationRole.ER_OPERATOR: frozenset({"beds:read", "beds:write", "alerts:read", "alerts:manage"}),
    ApplicationRole.ICU_OPERATOR: frozenset({"beds:read", "beds:write", "alerts:read", "alerts:manage"}),
    ApplicationRole.GW_OPERATOR: frozenset({"beds:read", "beds:write", "alerts:read", "alerts:manage"}),
}


@dataclass(frozen=True)
class ApprovedPrincipal:
    user_id: int
    name: str
    email: str
    role_name: str
    department_scope: str | None
    is_active: bool


def hash_approved_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters.")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("ascii"), _PASSWORD_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${_PASSWORD_ITERATIONS}${salt}${digest}"


def verify_approved_password(password: str, encoded: str) -> bool:
    try:
        scheme, iterations_text, salt, expected = encoded.split("$", 3)
        if scheme != "pbkdf2_sha256" or int(iterations_text) != _PASSWORD_ITERATIONS:
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("ascii"), _PASSWORD_ITERATIONS
        ).hex()
        return hmac.compare_digest(actual, expected)
    except (AttributeError, TypeError, ValueError):
        return False


def _jwt_configuration() -> tuple[str, int]:
    secret = settings.jwt_secret_key or ""
    if len(secret) < 32 or settings.jwt_algorithm != "HS256":
        raise RuntimeError("Approved authentication is not configured.")
    if settings.access_token_expire_minutes <= 0:
        raise RuntimeError("ACCESS_TOKEN_EXPIRE_MINUTES must be positive.")
    return secret, settings.access_token_expire_minutes


def create_approved_access_token(user_id: int) -> tuple[str, int]:
    secret, lifetime_minutes = _jwt_configuration()
    expires_in = lifetime_minutes * 60
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": str(user_id),
            "iss": _APPROVED_ISSUER,
            "token_use": "approved_access",
            "iat": now,
            "exp": now + timedelta(seconds=expires_in),
        },
        secret,
        algorithm="HS256",
    )
    return token, expires_in


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _principal_from_row(user: AppUserRecord, role_name: str) -> ApprovedPrincipal:
    try:
        role = ApplicationRole(role_name)
        scope = department_scope_for_role(role.value)
    except ValueError:
        raise HTTPException(status_code=403, detail="User role is not recognized.") from None
    return ApprovedPrincipal(
        user_id=user.user_id,
        name=user.name,
        email=user.email,
        role_name=role.value,
        department_scope=scope,
        is_active=user.is_active,
    )


def authenticate_approved_user(db: Session, email: str, password: str) -> ApprovedPrincipal | None:
    row = db.execute(
        select(AppUserRecord, RoleRecord.name)
        .join(RoleRecord, RoleRecord.role_id == AppUserRecord.role_id)
        .where(func.lower(AppUserRecord.email) == email.strip().lower())
    ).one_or_none()
    if row is None:
        return None
    user, role_name = row
    if not user.is_active or not verify_approved_password(password, user.password_hash):
        return None
    return _principal_from_row(user, role_name)


def get_approved_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> ApprovedPrincipal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        secret, _ = _jwt_configuration()
        payload = jwt.decode(credentials.credentials, secret, algorithms=["HS256"], issuer=_APPROVED_ISSUER)
        if payload.get("token_use") != "approved_access":
            raise _unauthorized()
        subject = payload.get("sub")
        if not isinstance(subject, str) or not subject.isdigit() or int(subject) <= 0:
            raise _unauthorized()
        user_id = int(subject)
    except HTTPException:
        raise
    except (JWTError, RuntimeError, TypeError, ValueError):
        raise _unauthorized()

    row = db.execute(
        select(AppUserRecord, RoleRecord.name)
        .join(RoleRecord, RoleRecord.role_id == AppUserRecord.role_id)
        .where(AppUserRecord.user_id == user_id)
    ).one_or_none()
    if row is None:
        raise _unauthorized()
    user, role_name = row
    if not user.is_active:
        raise _unauthorized()
    return _principal_from_row(user, role_name)


def require_approved_permission(permission: str) -> Callable:
    def dependency(actor: ApprovedPrincipal = Depends(get_approved_current_user)) -> ApprovedPrincipal:
        try:
            role = ApplicationRole(actor.role_name)
        except ValueError:
            raise HTTPException(status_code=403, detail="User role is not recognized.") from None
        if permission not in APPROVED_ROLE_PERMISSIONS.get(role, frozenset()):
            raise HTTPException(status_code=403, detail="Insufficient permissions.")
        return actor
    return dependency
