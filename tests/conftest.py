import os

# Set deterministic configuration before application modules are imported.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["JWT_SECRET_KEY"] = "oujai-test-secret-key-for-hmac-sha256-only"
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["CORS_ALLOWED_ORIGINS"] = "http://localhost:5173,http://127.0.0.1:5173"
os.environ["DB_STATEMENT_TIMEOUT_MS"] = "5000"
os.environ.pop("JWT_SECRET_KEY_FILE", None)
