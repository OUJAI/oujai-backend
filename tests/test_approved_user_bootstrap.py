from app.core.approved_security import verify_approved_password
from app.db.create_approved_user import hash_password


def test_bootstrap_cli_password_hash_is_compatible_with_login_verifier():
    encoded = hash_password("OUJAI-Bootstrap-Password-123")
    assert verify_approved_password("OUJAI-Bootstrap-Password-123", encoded)
    assert not verify_approved_password("incorrect-password", encoded)
