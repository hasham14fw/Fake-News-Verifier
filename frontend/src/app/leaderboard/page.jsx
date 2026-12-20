import fs from "fs";
import path from "path";
import { Award } from "lucide-react";
import Card from "../../components/Card";

// Incremental Static Regeneration (ISR): revalidates public leaderboard every 60 seconds.
export const revalidate = 60;

async function fetchLeaderboardData() {
  const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

  try {
    const res = await fetch(`${apiUrl}/leaderboard`, {
      next: { revalidate: 60 },
    });
    if (res.ok) {
      return { ...(await res.json()), source: "FastAPI /leaderboard (ISR)" };
    }
  } catch {
    // Fall back to saved local evaluation snapshot if the backend server is offline during static build.
  }

  try {
    const snapshotPath = path.resolve(process.cwd(), "..", "backend", "artifacts", "metrics.json");
    if (fs.existsSync(snapshotPath)) {
      const raw = JSON.parse(fs.readFileSync(snapshotPath, "utf-8"));
      const leaderboard = Object.entries(raw.models || {})
        .map(([code, info]) => ({
          code,
          name: info.name,
          accuracy: info.accuracy,
          precision: info.precision,
          recall: info.recall,
          f1_score: info.f1_score,
          roc_auc: info.roc_auc,
        }))
        .sort((a, b) => b.f1_score - a.f1_score);

      return {
        model_version: raw.model_version,
        evaluated_at: raw.evaluated_at,
        test_samples: raw.test_samples,
        best_model: raw.best_model,
        leaderboard,
        source: "Evaluation Snapshot Fallback (ISR)",
      };
    }
  } catch {
    // No fallback available yet
  }

  return null;
}

export default async function LeaderboardPage() {
  const data = await fetchLeaderboardData();

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.5rem" }}>
      <div>
        <h1 style={{ fontSize: "2.1rem" }}>
          Public Model <span className="text-gradient">Leaderboard</span>
        </h1>
        <p className="text-muted">
          Benchmark comparison across the four trained fake-news classifiers on the held-out 20% test split.
        </p>
      </div>

      {!data ? (
        <Card title="Leaderboard Pending">
          <p className="text-muted">
            No evaluation metrics found yet. Start the FastAPI backend and run the 5-stage pipeline to populate benchmarks.
          </p>
        </Card>
      ) : (
        <Card
          title={`Model Benchmarks (${data.model_version || "v2.0.0"})`}
          subtitle={`Test samples: ${data.test_samples || 0} | Source: ${data.source}`}
          icon={<Award size={20} className="icon-glow" />}
          action={<span className="badge badge-true">Top Model: {data.best_model}</span>}
        >
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Rank</th>
                  <th>Model</th>
                  <th>Accuracy</th>
                  <th>Precision</th>
                  <th>Recall</th>
                  <th>F1-Score</th>
                  <th>ROC AUC</th>
                </tr>
              </thead>
              <tbody>
                {data.leaderboard.map((row, index) => (
                  <tr key={row.code}>
                    <td>#{index + 1}</td>
                    <td>
                      <strong>{row.name}</strong>{" "}
                      <span className="text-muted">({row.code})</span>
                    </td>
                    <td>{(row.accuracy * 100).toFixed(2)}%</td>
                    <td>{(row.precision * 100).toFixed(2)}%</td>
                    <td>{(row.recall * 100).toFixed(2)}%</td>
                    <td>{(row.f1_score * 100).toFixed(2)}%</td>
                    <td>{row.roc_auc.toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
