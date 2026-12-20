"""
Stage 5: Model Accuracy & Performance Metrics
-------------------------------------------
Evaluates all trained classifiers on the held-out 80/20 test set, computes
Accuracy, Precision, Recall, F1-Score, Confusion Matrix, and ROC Curve points + AUC,
then saves the report to both MongoDB (model_metrics collection) and a local JSON file.
"""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)

from config import ARTIFACTS_DIR, get_settings
from pipeline.model import MODEL_DISPLAY_NAMES

logger = logging.getLogger(__name__)


def _downsample_roc(fpr: np.ndarray, tpr: np.ndarray, max_points: int = 40) -> List[Dict[str, float]]:
    """Reduce ROC arrays to evenly spaced points so frontend charts stay responsive."""
    if len(fpr) <= max_points:
        indices = np.arange(len(fpr))
    else:
        indices = np.linspace(0, len(fpr) - 1, max_points, dtype=int)
    return [
        {"fpr": round(float(fpr[i]), 4), "tpr": round(float(tpr[i]), 4)}
        for i in indices
    ]


def evaluate_models(
    models: Dict[str, Any],
    X_test: Any,
    y_test: Any,
    model_version: Optional[str] = None,
    output_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Compute full classification metrics for each trained model on the held-out test set."""
    settings = get_settings()
    version = model_version or settings.model_version
    evaluated_at = datetime.now(timezone.utc).isoformat()

    model_metrics: Dict[str, Dict[str, Any]] = {}
    best_model_code = None
    best_f1 = -1.0

    for code, model in models.items():
        y_pred = model.predict(X_test)
        if hasattr(model, "predict_proba"):
            y_prob = model.predict_proba(X_test)[:, 1]
        else:
            y_prob = y_pred

        acc = float(accuracy_score(y_test, y_pred))
        prec = float(precision_score(y_test, y_pred, zero_division=0))
        rec = float(recall_score(y_test, y_pred, zero_division=0))
        f1 = float(f1_score(y_test, y_pred, zero_division=0))
        cm = confusion_matrix(y_test, y_pred).tolist()
        auc_score = float(roc_auc_score(y_test, y_prob))
        fpr, tpr, _ = roc_curve(y_test, y_prob)

        model_metrics[code] = {
            "code": code,
            "name": MODEL_DISPLAY_NAMES.get(code, code),
            "accuracy": round(acc, 4),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1_score": round(f1, 4),
            "roc_auc": round(auc_score, 4),
            "confusion_matrix": cm,
            "roc_curve": _downsample_roc(fpr, tpr),
        }

        if f1 > best_f1:
            best_f1 = f1
            best_model_code = code

    report = {
        "model_version": version,
        "evaluated_at": evaluated_at,
        "test_samples": int(len(y_test)),
        "best_model": best_model_code,
        "models": model_metrics,
    }

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    target_path = output_file or (ARTIFACTS_DIR / "metrics.json")
    with open(target_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)

    logger.info(
        "Stage 5 [Evaluate] complete: best=%s (F1=%.4f), saved to %s",
        best_model_code,
        best_f1,
        target_path,
    )
    return report


def persist_metrics_to_mongodb_sync(report: Dict[str, Any]) -> bool:
    """Save the evaluation report into MongoDB model_metrics collection when running offline scripts."""
    from pymongo import MongoClient
    from database import ensure_srv_dns_if_needed

    settings = get_settings()
    try:
        ensure_srv_dns_if_needed(settings.mongo_uri)
        client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=8000)
        db = client[settings.mongo_db_name]
        doc = {**report, "created_at": datetime.now(timezone.utc)}
        db["model_metrics"].insert_one(doc)
        client.close()
        logger.info("Persisted model metrics (%s) to MongoDB.", report.get("model_version"))
        return True
    except Exception as exc:
        logger.warning("Could not persist metrics to MongoDB during offline script run: %s", exc)
        return False
