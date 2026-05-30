import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import StatusBadge from "../components/StatusBadge";
import { formatDateTime, formatPercent, formatStatus } from "../utils/format";

const DECISIONS = ["pass", "fail", "partial", "no_evidence", "defer"];

export default function ReviewQueue({ tenantId }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [message, setMessage] = useState(null);
  const [submitting, setSubmitting] = useState(null);
  const [drafts, setDrafts] = useState({});

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.getReviewQueue(tenantId);
      setItems(data);
      setError(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [tenantId]);

  useEffect(() => {
    load();
  }, [load]);

  const updateDraft = (controlId, field, value) => {
    setDrafts((prev) => ({
      ...prev,
      [controlId]: { ...prev[controlId], [field]: value },
    }));
  };

  const submitDecision = async (controlId) => {
    const draft = drafts[controlId] || {};
    if (!draft.decision) {
      setMessage({ type: "error", text: "Select a decision before submitting." });
      return;
    }
    setSubmitting(controlId);
    setMessage(null);
    try {
      await api.submitReviewDecision(tenantId, controlId, {
        decision: draft.decision,
        notes: draft.notes || null,
        reviewer: draft.reviewer || "reviewer",
      });
      setMessage({ type: "success", text: `Review submitted for ${controlId}.` });
      await load();
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setSubmitting(null);
    }
  };

  if (loading) return <p className="text-muted">Loading review queue...</p>;
  if (error) return <div className="alert alert-error">{error}</div>;

  return (
    <div>
      <h2 className="page-title">Review Queue</h2>
      <p className="page-subtitle">
        Controls requiring manual review due to permission gaps, API failures, or incomplete evidence.
      </p>

      {message && <div className={`alert alert-${message.type}`}>{message.text}</div>}

      {items.length === 0 ? (
        <div className="card">
          <p className="text-muted">No controls pending manual review.</p>
        </div>
      ) : (
        <div className="review-list">
          {items.map((item) => (
            <div key={item.control_id} className="card review-card">
              <div className="review-card-header">
                <div>
                  <h3>{item.control_name}</h3>
                  <span className="text-muted"><code>{item.control_id}</code> · {item.framework}</span>
                </div>
                <StatusBadge status={item.status} />
              </div>

              <div className="review-meta">
                <div><strong>Reason:</strong> {item.reason || "—"}</div>
                <div><strong>Suggested result:</strong> {formatStatus(item.suggested_result)}</div>
                <div><strong>Evidence:</strong> {item.evidence_summary} ({item.evidence_count} items)</div>
                <div><strong>Coverage:</strong> {formatPercent(item.coverage_percent)} · <strong>Confidence:</strong> {item.confidence ? formatStatus(item.confidence) : "—"}</div>
                {item.remediation_action && (
                  <div><strong>Remediation:</strong> {item.remediation_action}</div>
                )}
                {item.reviewer_decision && (
                  <div className="review-decision-record">
                    <strong>Previous decision:</strong> {formatStatus(item.reviewer_decision)}
                    {item.reviewer_notes && ` — ${item.reviewer_notes}`}
                    {item.reviewed_at && <span className="text-muted"> ({formatDateTime(item.reviewed_at)})</span>}
                  </div>
                )}
              </div>

              <div className="review-form">
                <div className="form-group inline">
                  <label>Decision</label>
                  <select
                    value={drafts[item.control_id]?.decision || ""}
                    onChange={(e) => updateDraft(item.control_id, "decision", e.target.value)}
                  >
                    <option value="">Select…</option>
                    {DECISIONS.map((d) => (
                      <option key={d} value={d}>{formatStatus(d)}</option>
                    ))}
                  </select>
                </div>
                <div className="form-group inline grow">
                  <label>Notes</label>
                  <input
                    placeholder="Reviewer notes"
                    value={drafts[item.control_id]?.notes || ""}
                    onChange={(e) => updateDraft(item.control_id, "notes", e.target.value)}
                  />
                </div>
                <button
                  className="btn btn-primary"
                  onClick={() => submitDecision(item.control_id)}
                  disabled={submitting === item.control_id}
                >
                  {submitting === item.control_id ? "Saving…" : "Submit Review"}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="actions">
        <button className="btn btn-secondary" onClick={load}>Refresh</button>
      </div>
    </div>
  );
}
