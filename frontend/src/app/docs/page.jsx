import Link from "next/link";
import { BookOpen, Cpu, Layers, Shield } from "lucide-react";
import Card from "../../components/Card";

// Static Site Generation (SSG): technical documentation rarely changes.
export const dynamic = "force-static";

export default function DocsPage() {
  const stages = [
    {
      stage: "1. Data Gathering (pipeline/gather.py)",
      detail:
        "Loads Fake.csv and True.csv (~44,900 Kaggle articles across 5 fields), validates every record via Pydantic RawNewsRecord, logs rejected rows, and saves versioned snapshots under data/raw/.",
    },
    {
      stage: "2. Data Cleaning (pipeline/clean.py)",
      detail:
        "Drops rows missing body text, imputes optional title/subject/date metadata, removes duplicate articles, filters word-count outliers using IQR fences, normalizes text, and logs a before/after summary.",
    },
    {
      stage: "3. Feature Engineering (pipeline/features.py)",
      detail:
        "Strips dataset wire-service leakage tags and combines 4 scikit-learn transformations inside ColumnTransformer: TfidfVectorizer (1-2 n-grams), StandardScaler (length-invariant stylistic ratios), MinMaxScaler (punctuation/digit density rates), and OneHotEncoder (tone & attribution buckets). Fitted strictly on the 80% training split and saved via joblib.",
    },
    {
      stage: "4. AI Modeling & Context Fusion (pipeline/model.py, verifier.py)",
      detail:
        "Trains Logistic Regression, Decision Tree, Gradient Boosting, and Random Forest classifiers with calibrated probability weights and short-claim uncertainty damping, fused dynamically with strict entity-relation context matching and stance verification.",
    },
    {
      stage: "5. Evaluation (pipeline/evaluate.py)",
      detail:
        "Evaluates every classifier on the held-out 20% stratified test split, computing Accuracy, Precision, Recall, F1-Score, Confusion Matrix, and ROC AUC/curve points, persisted to MongoDB.",
    },
  ];

  const renderingChoices = [
    { page: "/ (Landing)", strategy: "SSG", reason: "Static marketing overview; fastest TTFB and SEO." },
    { page: "/docs (Model Docs)", strategy: "SSG", reason: "Public methodology documentation; rarely changes." },
    { page: "/leaderboard", strategy: "ISR (revalidate = 60)", reason: "Periodically refreshes public model benchmarks without rebuilding." },
    { page: "/login & /register", strategy: "CSR", reason: "Interactive controlled forms and OAuth2 token handling." },
    { page: "/dashboard", strategy: "CSR (Protected)", reason: "Per-user verification state and live MongoDB CRUD history." },
    { page: "/metrics", strategy: "CSR (Protected)", reason: "Fetches live model metrics from GET /metrics with Bearer JWT." },
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.75rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
        <div>
          <h1 style={{ fontSize: "2.1rem" }}>
            AI Pipeline &amp; <span className="text-gradient">Architecture Docs</span>
          </h1>
        </div>
        <Link href="/metrics" className="btn-primary">
          View Live Charts
        </Link>
      </div>

      <Card title="Five-Stage Machine Learning Lifecycle" icon={<Cpu size={20} className="icon-glow" />}>
        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          {stages.map((item) => (
            <div
              key={item.stage}
              style={{
                padding: "1rem",
                borderRadius: "12px",
                background: "rgba(255,255,255,0.03)",
                border: "1px solid var(--surface-border)",
              }}
            >
              <h3 style={{ fontSize: "1.02rem", marginBottom: "0.35rem" }}>{item.stage}</h3>
              <p className="text-muted" style={{ fontSize: "0.93rem" }}>{item.detail}</p>
            </div>
          ))}
        </div>
      </Card>

      <div className="grid-2">
        <Card title="Next.js Rendering Strategy Split" icon={<Layers size={20} className="icon-glow" />}>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Route</th>
                  <th>Strategy</th>
                  <th>Justification</th>
                </tr>
              </thead>
              <tbody>
                {renderingChoices.map((row) => (
                  <tr key={row.page}>
                    <td>{row.page}</td>
                    <td><span className="badge badge-info">{row.strategy}</span></td>
                    <td className="text-muted">{row.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card title="Security & Persistence Architecture" icon={<Shield size={20} className="icon-glow" />}>
          <ul className="text-muted" style={{ paddingLeft: "1.2rem", display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <li>
              <strong style={{ color: "#fff" }}>Password Hashing:</strong> Salted bcrypt hashes stored in MongoDB; plaintext passwords are never saved or returned.
            </li>
            <li>
              <strong style={{ color: "#fff" }}>OAuth2 + JWT:</strong> Standard <code>POST /token</code> password flow issuing short-lived HS256 JWT tokens configured via environment variables.
            </li>
            <li>
              <strong style={{ color: "#fff" }}>RBAC &amp; Guards:</strong> Dependency-injected <code>get_current_user</code> and <code>require_admin</code> enforce 401/403 boundaries.
            </li>
            <li>
              <strong style={{ color: "#fff" }}>CORS Hygiene:</strong> Backend CORS allows only the configured frontend origin.
            </li>
          </ul>
          <div style={{ marginTop: "1.25rem", display: "flex", gap: "0.75rem", flexWrap: "wrap" }}>
            <Link href="/leaderboard" className="btn-secondary">
              <BookOpen size={16} /> Public Leaderboard
            </Link>
            <Link href="/register" className="btn-primary">
              Create Account
            </Link>
          </div>
        </Card>
      </div>
    </div>
  );
}
