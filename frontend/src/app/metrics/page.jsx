"use client";

import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { BarChart3 } from "lucide-react";
import Card from "../../components/Card";
import ChartCard from "../../components/ChartCard";
import Loader from "../../components/Loader";
import ProtectedRoute from "../../components/ProtectedRoute";
import { useApi } from "../../hooks/useApi";

const MODEL_COLORS = {
  LR: "#a78bfa",
  DT: "#f59e0b",
  GBC: "#10b981",
  RFC: "#38bdf8",
};

export default function MetricsPage() {
  const { request } = useApi();
  const [metrics, setMetrics] = useState(null);
  const [selectedModel, setSelectedModel] = useState("LR");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const fetchMetrics = async () => {
      setLoading(true);
      setError("");
      try {
        const data = await request("/metrics");
        setMetrics(data);
        if (data.best_model && data.models?.[data.best_model]) {
          setSelectedModel(data.best_model);
        }
      } catch (err) {
        setError(err.message || "Failed to fetch live model metrics.");
      } finally {
        setLoading(false);
      }
    };

    fetchMetrics();
  }, [request]);

  // Transform live API metrics into Recharts bar-chart rows (% scale).
  const comparisonData = useMemo(() => {
    if (!metrics?.models) return [];
    return Object.values(metrics.models).map((m) => ({
      model: m.code,
      name: m.name,
      Accuracy: Number((m.accuracy * 100).toFixed(2)),
      Precision: Number((m.precision * 100).toFixed(2)),
      Recall: Number((m.recall * 100).toFixed(2)),
      F1: Number((m.f1_score * 100).toFixed(2)),
    }));
  }, [metrics]);

  // Build synchronized ROC curve points across a 0..1 FPR grid for all models.
  const rocData = useMemo(() => {
    if (!metrics?.models) return [];
    const modelList = Object.values(metrics.models);
    if (modelList.length === 0) return [];

    const grid = Array.from({ length: 21 }, (_, idx) => Number((idx * 0.05).toFixed(2)));
    return grid.map((fprTarget) => {
      const point = { fpr: fprTarget, Baseline: fprTarget };
      for (const m of modelList) {
        const curve = m.roc_curve || [];
        if (curve.length === 0) continue;
        // Linearly interpolate TPR along the ROC curve at fprTarget.
        let tprValue = curve[curve.length - 1].tpr;
        if (fprTarget <= curve[0].fpr) {
          tprValue = curve[0].tpr;
        } else {
          for (let i = 1; i < curve.length; i += 1) {
            const prev = curve[i - 1];
            const curr = curve[i];
            if (fprTarget <= curr.fpr) {
              const span = curr.fpr - prev.fpr;
              tprValue =
                span <= 0
                  ? curr.tpr
                  : Number((prev.tpr + ((fprTarget - prev.fpr) / span) * (curr.tpr - prev.tpr)).toFixed(4));
              break;
            }
          }
        }
        point[m.code] = tprValue;
      }
      return point;
    });
  }, [metrics]);

  const activeModelInfo = metrics?.models?.[selectedModel];
  const cm = activeModelInfo?.confusion_matrix || [
    [0, 0],
    [0, 0],
  ];

  return (
    <ProtectedRoute>
      <div style={{ display: "flex", flexDirection: "column", gap: "1.75rem" }}>
        <div>
          <h1 style={{ fontSize: "2.1rem" }}>
            Live Model <span className="text-gradient">Performance Metrics</span>
          </h1>
          <p className="text-muted">
            Dynamically fetched from <code>GET /metrics</code> in MongoDB on the held-out 20% test split.
          </p>
        </div>

        {loading && <Loader message="Fetching live evaluation metrics from MongoDB..." />}
        {error && <div className="alert alert-error">{error}</div>}

        {!loading && !error && metrics && (
          <>
            {/* Summary KPI Cards */}
            <div className="grid-4">
              {Object.values(metrics.models || {}).map((m) => (
                <Card
                  key={m.code}
                  title={`${m.name} (${m.code})`}
                  action={
                    metrics.best_model === m.code ? (
                      <span className="badge badge-true">Best</span>
                    ) : null
                  }
                >
                  <div style={{ fontSize: "1.8rem", fontWeight: 700 }}>
                    {(m.f1_score * 100).toFixed(2)}%
                  </div>
                  <p className="text-muted" style={{ fontSize: "0.85rem" }}>
                    F1-Score | AUC: {m.roc_auc.toFixed(4)}
                  </p>
                </Card>
              ))}
            </div>

            {/* Chart 1: Accuracy, Precision, Recall, F1 Bar Chart */}
            <ChartCard
              title="Accuracy, Precision, Recall & F1-Score"
              subtitle={`Model version: ${metrics.model_version} | Test samples: ${metrics.test_samples}`}
              badgeText="Bar Chart"
            >
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={comparisonData} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                  <XAxis dataKey="model" stroke="#94a3b8" />
                  <YAxis domain={[0, 100]} stroke="#94a3b8" unit="%" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      border: "1px solid rgba(255,255,255,0.15)",
                      borderRadius: "8px",
                    }}
                  />
                  <Legend />
                  <Bar dataKey="Accuracy" fill="#a78bfa" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Precision" fill="#38bdf8" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Recall" fill="#10b981" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="F1" fill="#f59e0b" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </ChartCard>

            <div className="grid-2">
              {/* Chart 2: ROC Curve */}
              <ChartCard
                title="ROC Curve Comparison"
                subtitle="True Positive Rate vs False Positive Rate across thresholds"
                badgeText="ROC / AUC"
              >
                <ResponsiveContainer width="100%" height={300}>
                  <LineChart data={rocData} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis dataKey="fpr" stroke="#94a3b8" label={{ value: "FPR", position: "insideBottomRight", offset: -4, fill: "#94a3b8" }} />
                    <YAxis domain={[0, 1]} stroke="#94a3b8" label={{ value: "TPR", angle: -90, position: "insideLeft", fill: "#94a3b8" }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0f172a",
                        border: "1px solid rgba(255,255,255,0.15)",
                        borderRadius: "8px",
                      }}
                    />
                    <Legend />
                    <Line type="monotone" dataKey="Baseline" stroke="#64748b" strokeDasharray="4 4" dot={false} />
                    {Object.keys(metrics.models || {}).map((code) => (
                      <Line
                        key={code}
                        type="monotone"
                        dataKey={code}
                        stroke={MODEL_COLORS[code] || "#a78bfa"}
                        strokeWidth={2.5}
                        dot={false}
                      />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </ChartCard>

              {/* Chart 3: Dynamic Confusion Matrix Heatmap */}
              <ChartCard
                title="Confusion Matrix"
                subtitle={`Held-out test classifications for ${activeModelInfo?.name || selectedModel}`}
                badgeText="Confusion Matrix"
              >
                <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginBottom: "1rem" }}>
                  {Object.keys(metrics.models || {}).map((code) => (
                    <button
                      key={code}
                      type="button"
                      className={selectedModel === code ? "btn-primary" : "btn-secondary"}
                      style={{ padding: "0.4rem 0.9rem", fontSize: "0.84rem" }}
                      onClick={() => setSelectedModel(code)}
                    >
                      {code}
                    </button>
                  ))}
                </div>

                <div className="cm-grid">
                  <div />
                  <div className="text-muted" style={{ textAlign: "center", fontWeight: 600 }}>
                    Pred: Fake (0)
                  </div>
                  <div className="text-muted" style={{ textAlign: "center", fontWeight: 600 }}>
                    Pred: Real (1)
                  </div>

                  <div className="text-muted" style={{ fontWeight: 600 }}>
                    Actual: Fake (0)
                  </div>
                  <div className="cm-cell diag">
                    <div style={{ fontSize: "1.4rem", fontWeight: 700 }}>{cm[0][0]}</div>
                    <div className="text-muted" style={{ fontSize: "0.8rem" }}>True Negative</div>
                  </div>
                  <div className="cm-cell off">
                    <div style={{ fontSize: "1.4rem", fontWeight: 700 }}>{cm[0][1]}</div>
                    <div className="text-muted" style={{ fontSize: "0.8rem" }}>False Positive</div>
                  </div>

                  <div className="text-muted" style={{ fontWeight: 600 }}>
                    Actual: Real (1)
                  </div>
                  <div className="cm-cell off">
                    <div style={{ fontSize: "1.4rem", fontWeight: 700 }}>{cm[1][0]}</div>
                    <div className="text-muted" style={{ fontSize: "0.8rem" }}>False Negative</div>
                  </div>
                  <div className="cm-cell diag">
                    <div style={{ fontSize: "1.4rem", fontWeight: 700 }}>{cm[1][1]}</div>
                    <div className="text-muted" style={{ fontSize: "0.8rem" }}>True Positive</div>
                  </div>
                </div>
              </ChartCard>
            </div>
          </>
        )}

        {!loading && !error && !metrics && (
          <Card title="No Metrics Available" icon={<BarChart3 size={20} />}>
            <p className="text-muted">Run the backend ML pipeline to populate evaluation metrics.</p>
          </Card>
        )}
      </div>
    </ProtectedRoute>
  );
}
