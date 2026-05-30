"""Reporting framework views derived from SCF controls."""

from sqlalchemy.orm import Session

from app.db.models import FrameworkControlView


def get_framework_views(
    db: Session,
    scf_control_id: str,
    reporting_framework: str | None = None,
) -> list[FrameworkControlView]:
    query = db.query(FrameworkControlView).filter(
        FrameworkControlView.scf_control_id == scf_control_id
    )
    if reporting_framework:
        query = query.filter(FrameworkControlView.reporting_framework == reporting_framework)
    return query.all()


def list_reporting_frameworks(db: Session) -> list[str]:
    rows = db.query(FrameworkControlView.reporting_framework).distinct().all()
    return sorted(r[0] for r in rows)
