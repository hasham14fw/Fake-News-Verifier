"""Gemini-powered AI Analyst chatbot for explaining fake-news verdicts and evidence."""

import json
import logging
from typing import Any, Dict, List, Optional

from google import genai
from google.genai import types

from config import get_settings

logger = logging.getLogger(__name__)


class NewsAnalystBot:
    """Conversational AI Analyst that answers follow-up questions about a verified news claim."""

    def __init__(self) -> None:
        settings = get_settings()
        self.model_name = settings.gemini_model
        self.api_key = settings.gemini_api_key
        self._client = genai.Client(api_key=self.api_key) if self.api_key else None

    def _build_system_instruction(
        self,
        claim_title: str,
        claim_text: str,
        verdict: str,
        confidence: float,
        model_results: Dict[str, str],
        online_verification: Optional[Dict[str, Any]],
    ) -> str:
        evidence_summary = json.dumps(online_verification or {}, default=str)
        models_summary = json.dumps(model_results or {})

        return (
            "You are SmartVerifier's AI News Analyst. A user has just verified a news claim and is consulting you "
            "for deeper analysis, context, and fact-checking guidance.\n\n"
            f"Claim Title: {claim_title or 'Untitled Claim'}\n"
            f"Claim Text: {claim_text[:4000]}\n"
            f"Final Verdict: {verdict} ({confidence * 100:.1f}% confidence)\n"
            f"ML Model Breakdown: {models_summary}\n"
            f"Trusted-Source Web Verification: {evidence_summary[:3000]}\n\n"
            "Instructions:\n"
            "- Explain clearly and objectively why the models, context matcher, and trusted web sources reached this result.\n"
            "- Reference specific supporting or refuting sources from the verification evidence, and note any rejected context mismatches (such as articles about a different person or historical event) when present.\n"
            "- If no context-matched trusted sources corroborated the claim, advise the user on concrete steps to cross-check it.\n"
            "- Keep responses concise, well-structured, and strictly grounded in the provided evidence."
        )

    def reply(
        self,
        *,
        claim_title: str,
        claim_text: str,
        verdict: str,
        confidence: float,
        model_results: Dict[str, str],
        online_verification: Optional[Dict[str, Any]],
        message: str,
        history: List[Dict[str, str]],
    ) -> str:
        """Send the claim context, recent chat history, and user question to Gemini."""
        if not self._client:
            raise RuntimeError("GEMINI_API_KEY is not configured in backend/.env.")

        system_instruction = self._build_system_instruction(
            claim_title=claim_title,
            claim_text=claim_text,
            verdict=verdict,
            confidence=confidence,
            model_results=model_results,
            online_verification=online_verification,
        )

        # Build a clean multi-turn prompt preserving recent conversation context.
        transcript_lines = []
        for turn in history[-8:]:
            speaker = "User" if turn.get("role") == "user" else "AI Analyst"
            transcript_lines.append(f"{speaker}: {turn.get('content', '')}")
        transcript_lines.append(f"User: {message}")
        prompt = "\n".join(transcript_lines)

        try:
            response = self._client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=0.35,
                    max_output_tokens=600,
                ),
            )
            text = (response.text or "").strip()
            return text or "I could not generate an analysis for this question. Please try rephrasing."
        except Exception as exc:
            logger.error("Gemini AI Analyst error: %s", exc)
            raise RuntimeError(f"AI Analyst service error: {exc}") from exc
