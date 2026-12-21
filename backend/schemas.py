"""Pydantic request and response schemas for authentication, predictions, and metrics."""

from datetime import datetime
import re
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, EmailStr, Field, field_validator


class UserRegisterRequest(BaseModel):
    """Validated user registration payload enforcing username format and password strength."""

    username: str = Field(..., min_length=3, max_length=30)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not re.match(r"^[a-zA-Z0-9_]+$", cleaned):
            raise ValueError("Username may only contain letters, numbers, and underscores.")
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        if not re.search(r"[A-Z]", value):
            raise ValueError("Password must include at least one uppercase letter.")
        if not re.search(r"[a-z]", value):
            raise ValueError("Password must include at least one lowercase letter.")
        if not re.search(r"\d", value):
            raise ValueError("Password must include at least one digit.")
        return value


class UserOut(BaseModel):
    """Public-safe user representation excluding password hashes."""

    id: str
    username: str
    email: EmailStr
    role: Literal["user", "admin"] = "user"
    created_at: Optional[datetime] = None


class TokenResponse(BaseModel):
    """OAuth2 bearer token payload returned after successful login."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class PredictRequest(BaseModel):
    """News verification payload sent to POST /predict."""

    title: str = Field(default="", max_length=300)
    text: str = Field(..., min_length=15, max_length=25000)
    subject: str = Field(default="General", max_length=60)
    run_online_check: bool = Field(default=True)

    @field_validator("text")
    @classmethod
    def check_non_blank_text(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 15:
            raise ValueError("Please enter at least 15 characters of news text to verify.")
        return stripped


class PredictResponse(BaseModel):
    """Structured inference response saved to MongoDB and returned to the frontend."""

    id: str
    title: str
    text: str
    subject: str
    prediction: str
    confidence: float
    model_results: Dict[str, str]
    model_confidences: Dict[str, float]
    online_verification: Optional[Dict[str, Any]] = None
    scoring_breakdown: Optional[Dict[str, Any]] = None
    user_feedback: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime


class PredictionUpdateRequest(BaseModel):
    """Mutable fields on a saved prediction log (used by PUT /predictions/{id})."""

    title: Optional[str] = Field(default=None, max_length=300)
    user_feedback: Optional[Literal["Fake News", "True News", "Not A Fake News"]] = None
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("user_feedback")
    @classmethod
    def normalize_feedback_label(cls, value: Optional[str]) -> Optional[str]:
        if value == "Not A Fake News":
            return "True News"
        return value


class PredictionListResponse(BaseModel):
    """Paginated list of prediction logs."""

    items: List[Dict[str, Any]]
    total: int


class RoleUpdateRequest(BaseModel):
    """Admin payload for promoting or demoting a user account."""

    role: Literal["user", "admin"]


class ChatMessage(BaseModel):
    """Single message turn in the AI Analyst conversation."""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class AnalystChatRequest(BaseModel):
    """Payload sent to POST /analyst/chat after a user verifies a news claim."""

    claim_title: str = Field(default="Untitled Claim", max_length=300)
    claim_text: str = Field(..., min_length=5, max_length=25000)
    verdict: str = Field(..., min_length=2, max_length=100)
    confidence: float = Field(..., ge=0.0, le=1.0)
    model_results: Dict[str, str] = Field(default_factory=dict)
    online_verification: Optional[Dict[str, Any]] = None
    message: str = Field(..., min_length=1, max_length=2000)
    history: List[ChatMessage] = Field(default_factory=list)


class AnalystChatResponse(BaseModel):
    """AI Analyst response returned to the frontend chatbot."""

    reply: str
    model: str
