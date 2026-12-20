import Link from "next/link";
import { ArrowRight, BarChart3, Database, Lock, ShieldCheck, Sparkles } from "lucide-react";
import Card from "../components/Card";

// Static Site Generation (SSG): public landing page has no user-specific data.
export const dynamic = "force-static";

export default function HomePage() {
  const features = [
    {
      title: "5-Stage ML Pipeline",
      desc: "Modular Python pipeline covering gathering, cleaning, multi-transform feature engineering, ensemble modeling, and evaluation.",
      icon: <Sparkles size={20} className="icon-glow" />,
    },
    {
      title: "OAuth2, JWT & RBAC",
      desc: "Bcrypt salted password hashing, short-lived signed JWT tokens, and user/admin role protection on FastAPI routes.",
      icon: <Lock size={20} className="icon-glow" />,
    },
    {
      title: "MongoDB Persistence",
      desc: "Every prediction log, user account, feedback note, and evaluation snapshot is stored and indexed in MongoDB.",
      icon: <Database size={20} className="icon-glow" />,
    },
    {
      title: "Live Metrics & Charts",
      desc: "Interactive Accuracy/Precision/Recall/F1 bars, ROC curves, and Confusion Matrix heatmaps fed directly from the API.",
      icon: <BarChart3 size={20} className="icon-glow" />,
    },
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "2.5rem" }}>
      <section
        className="glass"
        style={{
          padding: "3.5rem 2rem",
          textAlign: "center",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: "1.25rem",
        }}
      >
        <ShieldCheck size={64} className="icon-glow" />
        <h1 style={{ fontSize: "clamp(2.2rem, 5vw, 3.6rem)", lineHeight: 1.12, maxWidth: "780px" }}>
          Verify News Claims Before You <span className="text-gradient">Share</span>
        </h1>
        <p className="text-muted" style={{ maxWidth: "650px", fontSize: "1.08rem" }}>
          SmartVerifier combines an ensemble of four scikit-learn classifiers with trusted-source
          corroboration, secured by OAuth2/JWT authentication and backed by FastAPI and MongoDB.
        </p>

        <div style={{ display: "flex", gap: "1rem", flexWrap: "wrap", justifyContent: "center" }}>
          <Link href="/dashboard" className="btn-primary">
            Open AI Workspace <ArrowRight size={18} />
          </Link>
          <Link href="/docs" className="btn-secondary">
            Pipeline &amp; Model Docs
          </Link>
          <Link href="/leaderboard" className="btn-secondary">
            View Leaderboard (ISR)
          </Link>
        </div>
      </section>

      <section className="grid-2">
        {features.map((item) => (
          <Card key={item.title} title={item.title} icon={item.icon}>
            <p className="text-muted">{item.desc}</p>
          </Card>
        ))}
      </section>
    </div>
  );
}
