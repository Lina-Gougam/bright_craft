import sqlite3
from pathlib import Path
from typing import Generator, Optional, Union
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from app.config import get_settings

settings = get_settings()
db_url = settings.get_database_url()

connect_args = {"check_same_thread": False} if "sqlite" in db_url else {}

engine = create_engine(
    db_url,
    connect_args=connect_args,
    echo=settings.debug,
)


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if hasattr(dbapi_connection, "cursor"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.execute("PRAGMA journal_mode = WAL;")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_session() -> Generator[Session, None, None]:
    """Dependency for providing a transactional database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


get_db = get_session


def get_raw_connection(db_path: Optional[Union[str, Path]] = None) -> sqlite3.Connection:
    """Returns a raw sqlite3 Connection configured with foreign keys, WAL mode, and sqlite3.Row."""
    target_path = Path(db_path) if db_path is not None else settings.db_path
    target_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db(db_path: Optional[Union[str, Path]] = None, reset: bool = True) -> Path:
    """Initializes the database using raw sqlite3 executescript with schema and seed configuration."""
    target_path = Path(db_path) if db_path is not None else settings.db_path
    engine.dispose()

    if reset and target_path.exists():
        try:
            target_path.unlink()
        except OSError:
            pass
        wal_file = target_path.with_name(target_path.name + "-wal")
        if wal_file.exists():
            try:
                wal_file.unlink()
            except OSError:
                pass
        shm_file = target_path.with_name(target_path.name + "-shm")
        if shm_file.exists():
            try:
                shm_file.unlink()
            except OSError:
                pass

    target_path.parent.mkdir(parents=True, exist_ok=True)

    with open(settings.schema_path, "r", encoding="utf-8") as f:
        schema_sql = f.read()
    with open(settings.config_seed_path, "r", encoding="utf-8") as f:
        config_seed_sql = f.read()

    conn = sqlite3.connect(str(target_path))
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executescript(schema_sql)
        conn.executescript(config_seed_sql)
        conn.commit()
    finally:
        conn.close()

    return target_path
