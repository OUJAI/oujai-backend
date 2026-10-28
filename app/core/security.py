from app.models.domain import UserRole

ROLE_PERMISSIONS: dict[UserRole, set[str]] = {
    UserRole.ADMIN: {"beds:read", "beds:write", "episodes:write", "alerts:ack", "users:manage", "forecasts:read"},
    UserRole.BED_MANAGER: {"beds:read", "beds:write", "episodes:write", "alerts:ack", "forecasts:read"},
    UserRole.NURSE: {"beds:read", "beds:write", "alerts:ack", "forecasts:read"},
    UserRole.DOCTOR: {"beds:read", "episodes:write", "alerts:ack", "forecasts:read"},
    UserRole.VIEWER: {"beds:read", "forecasts:read"},
}

def has_permission(role: UserRole, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())
