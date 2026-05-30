import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import StatusBadge from "../components/StatusBadge";
import { formatDateTime, formatPercent, formatStatus } from "../utils/format";

function FrameworkMappings({ mappings }) {
  if (!mappings?.length) return <span className="text-muted">—</span>;
  return (
    <div className="framework-tags">
      {mappings.slice(0, 2).map((m) => (
        <span
          key={`${m.reporting_framework}-${m.framework_control_id}`}
          className="scope-tag"
          title={m.framework_control_name}
        >
          {m.reporting_framework}: {m.framework_control_id}
        </span>
      ))}
      {mappings.length > 2 && (
        <span className="scope-tag text-muted">+{mappings.length - 2}</span>
      )}
    </div>
  );
}

const PAGE_SIZE = 50;

export default function ControlDashboard({ tenantId }) {
  const [page, setPage] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [filter, setFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [fetchableFilter, setFetchableFilter] = useState("all");
  const [offset, setOffset] = useState(0);
  const [collectMsg, setCollectMsg] = useState(null);
  const [stats, setStats] = useState(null);

  const loadStats = useCallback(async () => {
    try {
      const data = await api.getScfStats(tenantId);
      setStats(data);
    } catch {
      setStats(null);
    }
  }, [tenantId]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {
        limit: PAGE_SIZE,
        offset,
        search: search.trim() || undefined,
        status: filter === "all" ? undefined : filter,
        cloud_fetchable:
          fetchableFilter === "fetchable"
            ? true
            : fetchableFilter === "manual"
              ? false
              : undefined,
      };
      const data = await api.getControlDashboard(tenantId, params);
      setPage(data);
      setError(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [tenantId, offset, search, filter, fetchableFilter]);

  useEffect(() => {
    load();
    loadStats();
  }, [load, loadStats]);

  const handleCollect = async () => {
    setCollectMsg("Queuing SCF evidence collection…");
    try {
      const res = await api.collectScfEvidence(tenantId);
      setCollectMsg(res.message || "Collection queued. Refresh in a few minutes.");
      await loadStats();
    } catch (err) {
      setCollectMsg(err.message);
    }
  };

  if (loading && !page) return <p className="text-muted">Loading control dashboard…</p>;
  if (error) return <div className="alert alert-error">{error}</div>;

  const items = page?.items || [];
  const summary = page?.summary || {};
  const total = page?.total || 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const counts = items.reduce((acc, i) => {
    acc[i.status] = (acc[i.status] || 0) + 1;
    return acc;
  }, {});

  return (
    <div>
      <h2 className="page-title">Control Dashboard</h2>
      <p className="page-subtitle">
        Full SCF 2026 catalog ({summary.controls_total || total} controls) — matrix-driven evidence collection.
      </p>

      <div className="stats-grid">
        <div className="card stat-card">
          <div className="value">{summary.controls_total || total}</div>
          <div className="label">Total SCF</div>
        </div>
        <div className="card stat-card">
          <div className="value">{summary.cloud_fetchable ?? "—"}</div>
          <div className="label">Cloud fetchable</div>
        </div>
        <div className="card stat-card">
          <div className="value">{summary.manual_only ?? "—"}</div>
          <div className="label">Manual only</div>
        </div>
        <div className="card stat-card">
          <div className="value">{stats?.by_status?.pass ?? counts.pass ?? 0}</div>
          <div className="label">Pass (all)</div>
        </div>
        <div className="card stat-card">
          <div className="value">{stats?.by_status?.no_evidence ?? "—"}</div>
          <div className="label">No evidence</div>
        </div>
      </div>

      <div className="filter-bar card filter-card">
        <div className="form-group inline">
          <label>Search</label>
          <input
            placeholder="Control ID or name"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setOffset(0);
            }}
          />
        </div>
        <div className="form-group inline">
          <label>Type</label>
          <select
            value={fetchableFilter}
            onChange={(e) => {
              setFetchableFilter(e.target.value);
              setOffset(0);
            }}
          >
            <option value="all">All types</option>
            <option value="fetchable">Cloud fetchable</option>
            <option value="manual">Manual only</option>
          </select>
        </div>
      </div>

      <div className="filter-bar">
        {["all", "pass", "fail", "partial", "manual_review_required", "no_evidence"].map((s) => (
          <button
            key={s}
            type="button"
            className={`filter-btn ${filter === s ? "active" : ""}`}
            onClick={() => {
              setFilter(s);
              setOffset(0);
            }}
          >
            {s === "all" ? "All statuses" : formatStatus(s)}
          </button>
        ))}
      </div>

      <div className="card table-scroll">
        <table className="table">
          <thead>
            <tr>
              <th>Control</th>
              <th>Name</th>
              <th>Domain</th>
              <th>Fetchable</th>
              <th>Status</th>
              <th>Evidence</th>
              <th>Last Assessed</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.control_id}>
                <td>
                  <Link to={`/evidence?control_id=${encodeURIComponent(item.control_id)}`}>
                    <code>{item.control_id}</code>
                  </Link>
                </td>
                <td title={item.reason || ""}>{item.control_name}</td>
                <td className="text-muted small">{item.domain || "—"}</td>
                <td>{item.cloud_fetchable === false ? "Manual" : item.cloud_fetchable ? "Yes" : "—"}</td>
                <td><StatusBadge status={item.status} /></td>
                <td>{item.evidence_count}</td>
                <td>{formatDateTime(item.last_assessed_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="actions" style={{ display: "flex", gap: "0.75rem", alignItems: "center", flexWrap: "wrap" }}>
        <button type="button" className="btn btn-secondary" onClick={load} disabled={loading}>
          {loading ? "Loading…" : "Refresh"}
        </button>
        <button type="button" className="btn btn-primary" onClick={handleCollect}>
          Collect SCF Evidence
        </button>
        <span className="text-muted">
          Page {Math.floor(offset / PAGE_SIZE) + 1} of {totalPages} ({total} controls)
        </span>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={offset <= 0}
          onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
        >
          Previous
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={offset + PAGE_SIZE >= total}
          onClick={() => setOffset(offset + PAGE_SIZE)}
        >
          Next
        </button>
      </div>
      {collectMsg && <p className="text-muted" style={{ marginTop: "0.5rem" }}>{collectMsg}</p>}
    </div>
  );
}
