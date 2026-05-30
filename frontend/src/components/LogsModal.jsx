import { useEffect, useState } from "react";
import { api } from "../api/client";

export default function LogsModal({ integrationId, providerName, onClose }) {
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    api
      .getIntegrationLogs(integrationId)
      .then(setLogs)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [integrationId]);

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3>Sync Logs — {providerName}</h3>
          <button className="modal-close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </div>
        <div className="modal-body">
          {loading && <p className="text-muted">Loading logs...</p>}
          {error && <div className="alert alert-error">{error}</div>}
          {!loading && !error && logs.length === 0 && (
            <p className="text-muted">No sync jobs recorded yet.</p>
          )}
          {!loading && logs.length > 0 && (
            <table className="table">
              <thead>
                <tr>
                  <th>Status</th>
                  <th>Started</th>
                  <th>Completed</th>
                  <th>Error</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((log) => (
                  <tr key={log.job_id}>
                    <td>
                      <span className={`badge badge-${log.status === "completed" ? "active" : log.status === "failed" ? "error" : "pending"}`}>
                        {log.status}
                      </span>
                    </td>
                    <td>{log.started_at ? new Date(log.started_at).toLocaleString() : "—"}</td>
                    <td>{log.completed_at ? new Date(log.completed_at).toLocaleString() : "—"}</td>
                    <td className="log-error">{log.error_message || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
