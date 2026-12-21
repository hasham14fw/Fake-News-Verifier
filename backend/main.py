"""
SmartVerifier FastAPI Backend
-----------------------------
Exposes OAuth2/JWT authentication, role-based access control, ML fake-news
inference (with models loaded once during app lifespan), MongoDB prediction
CRUD, and live model evaluation metrics.
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import logging
from typing import Any, Dict, Optional

from bson import ObjectId
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

from auth import (
    create_access_token,
    get_current_user,
    hash_password,
    require_admin,
    verify_password,
)
from analyst import NewsAnalystBot
from config import ARTIFACTS_DIR, get_settings
from database import connect_to_mongo, get_db, seed_metrics_if_empty
from pipeline.model import ModelRegistry
from pipeline.run_pipeline import run_full_pipeline
from schemas import (
    AnalystChatRequest,
    AnalystChatResponse,
    PredictionListResponse,
    PredictionUpdateRequest,
    PredictRequest,
    PredictResponse,
    RoleUpdateRequest,
    TokenResponse,
    UserOut,
    UserRegisterRequest,
)
from verifier import NewsVerifier

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("smartverifier.api")


def _normalize_verdict_label(label: Optional[str]) -> Optional[str]:
    """Map legacy 'Not A Fake News' labels to 'True News' for consistent display."""
    return "True News" if label == "Not A Fake News" else label


def _serialize_prediction(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a MongoDB prediction document into a JSON-safe dictionary."""
    raw_models = doc.get("model_results", {}) or {}
    normalized_models = {k: _normalize_verdict_label(v) for k, v in raw_models.items()}
    return {
        "id": str(doc["_id"]),
        "user_id": doc.get("user_id"),
        "username": doc.get("username"),
        "title": doc.get("title", ""),
        "text": doc.get("text", ""),
        "subject": doc.get("subject", "General"),
        "prediction": _normalize_verdict_label(doc.get("prediction")),
        "confidence": doc.get("confidence", 0.0),
        "model_results": normalized_models,
        "model_confidences": doc.get("model_confidences", {}),
        "online_verification": doc.get("online_verification"),
        "scoring_breakdown": doc.get("scoring_breakdown"),
        "user_feedback": _normalize_verdict_label(doc.get("user_feedback")),
        "notes": doc.get("notes"),
        "created_at": doc.get("created_at"),
        "updated_at": doc.get("updated_at"),
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load ML artifacts and establish the MongoDB connection once at startup."""
    settings = get_settings()
    logger.info("Starting %s...", settings.app_name)

    # 1. Connect to MongoDB
    client, db = await connect_to_mongo()
    app.state.mongo_client = client
    app.state.db = db

    # 2. Load feature transformer and trained models into memory once
    registry = ModelRegistry()
    registry.load()
    app.state.model_registry = registry
    app.state.online_verifier = NewsVerifier()
    app.state.analyst_bot = NewsAnalystBot()

    # 3. Ensure MongoDB has an initial model_metrics record if training ran offline
    await seed_metrics_if_empty(db)

    yield

    if app.state.mongo_client is not None:
        app.state.mongo_client.close()
        logger.info("Closed MongoDB connection.")


settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    description="Full-stack AI Fake News Verification API with OAuth2/JWT, RBAC, and MongoDB.",
    lifespan=lifespan,
)

# Restrict CORS exclusively to configured frontend origin(s).
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Custom Exception Handlers
# ---------------------------------------------------------------------------
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = [
        {
            "field": ".".join(str(loc) for loc in err.get("loc", [])),
            "message": err.get("msg", "Invalid input"),
        }
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": "Input validation failed.", "errors": errors},
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=exc.headers,
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An unexpected internal error occurred."},
    )


# ---------------------------------------------------------------------------
# Public Health & Leaderboard Endpoints
# ---------------------------------------------------------------------------
@app.get("/health", tags=["System"])
async def health_check(request: Request):
    """Report API readiness, ML model status, and MongoDB connectivity."""
    registry: ModelRegistry = request.app.state.model_registry
    db_connected = request.app.state.db is not None
    return {
        "status": "ok",
        "models_loaded": registry.loaded,
        "available_models": list(registry.models.keys()),
        "database_connected": db_connected,
    }


@app.get("/leaderboard", tags=["Public"])
async def get_public_leaderboard(request: Request):
    """
    Public summary of model evaluation scores for the ISR leaderboard page.
    Reads from MongoDB when connected and falls back to the local evaluation snapshot.
    """
    db = getattr(request.app.state, "db", None)
    doc = None
    if db is not None:
        doc = await db["model_metrics"].find_one({}, sort=[("evaluated_at", -1)])

    if doc is None:
        metrics_file = ARTIFACTS_DIR / "metrics.json"
        if not metrics_file.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No model metrics available yet. Run the training pipeline first.",
            )
        with open(metrics_file, "r", encoding="utf-8") as handle:
            doc = json.load(handle)

    models_summary = [
        {
            "code": code,
            "name": info["name"],
            "accuracy": info["accuracy"],
            "precision": info["precision"],
            "recall": info["recall"],
            "f1_score": info["f1_score"],
            "roc_auc": info["roc_auc"],
        }
        for code, info in doc.get("models", {}).items()
    ]
    models_summary.sort(key=lambda item: item["f1_score"], reverse=True)

    return {
        "model_version": doc.get("model_version"),
        "evaluated_at": doc.get("evaluated_at"),
        "test_samples": doc.get("test_samples"),
        "best_model": doc.get("best_model"),
        "leaderboard": models_summary,
    }


# ---------------------------------------------------------------------------
# Authentication Routes (Tier C)
# ---------------------------------------------------------------------------
@app.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED, tags=["Auth"])
async def register_user(payload: UserRegisterRequest, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Register a new standard user account with salted bcrypt password hashing."""
    now = datetime.now(timezone.utc)
    user_doc = {
        "username": payload.username,
        "email": payload.email.lower(),
        "hashed_password": hash_password(payload.password),
        "role": "user",
        "created_at": now,
    }

    try:
        result = await db["users"].insert_one(user_doc)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with that username or email already exists.",
        )

    return UserOut(
        id=str(result.inserted_id),
        username=user_doc["username"],
        email=user_doc["email"],
        role=user_doc["role"],
        created_at=now,
    )


