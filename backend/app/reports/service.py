"""Report export orchestration."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.reports.builder import ComplianceReportBuilder
from app.reports.exporters import export_csv, export_excel, export_json, export_pdf

REPORT_TYPES = {
    "compliance_report",
    "evidence_pack",
    "control_assessment",
    "gap_report",
    "auditor_evidence",
}

EXPORT_FORMATS = {"json", "csv", "excel", "pdf"}

CONTENT_TYPES = {
    "json": "application/json",
    "csv": "text/csv",
    "excel": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}

EXTENSIONS = {
    "json": "json",
    "csv": "csv",
    "excel": "xlsx",
    "pdf": "pdf",
}


class ReportExportService:
    def __init__(self, db: Session):
        self.db = db
        self.builder = ComplianceReportBuilder(db)

    def export(self, tenant_id: str, report_type: str, fmt: str) -> tuple[str, str, bytes]:
        if report_type not in REPORT_TYPES:
            raise ValueError(f"Unknown report type: {report_type}")
        if fmt not in EXPORT_FORMATS:
            raise ValueError(f"Unknown format: {fmt}")

        if report_type == "evidence_pack" and fmt == "json":
            report = self.builder.build_evidence_package(tenant_id)
        else:
            report = self.builder.build(tenant_id, report_type)

        if fmt == "json":
            content = export_json(report)
        elif fmt == "csv":
            content = export_csv(report, report_type)
        elif fmt == "excel":
            content = export_excel(report)
        elif fmt == "pdf":
            content = export_pdf(report)
        else:
            raise ValueError(f"Unsupported format: {fmt}")

        ext = EXTENSIONS[fmt]
        filename = f"grace-{report_type}-{tenant_id}.{ext}"
        return filename, CONTENT_TYPES[fmt], content
