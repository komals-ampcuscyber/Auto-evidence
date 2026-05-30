import { Fragment, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ALL_PROVIDERS, api, PROVIDER_LABELS } from "../api/client";
import StatusBadge from "../components/StatusBadge";
import { formatDateTime, truncate } from "../utils/format";

export default function EvidenceExplorer({ tenantId }) {
  const [searchParams] = useSearchParams();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [controlId, setControlId] = useState(searchParams.get("control_id") || "");
  const [provider, setProvider] = useState("");
  const [expanded, setExpanded] = useState(null);

  useEffect(() => {
    const fromUrl = searchParams.get("control_id") || "";
    if (fromUrl) setControlId(fromUrl);
  }, [searchParams]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.getEvidenceExplorer(tenantId, {
        control_id: controlId || undefined,
        provider: provider || undefined,
        limit: 100,
      });
      setItems(data);
      setError(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [tenantId, controlId, provider]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div>
      <h2 className="page-title">Evidence Explorer</h2>
      <p className="page-subtitle">
        Browse collected evidence with lineage back to raw API responses.
      </p>

      <div className="filter-bar card filter-card">
        <div className="form-group inline">
          <label>Control ID</label>
          <input
            placeholder="e.g. MON-01"
            value={controlId}
            onChange={(e) => setControlId(e.target.value)}
          />
        </div>
        <div className="form-group inline">
          <label>Provider</label>
          <select value={provider} onChange={(e) => setProvider(e.target.value)}>
            <option value="">All providers</option>
            {ALL_PROVIDERS.map((p) => (
              <option key={p} value={p}>{PROVIDER_LABELS[p]}</option>
            ))}
          </select>
        </div>
        <button className="btn btn-primary" onClick={load}>Search</button>
      </div>

      {loading && <p className="text-muted">Loading evidence...</p>}
      {error && <div className="alert alert-error">{error}</div>}

      {!loading && !error && (
        <div className="card table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>Control</th>
                <th>Evidence Type</th>
                <th>Provider</th>
                <th>Resource ID</th>
                <th>Result</th>
                <th>API Source</th>
                <th>Timestamp</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 ? (
                <tr><td colSpan={8} className="text-muted">No evidence found.</td></tr>
              ) : items.map((item) => (
                <Fragment key={item.normalized_id}>
                  <tr>
                    <td>{item.control_id || "—"}</td>
                    <td><code>{item.evidence_type}</code></td>
                    <td>{PROVIDER_LABELS[item.provider] ?? item.provider}</td>
                    <td className="mono">{truncate(item.resource_id, 40)}</td>
                    <td><StatusBadge status={item.result} /></td>
                    <td className="mono">{truncate(item.api_source, 36)}</td>
                    <td>{formatDateTime(item.collected_at)}</td>
                    <td>
                      <button
                        className="btn btn-secondary btn-sm"
                        onClick={() => setExpanded(expanded === item.normalized_id ? null : item.normalized_id)}
                      >
                        {expanded === item.normalized_id ? "Hide" : "Raw"}
                      </button>
                    </td>
                  </tr>
                  {expanded === item.normalized_id && (
                    <tr className="raw-row">
                      <td colSpan={8}>
                        <div className="raw-preview">
                          <div><strong>Collection:</strong> {item.collection_status}</div>
                          <pre>{typeof item.raw_evidence_preview === "string"
                            ? item.raw_evidence_preview
                            : JSON.stringify(item.raw_evidence_preview, null, 2)}</pre>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
