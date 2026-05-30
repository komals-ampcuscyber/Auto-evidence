import { useMemo, useState } from "react";
import { api } from "../api/client";

const AUTH_OPTIONS = {
  aws: ["iam_role", "iam_access_key"],
  azure: ["service_principal", "certificate"],
  gcp: ["service_account", "workload_identity"],
  github: ["github_app", "personal_access_token"],
  google_workspace: ["service_account", "oauth"],
  google_drive: ["service_account", "oauth"],
  jira: ["api_token", "oauth"],
};

const CREDENTIAL_FIELDS = {
  aws: {
    iam_role: ["role_arn", "external_id"],
    iam_access_key: ["access_key_id", "secret_access_key"],
  },
  azure: {
    service_principal: ["tenant_id", "client_id", "client_secret"],
    certificate: ["tenant_id", "client_id", "certificate"],
  },
  gcp: {
    service_account: ["service_account_json"],
    workload_identity: ["project_id", "pool_id", "provider_id", "service_account_email"],
  },
  github: {
    personal_access_token: ["token"],
    github_app: ["app_id", "installation_id", "private_key"],
  },
  google_workspace: {
    service_account: ["service_account_json", "admin_email"],
    oauth: ["access_token", "refresh_token"],
  },
  google_drive: {
    service_account: ["service_account_json", "admin_email"],
    oauth: ["access_token", "refresh_token"],
  },
  jira: {
    api_token: ["server_url", "email", "api_token"],
    oauth: ["server_url", "oauth_token"],
  },
};

function credentialFields(provider, authType, fallback) {
  return CREDENTIAL_FIELDS[provider]?.[authType] ?? fallback;
}

const CONFIG_HINTS = {
  subscription_ids: "One UUID or comma-separated list, e.g. 38c592e2-63fc-4c48-a09d-4d1b0c0ae1bb",
};

function normalizeConfig(provider, config) {
  const next = { ...config };
  if (provider === "azure" && next.subscription_ids) {
    const raw = String(next.subscription_ids).trim();
    if (raw.startsWith("[")) {
      try {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          next.subscription_ids = parsed.map((id) => String(id).trim()).filter(Boolean);
        }
      } catch {
        /* backend normalizes on save */
      }
    } else {
      next.subscription_ids = raw
        .split(/[\s,;]+/)
        .map((id) => id.trim())
        .filter((id) => id.length >= 36);
    }
  }
  return next;
}

export default function ConnectModal({ tenantId, provider, onClose, onConnected }) {
  const [name, setName] = useState(`${provider.display_name} Integration`);
  const [authType, setAuthType] = useState(provider.default_auth_type);
  const [credentials, setCredentials] = useState({});
  const [config, setConfig] = useState({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const authOptions = AUTH_OPTIONS[provider.provider] ?? [provider.default_auth_type];
  const fields = useMemo(
    () => credentialFields(provider.provider, authType, provider.required_credentials),
    [provider, authType]
  );

  const handleAuthChange = (next) => {
    setAuthType(next);
    setCredentials({});
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const result = await api.createIntegration({
        tenant_id: tenantId,
        provider: provider.provider,
        name,
        auth_type: authType,
        credentials,
        config: Object.keys(config).length
          ? normalizeConfig(provider.provider, config)
          : undefined,
      });

      if (result.connection_test.status === "failed") {
        const hint = result.connection_test.permission_hint
          ? `\n\nSuggested fix: ${result.connection_test.permission_hint}`
          : "";
        setError(`${result.connection_test.message}${hint}`);
        onConnected();
        return;
      }

      onConnected();
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal modal-lg" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3>Connect {provider.display_name}</h3>
          <button className="modal-close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </div>
        <form className="modal-body" onSubmit={handleSubmit}>
          {error && <div className="alert alert-error">{error}</div>}

          <p className="text-muted modal-desc">{provider.description}</p>
          <p className="text-muted modal-desc" style={{ fontSize: "0.8125rem" }}>
            Credentials are validated and stored in Secret Manager. They are never returned to the browser.
          </p>

          <div className="form-group">
            <label>Integration Name</label>
            <input value={name} onChange={(e) => setName(e.target.value)} required />
          </div>

          <div className="form-group">
            <label>Authentication Type</label>
            <select value={authType} onChange={(e) => handleAuthChange(e.target.value)}>
              {authOptions.map((opt) => (
                <option key={opt} value={opt}>
                  {opt.replace(/_/g, " ")}
                </option>
              ))}
            </select>
          </div>

          <h4 className="section-label">Read-Only Credentials</h4>
          {fields.map((key) => (
            <div className="form-group" key={key}>
              <label>{key.replace(/_/g, " ")}</label>
              {key.includes("json") || key === "certificate" || key === "private_key" ? (
                <textarea
                  rows={4}
                  value={credentials[key] || ""}
                  onChange={(e) => setCredentials((p) => ({ ...p, [key]: e.target.value }))}
                  required
                  placeholder={key.includes("json") ? "Paste JSON content" : undefined}
                />
              ) : (
                <input
                  type={
                    key.includes("secret") || key.includes("token") || key.includes("password")
                      ? "password"
                      : "text"
                  }
                  value={credentials[key] || ""}
                  onChange={(e) => setCredentials((p) => ({ ...p, [key]: e.target.value }))}
                  required
                />
              )}
            </div>
          ))}

          {provider.optional_config.length > 0 && (
            <>
              <h4 className="section-label">Optional Configuration</h4>
              {provider.optional_config.map((key) => (
                <div className="form-group" key={key}>
                  <label>{key.replace(/_/g, " ")}</label>
                  <input
                    value={
                      Array.isArray(config[key]) ? config[key].join(", ") : config[key] || ""
                    }
                    placeholder={CONFIG_HINTS[key]}
                    onChange={(e) => setConfig((p) => ({ ...p, [key]: e.target.value }))}
                  />
                </div>
              ))}
            </>
          )}

          <div className="scopes-list">
            {provider.read_only_scopes.map((s) => (
              <span className="scope-tag" key={s}>
                {s}
              </span>
            ))}
          </div>

          <div className="modal-actions">
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? "Connecting..." : "Connect & Test"}
            </button>
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Cancel
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
