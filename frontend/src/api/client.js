const API_BASE = "/api/v1";

async function request(path, options) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...options?.headers },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(typeof err.detail === "string" ? err.detail : "Request failed");
  }
  if (res.status === 204) return undefined;
  return res.json();
}

async function download(path, filename) {
  const res = await fetch(`${API_BASE}${path}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(typeof err.detail === "string" ? err.detail : "Download failed");
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename || "grace-report.json";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const api = {
  listProviders: () => request("/providers"),
  getProvider: (provider) => request(`/providers/${provider}`),
  listIntegrations: (tenantId) => request(`/integrations?tenant_id=${tenantId}`),
  getIntegration: (id) => request(`/integrations/${id}`),
  createIntegration: (data) =>
    request("/integrations", { method: "POST", body: JSON.stringify(data) }),
  updateIntegration: (id, data) =>
    request(`/integrations/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  testIntegration: (id) => request(`/integrations/${id}/test`, { method: "POST" }),
  deleteIntegration: (id) => request(`/integrations/${id}`, { method: "DELETE" }),
  syncIntegration: (id) => request(`/integrations/${id}/sync`, { method: "POST" }),
  getIntegrationLogs: (id) => request(`/integrations/${id}/logs`),
  triggerFetch: (data) =>
    request("/evidence/fetch", { method: "POST", body: JSON.stringify(data) }),
  getDashboard: (tenantId) => request(`/dashboard/${tenantId}`),
  getIntegrationStatus: (tenantId) => request(`/dashboard/${tenantId}/integration-status`),
  getControlDashboard: (tenantId, { limit = 100, offset = 0, search, cloud_fetchable, status } = {}) => {
    const params = new URLSearchParams();
    params.set("limit", String(limit));
    params.set("offset", String(offset));
    if (search) params.set("search", search);
    if (cloud_fetchable !== undefined && cloud_fetchable !== null && cloud_fetchable !== "") {
      params.set("cloud_fetchable", String(cloud_fetchable));
    }
    if (status) params.set("status", status);
    return request(`/dashboard/${tenantId}/controls?${params.toString()}`);
  },
  importScfMatrix: () =>
    request("/scf/import", { method: "POST" }),
  collectScfEvidence: (tenantId) =>
    request(`/scf/${tenantId}/collect-evidence`, { method: "POST" }),
  getScfStats: (tenantId) => request(`/scf/${tenantId}/stats`),
  getScfMatrixStatus: () => request("/scf/matrix/status"),
  getEvidenceExplorer: (tenantId, { control_id, provider, limit } = {}) => {
    const params = new URLSearchParams();
    if (control_id) params.set("control_id", control_id);
    if (provider) params.set("provider", provider);
    if (limit) params.set("limit", String(limit));
    const qs = params.toString();
    return request(`/dashboard/${tenantId}/evidence${qs ? `?${qs}` : ""}`);
  },
  getFailedResources: (tenantId, limit = 200) =>
    request(`/dashboard/${tenantId}/failed-resources?limit=${limit}`),
  getReviewQueue: (tenantId) => request(`/dashboard/${tenantId}/review-queue`),
  submitReviewDecision: (tenantId, controlId, body) =>
    request(`/dashboard/${tenantId}/review-queue/${controlId}`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  downloadReport: async (tenantId, reportType, format = "json") => {
    const path = `/dashboard/${tenantId}/reports/${reportType}?format=${format}`;
    const res = await fetch(`${API_BASE}${path}`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(typeof err.detail === "string" ? err.detail : "Download failed");
    }
    const disposition = res.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename="([^"]+)"/);
    const filename = match?.[1] || `grace-${reportType}.${format}`;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};

export const ALL_PROVIDERS = [
  "aws",
  "azure",
  "gcp",
  "github",
  "google_workspace",
  "google_drive",
  "jira",
];

export const PROVIDER_LABELS = {
  aws: "Amazon Web Services",
  azure: "Microsoft Azure",
  gcp: "Google Cloud Platform",
  github: "GitHub",
  google_workspace: "Google Workspace",
  google_drive: "Google Drive",
  jira: "Jira",
};
