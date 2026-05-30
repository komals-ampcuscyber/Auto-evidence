import { formatStatus } from "../utils/format";

const STATUS_CLASS = {
  active: "active",
  error: "error",
  pending: "pending",
  disabled: "pending",
  pass: "pass",
  fail: "fail",
  partial: "partial",
  no_evidence: "pending",
  manual_review_required: "partial",
  not_applicable: "pending",
};

export default function StatusBadge({ status }) {
  const cls = STATUS_CLASS[status] || "pending";
  return <span className={`badge badge-${cls}`}>{formatStatus(status)}</span>;
}
