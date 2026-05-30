import { useCallback, useEffect, useMemo, useState } from "react";
import { ALL_PROVIDERS, api, PROVIDER_LABELS } from "../api/client";
import ConnectModal from "../components/ConnectModal";
import LogsModal from "../components/LogsModal";

const PROVIDER_ICONS = {
  aws: "AWS",
  azure: "AZ",
  gcp: "GCP",
  github: "GH",
  google_workspace: "GW",
  google_drive: "GD",
  jira: "JR",
};

function formatTime(iso) {
  if (!iso) return "Never";
  return new Date(iso).toLocaleString();
}

export default function Integrations({ tenantId }) {
  const [providers, setProviders] = useState([]);
  const [integrations, setIntegrations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(null);
  const [message, setMessage] = useState(null);
  const [connectProvider, setConnectProvider] = useState(null);
  const [logsTarget, setLogsTarget] = useState(null);

  const load = useCallback(async () => {
    const [p, i] = await Promise.all([
      api.listProviders(),
      api.listIntegrations(tenantId),
    ]);
    setProviders(p);
    setIntegrations(i);
  }, [tenantId]);

  useEffect(() => {
    load()
      .catch((e) => setMessage({ type: "error", text: e.message }))
      .finally(() => setLoading(false));
  }, [load]);

  const integrationByProvider = useMemo(() => {
    const map = new Map();
    for (const i of integrations) {
      if (!map.has(i.provider)) {
        map.set(i.provider, i);
      }
    }
    return map;
  }, [integrations]);

  const providerInfoMap = useMemo(() => {
    const map = new Map();
    for (const p of providers) {
      map.set(p.provider, p);
    }
    return map;
  }, [providers]);

  const handleSync = async (integration) => {
    setActionLoading(integration.integration_id);
    setMessage(null);
    try {
      const result = await api.syncIntegration(integration.integration_id);
      setMessage({ type: "success", text: result.message });
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setActionLoading(null);
    }
  };

  const handleDisconnect = async (integration) => {
    if (!confirm(`Disconnect ${PROVIDER_LABELS[integration.provider]}?`)) return;
    setActionLoading(integration.integration_id);
    setMessage(null);
    try {
      await api.deleteIntegration(integration.integration_id);
      setMessage({ type: "success", text: "Integration disconnected." });
      await load();
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setActionLoading(null);
    }
  };

  const openConnect = (providerType) => {
    const info = providerInfoMap.get(providerType);
    if (info) setConnectProvider(info);
  };

  if (loading) {
    return <p className="text-muted">Loading integrations...</p>;
  }

  return (
    <div>
      <h2 className="page-title">Integrations</h2>
      <p className="page-subtitle">
        Manage provider connections for automated compliance evidence collection.
        Credentials are stored securely in Secret Manager — only references are kept in the database.
      </p>

      {message && <div className={`alert alert-${message.type}`}>{message.text}</div>}

      <div className="integration-grid">
        {ALL_PROVIDERS.map((providerType) => {
          const integration = integrationByProvider.get(providerType);
          const info = providerInfoMap.get(providerType);
          const label = info?.display_name ?? PROVIDER_LABELS[providerType];
          const isConnected = !!integration;
          const busy = actionLoading === integration?.integration_id;

          return (
            <div
              key={providerType}
              className={`integration-card ${isConnected ? "connected" : "disconnected"}`}
            >
              <div className="integration-card-header">
                <div className={`provider-icon provider-${providerType}`}>
                  {PROVIDER_ICONS[providerType]}
                </div>
                <div>
                  <h3>{label}</h3>
                  <span className={`badge badge-${isConnected ? integration.status : "pending"}`}>
                    {isConnected ? integration.status : "not connected"}
                  </span>
                </div>
              </div>

              {isConnected ? (
                <>
                  <div className="integration-stats">
                    <div className="stat-row">
                      <span className="stat-label">Last sync</span>
                      <span className="stat-value">{formatTime(integration.last_sync_at)}</span>
                    </div>
                    <div className="stat-row">
                      <span className="stat-label">Evidence collected</span>
                      <span className="stat-value">{integration.evidence_collected}</span>
                    </div>
                    <div className="stat-row">
                      <span className="stat-label">Controls covered</span>
                      <span className="stat-value">{integration.controls_covered}</span>
                    </div>
                    {integration.last_error && (
                      <div className="integration-error">{integration.last_error}</div>
                    )}
                  </div>

                  <div className="integration-actions">
                    <button
                      className="btn btn-primary btn-sm"
                      onClick={() => handleSync(integration)}
                      disabled={busy}
                    >
                      {busy ? "Syncing..." : "Sync Now"}
                    </button>
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => setLogsTarget(integration)}
                      disabled={busy}
                    >
                      View Logs
                    </button>
                    <button
                      className="btn btn-danger btn-sm"
                      onClick={() => handleDisconnect(integration)}
                      disabled={busy}
                    >
                      Disconnect
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <p className="integration-desc">
                    {info?.description ?? "Connect to collect compliance evidence."}
                  </p>
                  <button
                    className="btn btn-primary btn-sm"
                    onClick={() => openConnect(providerType)}
                  >
                    Connect
                  </button>
                </>
              )}
            </div>
          );
        })}
      </div>

      {connectProvider && (
        <ConnectModal
          tenantId={tenantId}
          provider={connectProvider}
          onClose={() => setConnectProvider(null)}
          onConnected={() => {
            load();
            setMessage({ type: "success", text: `${connectProvider.display_name} connected.` });
          }}
        />
      )}

      {logsTarget && (
        <LogsModal
          integrationId={logsTarget.integration_id}
          providerName={PROVIDER_LABELS[logsTarget.provider]}
          onClose={() => setLogsTarget(null)}
        />
      )}
    </div>
  );
}