@app.post("/token", response_model=TokenResponse, tags=["Auth"])
async def login_for_access_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """OAuth2 password-flow login returning a short-lived signed JWT."""
    identifier = form_data.username.strip()
    user = await db["users"].find_one(
        {"$or": [{"username": identifier}, {"email": identifier.lower()}]}
    )

    # Always return a generic failure message to avoid user enumeration.
    if not user or not verify_password(form_data.password, user.get("hashed_password", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = str(user["_id"])
    role = user.get("role", "user")
    token = create_access_token(user_id=user_id, username=user["username"], role=role)
    cfg = get_settings()

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=cfg.access_token_expire_minutes * 60,
        user=UserOut(
            id=user_id,
            username=user["username"],
            email=user["email"],
            role=role,
            created_at=user.get("created_at"),
        ),
    )


@app.get("/me", response_model=UserOut, tags=["Auth"])
async def read_current_profile(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Return the authenticated user's profile."""
    return UserOut(**current_user)


# ---------------------------------------------------------------------------
# Protected AI Inference & Evaluation Metrics Routes
# ---------------------------------------------------------------------------
def _compute_contextual_verdict(
    ml_output: Dict[str, Any],
    online_result: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Fuse calibrated ML probabilities with context-matched online verification evidence
    using reliability-aware dynamic weights.
    """
    model_real_prob = ml_output.get("model_real_probability")
    if model_real_prob is None:
        model_real_prob = (
            ml_output["confidence"]
            if ml_output["prediction"] in {"True News", "Not A Fake News"}
            else (1.0 - ml_output["confidence"])
        )
    model_real_prob = float(model_real_prob)
    raw_ml_real_prob = float(ml_output.get("raw_model_real_probability", model_real_prob))
    ml_reliability = float(ml_output.get("ml_reliability", 1.0))

    if online_result is None or online_result.get("context_status") == "UNAVAILABLE":
        final_prediction = "True News" if model_real_prob >= 0.5 else "Fake News"
        final_confidence = model_real_prob if final_prediction == "True News" else (1.0 - model_real_prob)
        return {
            "prediction": final_prediction,
            "confidence": round(final_confidence, 4),
            "scoring_breakdown": {
                "ml_weight": 1.0,
                "online_weight": 0.0,
                "ml_real_probability": round(model_real_prob, 4),
                "raw_ml_real_probability": round(raw_ml_real_prob, 4),
                "ml_reliability": round(ml_reliability, 4),
                "online_real_probability": None,
                "context_status": "UNAVAILABLE" if online_result else "SKIPPED",
                "context_match_score": 0.0,
                "final_real_probability": round(model_real_prob, 4),
            },
        }

    trusted_ev = online_result.get("trusted_evidence") or []
    refuting_ev = online_result.get("refuting_evidence") or []
    mismatched_ev = online_result.get("mismatched_sources") or []

    context_status = online_result.get("context_status")
    if not context_status:
        if refuting_ev and not trusted_ev:
            context_status = "REFUTED"
        elif trusted_ev:
            context_status = "SUPPORTED"
        elif mismatched_ev:
            context_status = "CONTEXT_MISMATCH"
        else:
            context_status = "UNVERIFIED"

    online_real_prob = online_result.get("online_real_probability")
    if online_real_prob is None:
        if context_status == "SUPPORTED":
            online_real_prob = max(0.75, float(online_result.get("confidence_score") or 0.85))
        elif context_status == "REFUTED":
            online_real_prob = min(0.15, 1.0 - float(online_result.get("confidence_score") or 0.85))
        elif context_status == "CONTEXT_MISMATCH":
            online_real_prob = 0.18
        else:
            online_real_prob = 0.30
    online_real_prob = float(online_real_prob)

    if context_status == "SUPPORTED":
        if len(trusted_ev) >= 2:
            base_online_w = 0.78
            online_weight = min(0.88, base_online_w + (1.0 - ml_reliability) * 0.12)
        elif len(trusted_ev) == 1:
            base_online_w = 0.68
            online_weight = min(0.84, base_online_w + (1.0 - ml_reliability) * 0.12)
        else:
            online_weight = 0.45
    elif context_status == "REFUTED":
        online_weight = min(0.90, 0.80 + (1.0 - ml_reliability) * 0.10)
    elif context_status == "CONTEXT_MISMATCH":
        online_weight = min(0.85, 0.72 + (1.0 - ml_reliability) * 0.12)
    else:
        # Short/unseen claims with zero online evidence shouldn't be rubber-stamped by ML priors.
        online_weight = 0.65 if ml_reliability < 0.55 else 0.20

    online_weight = round(max(0.0, min(1.0, online_weight)), 4)
    ml_weight = round(1.0 - online_weight, 4)
    final_real_prob = (online_weight * online_real_prob) + (ml_weight * model_real_prob)
    final_prediction = "True News" if final_real_prob >= 0.5 else "Fake News"
    final_confidence = final_real_prob if final_prediction == "True News" else (1.0 - final_real_prob)

    return {
        "prediction": final_prediction,
        "confidence": round(final_confidence, 4),
        "scoring_breakdown": {
            "ml_weight": ml_weight,
            "online_weight": online_weight,
            "ml_real_probability": round(model_real_prob, 4),
            "raw_ml_real_probability": round(raw_ml_real_prob, 4),
            "ml_reliability": round(ml_reliability, 4),
            "online_real_probability": round(online_real_prob, 4),
            "context_status": context_status,
            "context_match_score": float(online_result.get("context_match_score", 0.0)),
            "final_real_probability": round(final_real_prob, 4),
        },
    }


@app.post("/predict", response_model=PredictResponse, status_code=status.HTTP_201_CREATED, tags=["AI"])
async def predict_news(
    payload: PredictRequest,
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """
    Run fake-news classification using pre-loaded models (and optional context-matched
    trusted-source web corroboration), then persist the prediction log to MongoDB.
    """
    registry: ModelRegistry = request.app.state.model_registry
    if not registry.loaded:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ML models are not loaded yet. Ask an administrator to run or reload the pipeline.",
        )

    ml_output = await run_in_threadpool(registry.predict_claim, text=payload.text, title=payload.title)

    online_result = None
    if payload.run_online_check:
        verifier: NewsVerifier = request.app.state.online_verifier
        online_result = await run_in_threadpool(verifier.verify, payload.text, title=payload.title)

    fused = _compute_contextual_verdict(ml_output=ml_output, online_result=online_result)
    final_prediction = fused["prediction"]
    final_confidence = fused["confidence"]
    scoring_breakdown = fused["scoring_breakdown"]

    now = datetime.now(timezone.utc)
    record = {
        "user_id": current_user["id"],
        "username": current_user["username"],
        "title": payload.title.strip() or "Untitled Claim",
        "text": payload.text,
        "subject": payload.subject.strip() or "General",
        "prediction": final_prediction,
        "confidence": final_confidence,
        "model_results": ml_output["model_results"],
        "model_confidences": ml_output["model_confidences"],
        "online_verification": online_result,
        "scoring_breakdown": scoring_breakdown,
        "user_feedback": None,
        "notes": None,
        "created_at": now,
        "updated_at": now,
    }

    insert_res = await db["predictions"].insert_one(record)

    return PredictResponse(
        id=str(insert_res.inserted_id),
        title=record["title"],
        text=record["text"],
        subject=record["subject"],
        prediction=record["prediction"],
        confidence=record["confidence"],
        model_results=record["model_results"],
        model_confidences=record["model_confidences"],
        online_verification=record["online_verification"],
        scoring_breakdown=record["scoring_breakdown"],
        user_feedback=None,
        notes=None,
        created_at=now,
    )


@app.post("/analyst/chat", response_model=AnalystChatResponse, tags=["AI"])
async def consult_ai_analyst(
    payload: AnalystChatRequest,
    request: Request,
    _: Dict[str, Any] = Depends(get_current_user),
):
    """Consult the Gemini AI Analyst chatbot about a verified news claim and its evidence."""
    bot: NewsAnalystBot = getattr(request.app.state, "analyst_bot", None) or NewsAnalystBot()
    try:
        reply = await run_in_threadpool(
            bot.reply,
            claim_title=payload.claim_title,
            claim_text=payload.claim_text,
            verdict=payload.verdict,
            confidence=payload.confidence,
            model_results=payload.model_results,
            online_verification=payload.online_verification,
            message=payload.message.strip(),
            history=[m.model_dump() for m in payload.history],
        )
        return AnalystChatResponse(reply=reply, model=bot.model_name)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )


@app.get("/metrics", tags=["AI"])
async def get_model_metrics(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Return full evaluation metrics (Accuracy, Precision, Recall, F1, Confusion Matrix, ROC) from MongoDB."""
    doc = await db["model_metrics"].find_one({}, sort=[("evaluated_at", -1)])
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No evaluation metrics found in MongoDB.",
        )

    doc.pop("_id", None)
    doc.pop("created_at", None)
    return doc


# ---------------------------------------------------------------------------
# Full CRUD on MongoDB Predictions Collection (Protected)
# ---------------------------------------------------------------------------
@app.get("/predictions", response_model=PredictionListResponse, tags=["Predictions CRUD"])
async def list_user_predictions(
    search: Optional[str] = Query(default=None, description="Filter by text or title substring"),
    verdict: Optional[str] = Query(default=None, description="Filter by 'Fake News' or 'True News'"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """List the logged-in user's verification history with optional search and verdict filters."""
    query: Dict[str, Any] = {"user_id": current_user["id"]}
    if verdict:
        if verdict in {"True News", "Not A Fake News"}:
            query["prediction"] = {"$in": ["True News", "Not A Fake News"]}
        else:
            query["prediction"] = verdict
    if search:
        query["$or"] = [
            {"title": {"$regex": search, "$options": "i"}},
            {"text": {"$regex": search, "$options": "i"}},
        ]

    total = await db["predictions"].count_documents(query)
    cursor = db["predictions"].find(query).sort("created_at", -1).skip(skip).limit(limit)
    items = [_serialize_prediction(doc) async for doc in cursor]
    return PredictionListResponse(items=items, total=total)


@app.get("/predictions/{prediction_id}", tags=["Predictions CRUD"])
async def get_prediction_by_id(
    prediction_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Fetch a single prediction log by MongoDB ObjectId."""
    if not ObjectId.is_valid(prediction_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid prediction ID format.")

    doc = await db["predictions"].find_one({"_id": ObjectId(prediction_id)})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction log not found.")

    if doc["user_id"] != current_user["id"] and current_user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied for this record.")

    return _serialize_prediction(doc)


@app.put("/predictions/{prediction_id}", tags=["Predictions CRUD"])
async def update_prediction(
    prediction_id: str,
    payload: PredictionUpdateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Update title, human feedback label, or analyst notes on an existing prediction log."""
    if not ObjectId.is_valid(prediction_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid prediction ID format.")

    doc = await db["predictions"].find_one({"_id": ObjectId(prediction_id)})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction log not found.")

    if doc["user_id"] != current_user["id"] and current_user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied for this record.")

    updates: Dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
    if payload.title is not None:
        updates["title"] = payload.title.strip() or doc.get("title", "Untitled Claim")
    if payload.user_feedback is not None:
        updates["user_feedback"] = payload.user_feedback
    if payload.notes is not None:
        updates["notes"] = payload.notes.strip()

    await db["predictions"].update_one({"_id": ObjectId(prediction_id)}, {"$set": updates})
    updated_doc = await db["predictions"].find_one({"_id": ObjectId(prediction_id)})
    return _serialize_prediction(updated_doc)


@app.delete("/predictions/{prediction_id}", status_code=status.HTTP_200_OK, tags=["Predictions CRUD"])
async def delete_prediction(
    prediction_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Delete a prediction record from MongoDB."""
    if not ObjectId.is_valid(prediction_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid prediction ID format.")

    doc = await db["predictions"].find_one({"_id": ObjectId(prediction_id)})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction log not found.")

    if doc["user_id"] != current_user["id"] and current_user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied for this record.")

    await db["predictions"].delete_one({"_id": ObjectId(prediction_id)})
    return {"detail": "Prediction deleted.", "id": prediction_id}


# ---------------------------------------------------------------------------
# Admin-Only RBAC Endpoints (C4)
# ---------------------------------------------------------------------------
@app.get("/admin/logs", response_model=PredictionListResponse, tags=["Admin"])
async def admin_list_all_logs(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    _: Dict[str, Any] = Depends(require_admin),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Admin-only route returning prediction logs across all users."""
    total = await db["predictions"].count_documents({})
    cursor = db["predictions"].find({}).sort("created_at", -1).skip(skip).limit(limit)
    items = [_serialize_prediction(doc) async for doc in cursor]
    return PredictionListResponse(items=items, total=total)


@app.get("/admin/users", tags=["Admin"])
async def admin_list_users(
    _: Dict[str, Any] = Depends(require_admin),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Admin-only route listing registered users without password hashes."""
    cursor = db["users"].find({}, {"hashed_password": 0}).sort("created_at", -1)
    users = [
        {
            "id": str(user["_id"]),
            "username": user["username"],
            "email": user["email"],
            "role": user.get("role", "user"),
            "created_at": user.get("created_at"),
        }
        async for user in cursor
    ]
    return {"items": users, "total": len(users)}


@app.put("/admin/users/{user_id}/role", tags=["Admin"])
async def admin_update_user_role(
    user_id: str,
    payload: RoleUpdateRequest,
    current_admin: Dict[str, Any] = Depends(require_admin),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Admin-only route to promote or demote another user's role."""
    if not ObjectId.is_valid(user_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid user ID format.")
    if user_id == current_admin["id"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot change your own role.")

    res = await db["users"].update_one({"_id": ObjectId(user_id)}, {"$set": {"role": payload.role}})
    if res.matched_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    return {"detail": f"Updated user role to '{payload.role}'.", "user_id": user_id, "role": payload.role}


@app.delete("/admin/users/{user_id}", tags=["Admin"])
async def admin_delete_user(
    user_id: str,
    current_admin: Dict[str, Any] = Depends(require_admin),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Admin-only route to remove a user account and its prediction history."""
    if not ObjectId.is_valid(user_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid user ID format.")
    if user_id == current_admin["id"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete your own admin account.")

    res = await db["users"].delete_one({"_id": ObjectId(user_id)})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    await db["predictions"].delete_many({"user_id": user_id})
    return {"detail": "User account deleted.", "user_id": user_id}


@app.post("/admin/reload", tags=["Admin"])
async def admin_reload_models(
    request: Request,
    _: Dict[str, Any] = Depends(require_admin),
):
    """Admin-only route to reload saved ML artifacts into app.state without restarting FastAPI."""
    registry: ModelRegistry = request.app.state.model_registry
    loaded = registry.load()
    if not loaded:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to reload model artifacts.")
    return {"detail": "Models reloaded into memory.", "models": list(registry.models.keys())}


@app.post("/admin/retrain", tags=["Admin"])
async def admin_retrain_pipeline(
    request: Request,
    _: Dict[str, Any] = Depends(require_admin),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Admin-only route to execute all 5 ML pipeline stages, store fresh metrics, and reload models."""
    summary = run_full_pipeline(persist_mongo=False)
    eval_doc = {**summary["evaluation"], "created_at": datetime.now(timezone.utc)}
    await db["model_metrics"].insert_one(eval_doc)

    registry: ModelRegistry = request.app.state.model_registry
    registry.load()

    return {
        "detail": "5-stage ML pipeline retrained and reloaded successfully.",
        "best_model": summary["evaluation"]["best_model"],
        "model_version": summary["evaluation"]["model_version"],
        "test_samples": summary["evaluation"]["test_samples"],
    }
