import { AlertTriangle, CheckCircle, HelpCircle, XCircle } from "lucide-react";

export default function StatusBadge({ label, confidence = null }) {
  const normalized = (label || "").toUpperCase();

  let badgeClass = "badge-info";
  let Icon = HelpCircle;

  if (normalized.includes("NOT A FAKE") || normalized.startsWith("TRUE") || normalized.includes("LIKELY TRUE")) {
    badgeClass = "badge-true";
    Icon = CheckCircle;
  } else if (normalized.includes("FAKE") || normalized.includes("FALSE")) {
    badgeClass = "badge-fake";
    Icon = XCircle;
  } else if (normalized.includes("UNVERIFIED") || normalized.includes("PARTIAL")) {
    badgeClass = "badge-warn";
    Icon = AlertTriangle;
  }

  return (
    <span className={`badge ${badgeClass}`}>
      <Icon size={16} />
      <span>{label}</span>
      {confidence !== null && (
        <span style={{ opacity: 0.85 }}>({(confidence * 100).toFixed(1)}%)</span>
      )}
    </span>
  );
}
