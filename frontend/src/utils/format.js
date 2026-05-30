export function formatDateTime(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString();
}

export function formatStatus(status) {
  if (!status) return "—";
  return status.replaceAll("_", " ");
}

export function formatPercent(value) {
  if (value == null) return "—";
  return `${value}%`;
}

export function truncate(text, max = 120) {
  if (!text) return "—";
  const s = typeof text === "string" ? text : JSON.stringify(text);
  return s.length > max ? `${s.slice(0, max)}…` : s;
}
