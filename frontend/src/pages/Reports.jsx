import { useState } from "react";
import { api } from "../api/client";

const FORMATS = [
  { id: "json", label: "JSON" },
  { id: "csv", label: "CSV" },
  { id: "excel", label: "Excel" },
  { id: "pdf", label: "PDF" },
];

const REPORTS = [
  {
    id: "compliance_report",
    title: "Compliance Report",
    description: "Full report: tenant info, integrations, controls, evidence lineage, gaps, and recommendations.",
    formats: ["json", "csv", "excel", "pdf"],
  },
  {
    id: "evidence_pack",
    title: "Evidence Package",
    description: "JSON evidence package with raw evidence references and full lineage per control.",
    formats: ["json", "csv", "excel", "pdf"],
  },
  {
    id: "control_assessment",
    title: "Control Assessment Report",
    description: "Control statuses, confidence, coverage, and framework mappings.",
    formats: ["json", "csv", "excel", "pdf"],
  },
  {
    id: "gap_report",
    title: "Gap Report",
    description: "Failed controls, manual review items, failed resources, and remediation guidance.",
    formats: ["json", "csv", "excel", "pdf"],
  },
  {
    id: "auditor_evidence",
    title: "Auditor Evidence Report",
    description: "Audit-ready package with findings traced to raw evidence IDs and payload hashes.",
    formats: ["json", "csv", "excel", "pdf"],
  },
];

export default function Reports({ tenantId }) {
  const [downloading, setDownloading] = useState(null);
  const [message, setMessage] = useState(null);

  const download = async (reportType, format) => {
    const key = `${reportType}-${format}`;
    setDownloading(key);
    setMessage(null);
    try {
      await api.downloadReport(tenantId, reportType, format);
      setMessage({ type: "success", text: `${reportType.replaceAll("_", " ")} (${format.toUpperCase()}) downloaded.` });
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setDownloading(null);
    }
  };

  return (
    <div>
      <h2 className="page-title">Reports</h2>
      <p className="page-subtitle">
        Export compliance evidence and assessment reports. Every finding traces back to raw evidence
        via evidence ID, API source, and payload hash.
      </p>

      {message && <div className={`alert alert-${message.type}`}>{message.text}</div>}

      <div className="card report-includes">
        <h3>Report Contents</h3>
        <ul className="report-include-list">
          <li>Tenant name and assessment date</li>
          <li>Provider integrations and sync status</li>
          <li>Control status with confidence and coverage</li>
          <li>Evidence summary with raw evidence references</li>
          <li>Failed controls and manual review items</li>
          <li>Remediation recommendations</li>
        </ul>
      </div>

      <div className="report-grid">
        {REPORTS.map((report) => (
          <div key={report.id} className="card report-card">
            <h3>{report.title}</h3>
            <p className="text-muted">{report.description}</p>
            <div className="report-actions">
              {FORMATS.filter((f) => report.formats.includes(f.id)).map((fmt) => (
                <button
                  key={fmt.id}
                  className={`btn btn-sm ${fmt.id === "json" ? "btn-primary" : "btn-secondary"}`}
                  onClick={() => download(report.id, fmt.id)}
                  disabled={downloading === `${report.id}-${fmt.id}`}
                >
                  {downloading === `${report.id}-${fmt.id}` ? "Exporting…" : fmt.label}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
