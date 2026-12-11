from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings, validate_runtime_settings

validate_runtime_settings(settings)

if settings.database_url is None:
    raise RuntimeError("Database URL is not configured.")

DATABASE_URL = settings.database_url
engine_options = {"pool_pre_ping": True}

if DATABASE_URL.drivername.startswith("sqlite"):
    engine_options["connect_args"] = {"check_same_thread": False}
    if ":memory:" in (DATABASE_URL.database or ""):
        engine_options["poolclass"] = StaticPool

engine = create_engine(DATABASE_URL, **engine_options)

if DATABASE_URL.drivername.startswith("postgresql"):

    @event.listens_for(engine, "connect")
    def set_postgresql_statement_timeout(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute(
                "SELECT set_config('statement_timeout', %s, false)",
                (str(settings.db_statement_timeout_ms),),
            )
        finally:
            cursor.close()

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
