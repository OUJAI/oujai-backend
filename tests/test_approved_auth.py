import pytest

from app.contracts.approved_schema import ApplicationRole, department_scope_for_role
from app.core.approved_security import (
    create_approved_access_token,
    hash_approved_password,
    verify_approved_password,
)


def test_approved_password_hash_uses_pbkdf2_and_verifies():
    encoded = hash_approved_password("OUJAI-Strong-Test-Password")
    assert encoded.startswith("pbkdf2_sha256$310000$")
    assert verify_approved_password("OUJAI-Strong-Test-Password", encoded)
    assert not verify_approved_password("wrong-password", encoded)


def test_approved_password_rejects_short_password():
    with pytest.raises(ValueError):
        hash_approved_password("short")


def test_approved_role_scope_is_derived_from_database_role():
    assert department_scope_for_role(ApplicationRole.ADMIN.value) is None
    assert department_scope_for_role(ApplicationRole.ER_OPERATOR.value) == "ER"
    assert department_scope_for_role(ApplicationRole.ICU_OPERATOR.value) == "ICU"
    assert department_scope_for_role(ApplicationRole.GW_OPERATOR.value) == "GW"
    with pytest.raises(PermissionError):
        department_scope_for_role("UNKNOWN")


def test_approved_token_is_explicitly_typed():
    token, expires_in = create_approved_access_token(42)
    assert token
    assert expires_in > 0
