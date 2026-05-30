import { useCallback, useEffect, useState } from "react";
import { api, PROVIDER_LABELS } from "../api/client";
import StatusBadge from "../components/StatusBadge";
import { formatDateTime } from "../utils/format";

export default function IntegrationStatus({ tenantId }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [message, setMessage] = useState(null);
  const [syncing, setSyncing] = useState(null);
  const [scfRunning, setScfRunning] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.getIntegrationStatus(tenantId);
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

  const handleSync = async (item) => {
    setSyncing(item.integration_id);
    setMessage(null);
    try {
      const result = await api.syncIntegration(item.integration_id);
      setMessage({ type: "success", text: result.message });
      await load();
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setSyncing(null);
    }
  };

  const handleScfCollect = async () => {
    setScfRunning(true);
    setMessage(null);
    try {
      const result = await api.collectScfEvidence(tenantId);
      setMessage({
        type: "success",
        text: `${result.message} (task ${result.task_id?.slice(0, 8)}…)`,
      });
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setScfRunning(false);
    }
  };

  if (loading) return <p className="text-muted">Loading integration status...</p>;
  if (error) return <div className="alert alert-error">{error}</div>;

  const connected = items.filter((i) => i.connected).length;
  const totalFailed = items.reduce((n, i) => n + i.failed_syncs, 0);
  const totalPermission = items.reduce((n, i) => n + i.permission_issues, 0);

  return (
    <div>
      <h2 className="page-title">Integration Status</h2>
      <p className="page-subtitle">
        Connected providers, sync health, and SCF matrix evidence collection.
      </p>

      {message && <div className={`alert alert-${message.type}`}>{message.text}</div>}

      <div className="stats-grid">
        <div className="card stat-card">
          <div className="value">{items.length}</div>
          <div className="label">Integrations</div>
        </div>
        <div className="card stat-card">
          <div className="value" style={{ color: "var(--success)" }}>{connected}</div>
          <div className="label">Connected</div>
        </div>
        <div className="card stat-card">
          <div className="value" style={{ color: "var(--error)" }}>{totalFailed}</div>
          <div className="label">Failed Syncs</div>
        </div>
        <div className="card stat-card">
          <div className="value" style={{ color: "var(--warning)" }}>{totalPermission}</div>
          <div className="label">Permission Issues</div>
        </div>
      </div>

      <div className="card">
        <h3>Providers</h3>
        {items.length === 0 ? (
          <p className="text-muted">No integrations configured. Connect a provider first.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Provider</th>
                <th>Name</th>
                <th>Status</th>
                <th>Last Sync</th>
                <th>Failed Syncs</th>
                <th>Permission Issues</th>
                <th>Evidence</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.integration_id}>
                  <td>{PROVIDER_LABELS[item.provider] ?? item.provider}</td>
                  <td>{item.name}</td>
                  <td><StatusBadge status={item.status} /></td>
                  <td>{formatDateTime(item.last_sync_at)}</td>
                  <td>{item.failed_syncs > 0 ? <span className="text-error">{item.failed_syncs}</span> : "0"}</td>
                  <td>{item.permission_issues > 0 ? <span className="text-warning">{item.permission_issues}</span> : "0"}</td>
                  <td>{item.evidence_collected}</td>
                  <td>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => handleSync(item)}
                      disabled={syncing === item.integration_id || !item.connected}
                    >
                      {syncing === item.integration_id ? "Syncing..." : "Sync Now"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {items.some((i) => i.last_error) && (
          <div className="integration-errors-list">
            <h4>Recent Errors</h4>
            {items.filter((i) => i.last_error).map((i) => (
              <div key={i.integration_id} className="integration-error">
                <strong>{PROVIDER_LABELS[i.provider]}:</strong> {i.last_error}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="actions" style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap" }}>
        <button type="button" className="btn btn-secondary" onClick={load}>Refresh</button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={handleScfCollect}
          disabled={scfRunning || connected === 0}
        >
          {scfRunning ? "Queuing…" : "Collect All SCF Evidence"}
        </button>
      </div>
    </div>
  );
}
