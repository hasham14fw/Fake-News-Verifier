"use client";

import { useEffect, useState } from "react";
import { Bot, Send, Sparkles } from "lucide-react";
import Card from "./Card";
import { useApi } from "../hooks/useApi";

const QUICK_PROMPTS = [
  "Why did the models and trusted sources give this verdict?",
  "Summarize the trusted-source evidence found for this claim.",
  "What fact-checking steps should I take before sharing this?",
];

export default function AnalystChat({ verificationResult }) {
  const { request } = useApi();
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  // Reset conversation whenever a new claim is verified.
  useEffect(() => {
    setMessages([]);
    setInput("");
    setError("");
  }, [verificationResult?.id]);

  const sendMessage = async (textToSend) => {
    const trimmed = (textToSend ?? input).trim();
    if (!trimmed || sending || !verificationResult) return;

    const userTurn = { role: "user", content: trimmed };
    const nextHistory = [...messages, userTurn];
    setMessages(nextHistory);
    setInput("");
    setError("");
    setSending(true);

    try {
      const res = await request("/analyst/chat", {
        method: "POST",
        body: JSON.stringify({
          claim_title: verificationResult.title || "Untitled Claim",
          claim_text: verificationResult.text,
          verdict: verificationResult.prediction,
          confidence: verificationResult.confidence,
          model_results: verificationResult.model_results || {},
          online_verification: verificationResult.online_verification || null,
          message: trimmed,
          history: messages,
        }),
      });

      setMessages((prev) => [...prev, { role: "assistant", content: res.reply }]);
    } catch (err) {
      setError(err.message || "AI Analyst could not respond right now.");
    } finally {
      setSending(false);
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    sendMessage();
  };

  return (
    <Card
      title="Consult AI Analyst"
      subtitle="Ask follow-up questions about this news claim, model breakdown, or trusted-source evidence."
      icon={<Bot size={20} className="icon-glow" />}
    >
      {error && <div className="alert alert-error">{error}</div>}

      {messages.length === 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", marginBottom: "1rem" }}>
          {QUICK_PROMPTS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              className="btn-secondary"
              style={{ padding: "0.45rem 0.85rem", fontSize: "0.82rem" }}
              disabled={sending}
              onClick={() => sendMessage(prompt)}
            >
              <Sparkles size={13} /> {prompt}
            </button>
          ))}
        </div>
      )}

      {messages.length > 0 && (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: "0.75rem",
            maxHeight: "340px",
            overflowY: "auto",
            padding: "0.9rem",
            marginBottom: "1rem",
            borderRadius: "12px",
            background: "rgba(0, 0, 0, 0.25)",
            border: "1px solid var(--surface-border)",
          }}
        >
          {messages.map((msg, idx) => {
            const isUser = msg.role === "user";
            return (
              <div
                key={`${msg.role}-${idx}`}
                style={{
                  alignSelf: isUser ? "flex-end" : "flex-start",
                  maxWidth: "85%",
                  padding: "0.75rem 1rem",
                  borderRadius: "12px",
                  background: isUser ? "rgba(124, 58, 237, 0.28)" : "rgba(255, 255, 255, 0.06)",
                  border: `1px solid ${isUser ? "rgba(167, 139, 250, 0.4)" : "var(--surface-border)"}`,
                  whiteSpace: "pre-wrap",
                  fontSize: "0.92rem",
                  lineHeight: 1.55,
                }}
              >
                <div
                  className="text-muted"
                  style={{ fontSize: "0.75rem", fontWeight: 600, marginBottom: "0.25rem" }}
                >
                  {isUser ? "You" : "AI Analyst"}
                </div>
                {msg.content}
              </div>
            );
          })}

          {sending && (
            <div className="text-muted" style={{ fontSize: "0.86rem", fontStyle: "italic" }}>
              AI Analyst is analyzing the claim...
            </div>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="chat-form">
        <input
          type="text"
          className="form-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask the AI Analyst about this news verification..."
          disabled={sending}
        />
        <button
          type="submit"
          className="btn-primary"
          disabled={sending || !input.trim()}
          style={{ whiteSpace: "nowrap" }}
        >
          <Send size={16} /> {sending ? "Thinking..." : "Ask"}
        </button>
      </form>
    </Card>
  );
}
