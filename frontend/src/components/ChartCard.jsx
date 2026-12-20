import Card from "./Card";

export default function ChartCard({ title, subtitle, badgeText, children }) {
  return (
    <Card
      title={title}
      subtitle={subtitle}
      action={badgeText ? <span className="badge badge-info">{badgeText}</span> : null}
    >
      <div style={{ width: "100%", minHeight: "290px", marginTop: "0.5rem" }}>
        {children}
      </div>
    </Card>
  );
}
