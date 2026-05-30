"""Export compliance reports to PDF, Excel, CSV, and JSON."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

HEADER_FILL = PatternFill(start_color="1A2332", end_color="1A2332", fill_type="solid")
HEADER_FONT = Font(bold=True, color="FFFFFF")


def export_json(report: dict) -> bytes:
    return json.dumps(report, indent=2, default=str).encode("utf-8")


def export_csv(report: dict, report_type: str) -> bytes:
    output = io.StringIO()
    if report_type == "evidence_pack":
        _write_evidence_lineage_csv(output, report)
    elif report_type == "gap_report":
        _write_gap_csv(output, report)
    else:
        _write_controls_csv(output, report)
    return output.getvalue().encode("utf-8")


def export_excel(report: dict) -> bytes:
    wb = Workbook()
    meta = report.get("report_metadata", {})
    summary = report.get("summary", {})

    ws_summary = wb.active
    ws_summary.title = "Summary"
    _write_summary_sheet(ws_summary, meta, summary, report)

    ws_controls = wb.create_sheet("Controls")
    _write_controls_sheet(ws_controls, report.get("controls") or report.get("control_status", []))

    ws_lineage = wb.create_sheet("Evidence Lineage")
    _write_lineage_sheet(ws_lineage, report.get("evidence_summary", {}).get("lineage", []))

    ws_failed = wb.create_sheet("Failed Controls")
    _write_failed_sheet(ws_failed, report.get("failed_controls", []))

    ws_review = wb.create_sheet("Manual Review")
    _write_review_sheet(ws_review, report.get("manual_review_items", []))

    ws_recs = wb.create_sheet("Recommendations")
    _write_recommendations_sheet(ws_recs, report.get("recommendations", []))

    ws_integrations = wb.create_sheet("Integrations")
    _write_integrations_sheet(ws_integrations, report.get("provider_integrations", []))

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def export_pdf(report: dict) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, topMargin=0.6 * inch, bottomMargin=0.6 * inch)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("Title", parent=styles["Heading1"], fontSize=16, spaceAfter=12)
    heading_style = ParagraphStyle("Heading", parent=styles["Heading2"], fontSize=12, spaceAfter=8)
    body = styles["Normal"]

    meta = report.get("report_metadata", {})
    summary = report.get("summary", {})
    story = [
        Paragraph("GRACE Compliance Report", title_style),
        Paragraph(f"<b>Tenant:</b> {meta.get('tenant_name', '')} ({meta.get('tenant_id', '')})", body),
        Paragraph(f"<b>Assessment Date:</b> {meta.get('assessment_date', 'N/A')}", body),
        Paragraph(f"<b>Generated:</b> {meta.get('generated_at', '')}", body),
        Spacer(1, 12),
        Paragraph("Executive Summary", heading_style),
    ]

    summary_data = [
        ["Metric", "Count"],
        ["Total Controls", str(summary.get("total_controls", 0))],
        ["Pass", str(summary.get("pass_count", 0))],
        ["Fail", str(summary.get("fail_count", 0))],
        ["Partial", str(summary.get("partial_count", 0))],
        ["Manual Review", str(summary.get("manual_review_count", 0))],
        ["No Evidence", str(summary.get("no_evidence_count", 0))],
        ["Evidence Items", str(summary.get("total_evidence_items", 0))],
    ]
    story.append(_pdf_table(summary_data))
    story.append(Spacer(1, 12))

    story.append(Paragraph("Provider Integrations", heading_style))
    int_rows = [["Provider", "Name", "Status", "Last Sync", "Evidence"]]
    for i in report.get("provider_integrations", [])[:10]:
        int_rows.append(
            [
                str(i.get("provider", "")),
                str(i.get("name", "")),
                str(i.get("status", "")),
                str(i.get("last_sync_at", ""))[:19],
                str(i.get("evidence_collected", 0)),
            ]
        )
    story.append(_pdf_table(int_rows))
    story.append(Spacer(1, 12))

    story.append(Paragraph("Control Status", heading_style))
    ctrl_rows = [["Control", "Name", "Status", "Confidence", "Coverage", "Evidence"]]
    controls = report.get("controls") or []
    for c in controls[:25]:
        ctrl_rows.append(
            [
                c.get("control_id", ""),
                (c.get("control_name") or "")[:30],
                c.get("status", ""),
                c.get("confidence") or "—",
                f"{c.get('coverage_percent')}%" if c.get("coverage_percent") is not None else "—",
                str(c.get("evidence_count", 0)),
            ]
        )
    story.append(_pdf_table(ctrl_rows))
    story.append(Spacer(1, 12))

    if report.get("failed_controls"):
        story.append(Paragraph("Failed Controls", heading_style))
        fail_rows = [["Control", "Status", "Reason", "Remediation"]]
        for c in report["failed_controls"][:15]:
            fail_rows.append(
                [
                    c.get("control_id", ""),
                    c.get("status", ""),
                    (c.get("reason") or "")[:40],
                    (c.get("remediation_action") or "")[:40],
                ]
            )
        story.append(_pdf_table(fail_rows))
        story.append(Spacer(1, 12))

    if report.get("manual_review_items"):
        story.append(Paragraph("Manual Review Items", heading_style))
        rev_rows = [["Control", "Reason", "Suggested", "Evidence"]]
        for m in report["manual_review_items"][:10]:
            rev_rows.append(
                [
                    m.get("control_id", ""),
                    (m.get("reason") or "")[:40],
                    m.get("suggested_result", ""),
                    str(m.get("evidence_count", 0)),
                ]
            )
        story.append(_pdf_table(rev_rows))
        story.append(Spacer(1, 12))

    story.append(Paragraph("Evidence Lineage (sample)", heading_style))
    lin_rows = [["Control", "Type", "Resource", "Raw Evidence ID", "API Source", "Hash"]]
    for row in report.get("evidence_summary", {}).get("lineage", [])[:20]:
        lin_rows.append(
            [
                row.get("control_id", ""),
                row.get("evidence_type", ""),
                (row.get("resource_id") or "")[:20],
                (row.get("raw_evidence_id") or "—")[:36],
                (row.get("api_source") or "")[:25],
                (row.get("payload_hash") or "")[:12],
            ]
        )
    story.append(_pdf_table(lin_rows))
    story.append(Spacer(1, 12))

    if report.get("recommendations"):
        story.append(Paragraph("Recommendations", heading_style))
        for rec in report["recommendations"][:10]:
            story.append(
                Paragraph(
                    f"• [{rec.get('priority', '').upper()}] {rec.get('recommendation', '')}",
                    body,
                )
            )

    doc.build(story)
    return buffer.getvalue()


def _pdf_table(rows: list[list[str]]) -> Table:
    table = Table(rows, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1A2332")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7FA")]),
            ]
        )
    )
    return table


def _write_summary_sheet(ws, meta: dict, summary: dict, report: dict) -> None:
    rows = [
        ("Tenant Name", meta.get("tenant_name")),
        ("Tenant ID", meta.get("tenant_id")),
        ("Assessment Date", meta.get("assessment_date")),
        ("Generated At", meta.get("generated_at")),
        ("Report Type", meta.get("report_type")),
        ("", ""),
        ("Total Controls", summary.get("total_controls")),
        ("Pass", summary.get("pass_count")),
        ("Fail", summary.get("fail_count")),
        ("Partial", summary.get("partial_count")),
        ("Manual Review", summary.get("manual_review_count")),
        ("No Evidence", summary.get("no_evidence_count")),
        ("Total Evidence Items", summary.get("total_evidence_items")),
        ("Connected Providers", summary.get("connected_providers")),
        ("Failed Controls", len(report.get("failed_controls", []))),
        ("Recommendations", len(report.get("recommendations", []))),
    ]
    for idx, (label, value) in enumerate(rows, start=1):
        ws.cell(row=idx, column=1, value=label)
        ws.cell(row=idx, column=2, value=value)
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 40


def _write_controls_sheet(ws, controls: list) -> None:
    headers = [
        "Control ID",
        "Control Name",
        "Status",
        "Confidence",
        "Coverage %",
        "Evidence Count",
        "Reason",
        "Remediation",
        "Last Assessed",
    ]
    ws.append(headers)
    _style_header_row(ws, 1)
    for c in controls:
        if isinstance(c, dict):
            ws.append(
                [
                    c.get("control_id"),
                    c.get("control_name"),
                    c.get("status"),
                    c.get("confidence"),
                    c.get("coverage_percent"),
                    c.get("evidence_count"),
                    c.get("reason"),
                    c.get("remediation_action"),
                    c.get("last_assessed_at"),
                ]
            )
        else:
            ws.append(
                [
                    c.control_id,
                    c.control_name,
                    c.status.value if hasattr(c.status, "value") else c.status,
                    c.confidence,
                    c.coverage_percent,
                    c.evidence_count,
                    c.reason,
                    c.remediation_action,
                    c.last_assessed_at.isoformat() if c.last_assessed_at else None,
                ]
            )


def _write_lineage_sheet(ws, lineage: list[dict]) -> None:
    headers = [
        "Control ID",
        "Control Name",
        "Evidence Type",
        "Resource ID",
        "Provider",
        "Result",
        "Passed",
        "Raw Evidence ID",
        "API Source",
        "Payload Hash",
        "Storage Path",
        "Collection Status",
    ]
    ws.append(headers)
    _style_header_row(ws, 1)
    for row in lineage:
        ws.append(
            [
                row.get("control_id"),
                row.get("control_name"),
                row.get("evidence_type"),
                row.get("resource_id"),
                row.get("provider"),
                row.get("result"),
                row.get("passed"),
                row.get("raw_evidence_id"),
                row.get("api_source"),
                row.get("payload_hash"),
                row.get("storage_path"),
                row.get("collection_status"),
            ]
        )


def _write_failed_sheet(ws, failed: list[dict]) -> None:
    headers = ["Control ID", "Control Name", "Status", "Reason", "Remediation", "Coverage %", "Confidence"]
    ws.append(headers)
    _style_header_row(ws, 1)
    for c in failed:
        ws.append(
            [
                c.get("control_id"),
                c.get("control_name"),
                c.get("status"),
                c.get("reason"),
                c.get("remediation_action"),
                c.get("coverage_percent"),
                c.get("confidence"),
            ]
        )


def _write_review_sheet(ws, items: list) -> None:
    headers = [
        "Control ID",
        "Control Name",
        "Reason",
        "Suggested Result",
        "Evidence Count",
        "Coverage %",
        "Confidence",
        "Remediation",
        "Reviewer Decision",
    ]
    ws.append(headers)
    _style_header_row(ws, 1)
    for m in items:
        data = m if isinstance(m, dict) else m.model_dump()
        ws.append(
            [
                data.get("control_id"),
                data.get("control_name"),
                data.get("reason"),
                data.get("suggested_result"),
                data.get("evidence_count"),
                data.get("coverage_percent"),
                data.get("confidence"),
                data.get("remediation_action"),
                data.get("reviewer_decision"),
            ]
        )


def _write_recommendations_sheet(ws, recs: list[dict]) -> None:
    headers = ["Priority", "Control ID", "Control Name", "Recommendation", "Reason"]
    ws.append(headers)
    _style_header_row(ws, 1)
    for r in recs:
        ws.append(
            [
                r.get("priority"),
                r.get("control_id"),
                r.get("control_name"),
                r.get("recommendation"),
                r.get("reason"),
            ]
        )


def _write_integrations_sheet(ws, integrations: list) -> None:
    headers = ["Provider", "Name", "Status", "Last Sync", "Failed Syncs", "Permission Issues", "Evidence"]
    ws.append(headers)
    _style_header_row(ws, 1)
    for i in integrations:
        data = i if isinstance(i, dict) else i.model_dump()
        ws.append(
            [
                data.get("provider"),
                data.get("name"),
                data.get("status"),
                data.get("last_sync_at"),
                data.get("failed_syncs"),
                data.get("permission_issues"),
                data.get("evidence_collected"),
            ]
        )


def _style_header_row(ws, row_num: int) -> None:
    for cell in ws[row_num]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT


def _write_controls_csv(output: io.StringIO, report: dict) -> None:
    controls = report.get("controls") or report.get("control_status", [])
    writer = csv.DictWriter(
        output,
        fieldnames=[
            "control_id",
            "control_name",
            "status",
            "confidence",
            "confidence_reason",
            "coverage_percent",
            "evidence_count",
            "reason",
            "remediation_action",
            "last_assessed_at",
        ],
    )
    writer.writeheader()
    for c in controls:
        if isinstance(c, dict):
            writer.writerow(
                {
                    "control_id": c.get("control_id"),
                    "control_name": c.get("control_name"),
                    "status": c.get("status"),
                    "confidence": c.get("confidence"),
                    "confidence_reason": c.get("confidence_reason"),
                    "coverage_percent": c.get("coverage_percent"),
                    "evidence_count": c.get("evidence_count"),
                    "reason": c.get("reason"),
                    "remediation_action": c.get("remediation_action"),
                    "last_assessed_at": c.get("last_assessed_at"),
                }
            )


def _write_gap_csv(output: io.StringIO, report: dict) -> None:
    writer = csv.DictWriter(
        output,
        fieldnames=["control_id", "control_name", "status", "reason", "remediation_action", "coverage_percent", "confidence"],
    )
    writer.writeheader()
    for c in report.get("failed_controls", []):
        writer.writerow(c)


def _write_evidence_lineage_csv(output: io.StringIO, report: dict) -> None:
    writer = csv.DictWriter(
        output,
        fieldnames=[
            "control_id",
            "control_name",
            "normalized_id",
            "evidence_type",
            "resource_id",
            "provider",
            "result",
            "passed",
            "raw_evidence_id",
            "api_source",
            "payload_hash",
            "storage_path",
            "collection_status",
        ],
    )
    writer.writeheader()
    for row in report.get("evidence_summary", {}).get("lineage", []):
        writer.writerow(row)
