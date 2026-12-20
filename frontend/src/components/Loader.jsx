export default function Loader({ message = "Loading..." }) {
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        gap: "0.75rem",
        padding: "2rem 1rem",
        color: "var(--text-muted)",
      }}
      role="status"
      aria-live="polite"
    >
      <div className="spinner" />
      <span>{message}</span>
    </div>
  );
}
