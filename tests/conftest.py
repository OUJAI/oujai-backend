import os

# Set deterministic configuration before application modules are imported.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["JWT_SECRET_KEY"] = "oujai-test-secret-key-for-hmac-sha256-only"
os.environ["JWT_ALGORITHM"] = "HS256"
