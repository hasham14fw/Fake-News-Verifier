"use client";

import { useCallback, useEffect, useState } from "react";
import { Edit3, ExternalLink, Search, ShieldCheck, Trash2 } from "lucide-react";
import AnalystChat from "../../components/AnalystChat";
import Card from "../../components/Card";
import FormInput from "../../components/FormInput";
import Loader from "../../components/Loader";
import ProtectedRoute from "../../components/ProtectedRoute";
import StatusBadge from "../../components/StatusBadge";
import { useApi } from "../../hooks/useApi";

export default function DashboardPage() {
  const { request } = useApi();

  // Prediction form state
  const [title, setTitle] = useState("");
  const [subject, setSubject] = useState("General");
  const [text, setText] = useState("");
  const [runOnlineCheck, setRunOnlineCheck] = useState(true);
  const [formErrors, setFormErrors] = useState({});
  const [predicting, setPredicting] = useState(false);
  const [predictError, setPredictError] = useState("");
  const [latestResult, setLatestResult] = useState(null);

  // History CRUD state
  const [history, setHistory] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [verdictFilter, setVerdictFilter] = useState("");

  // Inline edit state for PUT /predictions/{id}
  const [editingId, setEditingId] = useState(null);
  const [editFeedback, setEditFeedback] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    setHistoryError("");
    try {
      const params = new URLSearchParams();
      if (searchQuery.trim()) params.append("search", searchQuery.trim());
      if (verdictFilter) params.append("verdict", verdictFilter);
      const queryStr = params.toString() ? `?${params.toString()}` : "";
      const data = await request(`/predictions${queryStr}`);
      setHistory(data.items || []);
    } catch (err) {
      setHistoryError(err.message || "Failed to load verification history.");
    } finally {
      setHistoryLoading(false);
    }
  }, [request, searchQuery, verdictFilter]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const validateClaim = () => {
    const errors = {};
    if (text.trim().length < 15) {
      errors.text = "Please provide at least 15 characters of news text for reliable analysis.";
    }
    setFormErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const handlePredict = async (e) => {
    e.preventDefault();
    setPredictError("");
    if (!validateClaim()) return;

    setPredicting(true);
    try {
      const result = await request("/predict", {
        method: "POST",
        body: JSON.stringify({
          title: title.trim(),
          subject,
          text: text.trim(),
          run_online_check: runOnlineCheck,
        }),
      });
      setLatestResult(result);
      await loadHistory();
    } catch (err) {
      setPredictError(err.message || "Prediction request failed.");
    } finally {
      setPredicting(false);
    }
  };

  const startEdit = (item) => {
    setEditingId(item.id);
    setEditFeedback(item.user_feedback || "");
    setEditNotes(item.notes || "");
  };

  const handleSaveEdit = async (id) => {
    setSavingEdit(true);
    try {
      const updated = await request(`/predictions/${id}`, {
        method: "PUT",
        body: JSON.stringify({
          user_feedback: editFeedback || null,
          notes: editNotes,
        }),
      });
      setHistory((prev) => prev.map((row) => (row.id === id ? updated : row)));
      setEditingId(null);
    } catch (err) {
      setHistoryError(err.message || "Failed to update record.");
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDelete = async (id) => {
    try {
      await request(`/predictions/${id}`, { method: "DELETE" });
      setHistory((prev) => prev.filter((row) => row.id !== id));
      if (latestResult?.id === id) setLatestResult(null);
    } catch (err) {
      setHistoryError(err.message || "Failed to delete record.");
    }
  };

  return (
    <ProtectedRoute>
      <div style={{ display: "flex", flexDirection: "column", gap: "1.75rem" }}>
        <div>
          <h1 style={{ fontSize: "2.1rem" }}>
            News Verification <span className="text-gradient">Workspace</span>
          </h1>
          <p className="text-muted">
            Submit news claims to the 4-model ensemble, cross-check trusted outlets, and manage saved verification logs.
          </p>
        </div>

        <div className="grid-2">
          {/* Left: Verification Submission Form */}
          <Card
            title="Analyze News Claim"
            subtitle="Runs TF-IDF + stylistic + structural inference on the loaded classifiers."
            icon={<ShieldCheck size={20} className="icon-glow" />}
          >
            {predictError && <div className="alert alert-error">{predictError}</div>}

            <form onSubmit={handlePredict} noValidate>
              <FormInput
                label="Headline / Title (Optional)"
                name="title"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Central bank announces updated interest rate guidance"
              />

              <div className="form-group">
                <label htmlFor="field-subject" className="form-label">
                  Topic Category
                </label>
                <select
                  id="field-subject"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  className="form-select"
                >
                  <option value="General">General</option>
                  <option value="Politics">Politics</option>
                  <option value="World News">World News</option>
                  <option value="Health & Science">Health &amp; Science</option>
                  <option value="Economy">Economy</option>
                </select>
              </div>

              <FormInput
                label="Article Text or Claim"
                name="text"
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Paste the full news paragraph or claim here (minimum 15 characters)..."
                error={formErrors.text}
                multiline
                rows={6}
                required
              />

              <label
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: "0.55rem",
                  marginBottom: "1.1rem",
                  fontSize: "0.92rem",
                  cursor: "pointer",
                }}
              >
                <input
                  type="checkbox"
                  checked={runOnlineCheck}
                  onChange={(e) => setRunOnlineCheck(e.target.checked)}
                />
                <span>Cross-check claim with trusted news sources online</span>
              </label>

              <button type="submit" className="btn-primary" style={{ width: "100%" }} disabled={predicting}>
                {predicting ? "Running AI Models..." : "Verify Claim"}
              </button>
            </form>
          </Card>

          {/* Right: Latest Inference Result */}
          <Card
            title="Latest Verification Result"
            subtitle="Consensus probability and per-model breakdown."
            icon={<Search size={20} className="icon-glow" />}
          >
            {predicting ? (
              <Loader message="Running ensemble classification and online check..." />
            ) : !latestResult ? (
              <p className="text-muted">
                Submit a claim on the left to view model predictions, confidence score, and trusted-source evidence.
              </p>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
                  <StatusBadge label={latestResult.prediction} confidence={latestResult.confidence} />
                  <span className="text-muted" style={{ fontSize: "0.82rem" }}>
                    ID: {latestResult.id}
                  </span>
                </div>

                <div className="grid-2" style={{ gap: "0.75rem" }}>
                  {Object.entries(latestResult.model_results || {}).map(([code, verdict]) => {
                    const conf = latestResult.model_confidences?.[code];
                    return (
                      <div
                        key={code}
                        style={{
                          padding: "0.75rem",
                          borderRadius: "10px",
                          background: "rgba(255,255,255,0.03)",
                          border: "1px solid var(--surface-border)",
                        }}
                      >
                        <div className="text-muted" style={{ fontSize: "0.82rem" }}>
                          Model {code}
                        </div>
                        <div style={{ fontWeight: 600, marginTop: "0.2rem" }}>{verdict}</div>
                        {conf !== undefined && (
                          <div className="text-muted" style={{ fontSize: "0.8rem" }}>
                            Confidence: {(conf * 100).toFixed(1)}%
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>

                {latestResult.scoring_breakdown && (
                  <div
                    style={{
                      padding: "0.75rem 0.9rem",
                      borderRadius: "10px",
                      background: "rgba(255,255,255,0.03)",
                      border: "1px solid var(--surface-border)",
                      display: "flex",
                      flexWrap: "wrap",
                      gap: "0.75rem",
                      justifyContent: "space-between",
                      fontSize: "0.82rem",
                    }}
                  >
                    <span>
                      <strong>Context Status:</strong>{" "}
                      {latestResult.scoring_breakdown.context_status}
                    </span>
                    <span>
                      <strong>Context Match:</strong>{" "}
                      {(Number(latestResult.scoring_breakdown.context_match_score || 0) * 100).toFixed(0)}%
                    </span>
                    <span>
                      <strong>Weights:</strong> ML{" "}
                      {(Number(latestResult.scoring_breakdown.ml_weight || 0) * 100).toFixed(0)}% / Online{" "}
                      {(Number(latestResult.scoring_breakdown.online_weight || 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                )}

                {latestResult.online_verification && (
                  <div
                    style={{
                      padding: "0.9rem",
                      borderRadius: "10px",
                      background: "rgba(0,0,0,0.25)",
                      borderLeft: "3px solid var(--brand)",
                    }}
                  >
                    <div style={{ marginBottom: "0.4rem" }}>
                      <StatusBadge
                        label={latestResult.online_verification.truth_classification || "UNVERIFIED"}
                        confidence={latestResult.online_verification.confidence_score}
                      />
                    </div>
                    <p className="text-muted" style={{ fontSize: "0.88rem" }}>
                      {latestResult.online_verification.reasoning}
                    </p>
                    {latestResult.online_verification.trusted_evidence?.length > 0 && (
                      <div style={{ marginTop: "0.6rem", display: "flex", flexDirection: "column", gap: "0.35rem" }}>
                        <div style={{ fontSize: "0.8rem", fontWeight: 600, color: "#6ee7b7" }}>
                          Supporting Trusted Evidence
                        </div>
                        {latestResult.online_verification.trusted_evidence.map((ev, idx) => (
                          <a
                            key={`${ev.url}-${idx}`}
                            href={ev.url}
                            target="_blank"
                            rel="noreferrer"
                            style={{
                              fontSize: "0.84rem",
                              color: "var(--brand-light)",
                              display: "inline-flex",
                              alignItems: "center",
                              gap: "0.35rem",
                            }}
                          >
                            <ExternalLink size={13} /> {ev.source}: {ev.title}
                          </a>
                        ))}
                      </div>
                    )}
                    {latestResult.online_verification.refuting_evidence?.length > 0 && (
                      <div style={{ marginTop: "0.65rem", display: "flex", flexDirection: "column", gap: "0.35rem" }}>
                        <div style={{ fontSize: "0.8rem", fontWeight: 600, color: "#fca5a5" }}>
                          Refuting / Counter-Evidence
                        </div>
                        {latestResult.online_verification.refuting_evidence.map((ev, idx) => (
                          <div key={`ref-${ev.url}-${idx}`} style={{ fontSize: "0.83rem" }}>
                            <a
                              href={ev.url}
                              target="_blank"
                              rel="noreferrer"
                              style={{
                                color: "#fca5a5",
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "0.35rem",
                              }}
                            >
                              <ExternalLink size={13} /> {ev.source}: {ev.title}
                            </a>
                            {ev.context_reason && (
                              <div className="text-muted" style={{ fontSize: "0.78rem" }}>
                                {ev.context_reason}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                    {latestResult.online_verification.mismatched_sources?.length > 0 && (
                      <div style={{ marginTop: "0.65rem", display: "flex", flexDirection: "column", gap: "0.25rem" }}>
                        <div className="text-muted" style={{ fontSize: "0.78rem", fontWeight: 600 }}>
                          Filtered Context Mismatches ({latestResult.online_verification.mismatched_sources.length} excluded)
                        </div>
                        {latestResult.online_verification.mismatched_sources.slice(0, 3).map((ev, idx) => (
                          <div key={`mis-${ev.url}-${idx}`} className="text-muted" style={{ fontSize: "0.78rem" }}>
                            • {ev.source}: {ev.title} — {ev.context_reason}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </Card>
        </div>

        {/* AI Analyst Chatbot (available after verifying news) */}
        {latestResult && <AnalystChat verificationResult={latestResult} />}

        {/* Bottom: Saved Prediction History CRUD */}
        <Card
          title="Verification History (MongoDB CRUD)"
          subtitle="Search, annotate with feedback/notes, or delete your stored verification records."
          action={
            <div className="filter-controls">
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search claims..."
                className="form-input"
              />
              <select
                value={verdictFilter}
                onChange={(e) => setVerdictFilter(e.target.value)}
                className="form-select"
              >
                <option value="">All Verdicts</option>
                <option value="Fake News">Fake News</option>
                <option value="Not A Fake News">Not A Fake News</option>
              </select>
            </div>
          }
        >
          {historyError && <div className="alert alert-error">{historyError}</div>}

          {historyLoading ? (
            <Loader message="Loading your MongoDB verification history..." />
          ) : history.length === 0 ? (
            <p className="text-muted">No verification logs match your filter yet.</p>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
              {history.map((item) => (
                <div
                  key={item.id}
                  style={{
                    padding: "1rem",
                    borderRadius: "12px",
                    background: "rgba(255,255,255,0.03)",
                    border: "1px solid var(--surface-border)",
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "flex-start",
                      gap: "1rem",
                      flexWrap: "wrap",
                    }}
                  >
                    <div style={{ flex: 1, minWidth: "240px" }}>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
                        <strong>{item.title}</strong>
                        <StatusBadge label={item.prediction} confidence={item.confidence} />
                        {item.user_feedback && (
                          <span className="badge badge-info">Feedback: {item.user_feedback}</span>
                        )}
                      </div>
                      <p className="text-muted" style={{ fontSize: "0.88rem", marginTop: "0.45rem" }}>
                        {item.text.length > 180 ? `${item.text.slice(0, 180)}...` : item.text}
                      </p>
                      {item.notes && (
                        <p style={{ fontSize: "0.85rem", marginTop: "0.35rem", color: "#cbd5e1" }}>
                          <strong>Notes:</strong> {item.notes}
                        </p>
                      )}
                    </div>

                    <div style={{ display: "flex", gap: "0.5rem" }}>
                      <button
                        type="button"
                        className="btn-secondary"
                        style={{ padding: "0.45rem 0.85rem", fontSize: "0.82rem" }}
                        onClick={() => startEdit(item)}
                      >
                        <Edit3 size={14} /> Edit
                      </button>
                      <button
                        type="button"
                        className="btn-danger"
                        style={{ padding: "0.45rem 0.85rem", fontSize: "0.82rem" }}
                        onClick={() => handleDelete(item.id)}
                      >
                        <Trash2 size={14} /> Delete
                      </button>
                    </div>
                  </div>

                  {editingId === item.id && (
                    <div
                      style={{
                        marginTop: "0.9rem",
                        paddingTop: "0.9rem",
                        borderTop: "1px solid var(--surface-border)",
                        display: "flex",
                        flexDirection: "column",
                        gap: "0.75rem",
                      }}
                    >
                      <div className="grid-2">
                        <div className="form-group" style={{ marginBottom: 0 }}>
                          <label className="form-label">Human Feedback Label</label>
                          <select
                            className="form-select"
                            value={editFeedback}
                            onChange={(e) => setEditFeedback(e.target.value)}
                          >
                            <option value="">None</option>
                            <option value="Not A Fake News">Not A Fake News</option>
                            <option value="Fake News">Fake News</option>
                          </select>
                        </div>
                        <div className="form-group" style={{ marginBottom: 0 }}>
                          <label className="form-label">Analyst Notes</label>
                          <input
                            type="text"
                            className="form-input"
                            value={editNotes}
                            onChange={(e) => setEditNotes(e.target.value)}
                            placeholder="Add source or verification notes..."
                          />
                        </div>
                      </div>
                      <div style={{ display: "flex", gap: "0.5rem" }}>
                        <button
                          type="button"
                          className="btn-primary"
                          style={{ padding: "0.45rem 1rem", fontSize: "0.85rem" }}
                          disabled={savingEdit}
                          onClick={() => handleSaveEdit(item.id)}
                        >
                          {savingEdit ? "Saving..." : "Save Update"}
                        </button>
                        <button
                          type="button"
                          className="btn-secondary"
                          style={{ padding: "0.45rem 1rem", fontSize: "0.85rem" }}
                          onClick={() => setEditingId(null)}
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </ProtectedRoute>
  );
}
