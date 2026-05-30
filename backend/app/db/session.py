"""Database session management."""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

settings = get_settings()
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app.db.models import Base
    from app.db.migrate import run_migrations
    from app.pipeline.control_mapping.provision import provision_control_library

    run_migrations()
    Base.metadata.create_all(bind=engine)
    run_migrations()

    db = SessionLocal()
    try:
        provision_control_library(db)
    finally:
        db.close()
