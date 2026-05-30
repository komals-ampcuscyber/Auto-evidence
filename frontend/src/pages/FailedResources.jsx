import { useCallback, useEffect, useState } from "react";
import { api, PROVIDER_LABELS } from "../api/client";
import { formatDateTime } from "../utils/format";

export default function FailedResources({ tenantId }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.getFailedResources(tenantId);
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

  if (loading) return <p className="text-muted">Loading failed resources...</p>;
  if (error) return <div className="alert alert-error">{error}</div>;

  const collectionErrors = items.filter((i) => i.source === "collection_error");
  const evalFailures = items.filter((i) => i.source === "evaluation");

  return (
    <div>
      <h2 className="page-title">Failed Resources</h2>
      <p className="page-subtitle">
        Resources and API calls that failed collection or compliance evaluation.
      </p>

      <div className="stats-grid">
        <div className="card stat-card">
          <div className="value">{items.length}</div>
          <div className="label">Total Failures</div>
        </div>
        <div className="card stat-card">
          <div className="value" style={{ color: "var(--error)" }}>{collectionErrors.length}</div>
          <div className="label">Collection Errors</div>
        </div>
        <div className="card stat-card">
          <div className="value" style={{ color: "var(--warning)" }}>{evalFailures.length}</div>
          <div className="label">Evaluation Failures</div>
        </div>
      </div>

      <div className="card table-scroll">
        <table className="table">
          <thead>
            <tr>
              <th>Resource</th>
              <th>Type</th>
              <th>Provider</th>
              <th>Reason</th>
              <th>Remediation</th>
              <th>When</th>
            </tr>
          </thead>
          <tbody>
            {items.length === 0 ? (
              <tr><td colSpan={6} className="text-muted">No failed resources.</td></tr>
            ) : items.map((item, idx) => (
              <tr key={`${item.resource_id}-${item.collected_at}-${idx}`}>
                <td className="mono">{item.resource_id}</td>
                <td><code>{item.evidence_type}</code></td>
                <td>{PROVIDER_LABELS[item.provider] ?? item.provider}</td>
                <td style={{ maxWidth: "280px" }}>{item.reason}</td>
                <td style={{ maxWidth: "280px", fontSize: "0.875rem" }}>{item.remediation}</td>
                <td>{formatDateTime(item.collected_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="actions">
        <button className="btn btn-secondary" onClick={load}>Refresh</button>
      </div>
    </div>
  );
}
