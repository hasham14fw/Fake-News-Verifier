export default function Card({ title, subtitle, icon, action, children, className = "" }) {
  return (
    <section className={`glass card ${className}`}>
      {(title || subtitle || action) && (
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            gap: "1rem",
            marginBottom: "1rem",
            flexWrap: "wrap",
          }}
        >
          <div>
            {title && (
              <h2
                style={{
                  fontSize: "1.2rem",
                  display: "flex",
                  alignItems: "center",
                  gap: "0.55rem",
                }}
              >
                {icon}
                <span>{title}</span>
              </h2>
            )}
            {subtitle && (
              <p className="text-muted" style={{ fontSize: "0.9rem", marginTop: "0.25rem" }}>
                {subtitle}
              </p>
            )}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}
