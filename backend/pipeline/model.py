"""
Stage 4: AI Model Implementation & Registry
-------------------------------------------
Trains four binary fake-news classifiers (Logistic Regression, Decision Tree,
Gradient Boosting, and Random Forest) on the engineered feature matrix, saves them
with joblib, and provides ModelRegistry for loading artifacts once at FastAPI startup.
"""

import logging
import time
from pathlib import Path
from typing import Any, Dict, Optional

import joblib
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier

from config import ARTIFACTS_DIR, MODELS_DIR
from pipeline.features import inspect_claim_coverage, transform_single_claim

logger = logging.getLogger(__name__)

MODEL_DISPLAY_NAMES = {
    "LR": "Logistic Regression",
    "DT": "Decision Tree",
    "GBC": "Gradient Boosting",
    "RFC": "Random Forest",
}

# Prioritise well-calibrated probability estimators over rigid single-tree leaves.
DEFAULT_MODEL_WEIGHTS = {
    "LR": 0.35,
    "RFC": 0.30,
    "GBC": 0.25,
    "DT": 0.10,
}


def train_models(
    X_train: Any,
    y_train: Any,
    models_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Fit all four classifiers on training features and persist them with joblib."""
    out_dir = models_dir or MODELS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    candidates = {
        "LR": LogisticRegression(max_iter=1000, C=1.0, random_state=42),
        "DT": DecisionTreeClassifier(max_depth=25, min_samples_leaf=5, random_state=42),
        "GBC": GradientBoostingClassifier(
            n_estimators=50,
            max_depth=3,
            subsample=0.8,
            max_features="sqrt",
            random_state=42,
        ),
        "RFC": RandomForestClassifier(
            n_estimators=80,
            min_samples_leaf=2,
            random_state=42,
            n_jobs=-1,
        ),
    }

    trained: Dict[str, Any] = {}
    for code, estimator in candidates.items():
        start = time.time()
        estimator.fit(X_train, y_train)
        elapsed = time.time() - start
        model_path = out_dir / f"{code}.joblib"
        joblib.dump(estimator, model_path)
        trained[code] = estimator
        logger.info("Trained and saved %s (%s) in %.2fs", code, MODEL_DISPLAY_NAMES[code], elapsed)

    return trained


class ModelRegistry:
    """
    Holds the fitted feature pipeline and trained classifiers in memory so FastAPI
    serves predictions without reloading disk artifacts on every request.
    """

    def __init__(self, artifacts_dir: Optional[Path] = None) -> None:
        self.artifacts_dir = artifacts_dir or ARTIFACTS_DIR
        self.models_dir = self.artifacts_dir / "models"
        self.feature_pipeline = None
        self.models: Dict[str, Any] = {}
        self.loaded = False

    def load(self) -> bool:
        """Load the feature transformer and all available model joblib files."""
        pipeline_file = self.artifacts_dir / "feature_pipeline.joblib"
        if not pipeline_file.exists():
            logger.warning("Feature pipeline artifact missing at %s", pipeline_file)
            self.loaded = False
            return False

        self.feature_pipeline = joblib.load(pipeline_file)
        loaded_models: Dict[str, Any] = {}

        for code in MODEL_DISPLAY_NAMES:
            path = self.models_dir / f"{code}.joblib"
            if path.exists():
                loaded_models[code] = joblib.load(path)

        self.models = loaded_models
        self.loaded = bool(self.feature_pipeline is not None and self.models)
        logger.info("ModelRegistry loaded %d models: %s", len(self.models), list(self.models.keys()))
        return self.loaded

    @staticmethod
    def _label_text(class_id: int) -> str:
        return "Not A Fake News" if class_id == 1 else "Fake News"

    def predict_claim(self, text: str, title: str = "") -> Dict[str, Any]:
        """
        Run inference across all loaded models for a single claim, apply calibrated
        model weights + short-claim coverage damping, and return the consensus verdict.
        """
        if not self.loaded or self.feature_pipeline is None or not self.models:
            raise RuntimeError("ML artifacts are not loaded. Run the training pipeline first.")

        X_vec = transform_single_claim(self.feature_pipeline, text=text, title=title)
        coverage = inspect_claim_coverage(self.feature_pipeline, text=text, title=title)
        ml_reliability = coverage["ml_reliability"]

        model_results: Dict[str, str] = {}
        model_probabilities: Dict[str, float] = {}
        weighted_sum = 0.0
        total_weight = 0.0

        for code, model in self.models.items():
            pred_class = int(model.predict(X_vec)[0])
            model_results[code] = self._label_text(pred_class)

            if hasattr(model, "predict_proba"):
                prob_real = float(model.predict_proba(X_vec)[0][1])
            else:
                prob_real = float(pred_class)

            weight = DEFAULT_MODEL_WEIGHTS.get(code, 0.25)
            weighted_sum += weight * prob_real
            total_weight += weight

            # Express per-model confidence damped smoothly for short/out-of-vocabulary inputs.
            raw_conf = prob_real if pred_class == 1 else (1.0 - prob_real)
            calibrated_conf = 0.50 + ml_reliability * (raw_conf - 0.50)
            model_probabilities[code] = round(calibrated_conf, 4)

        raw_weighted_real_prob = weighted_sum / max(1e-9, total_weight)
        calibrated_real_prob = 0.50 + ml_reliability * (raw_weighted_real_prob - 0.50)

        consensus_class = 1 if calibrated_real_prob >= 0.5 else 0
        consensus_label = self._label_text(consensus_class)
        consensus_confidence = (
            calibrated_real_prob if consensus_class == 1 else (1.0 - calibrated_real_prob)
        )

        return {
            "prediction": consensus_label,
            "predicted_class": consensus_class,
            "confidence": round(consensus_confidence, 4),
            "model_real_probability": round(calibrated_real_prob, 4),
            "raw_model_real_probability": round(raw_weighted_real_prob, 4),
            "ml_reliability": ml_reliability,
            "word_count": coverage["word_count"],
            "matched_tfidf_terms": coverage["matched_tfidf_terms"],
            "model_results": model_results,
            "model_confidences": model_probabilities,
        }
