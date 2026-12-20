"""
End-to-end 5-stage AI Pipeline Runner
-------------------------------------
Executes Stage 1 (Gather) -> Stage 2 (Clean) -> Stage 3 (Features) ->
Stage 4 (Model Training) -> Stage 5 (Evaluation & Persistence).
"""

import logging
import sys
from pathlib import Path
from typing import Any, Dict

# Allow running directly via `python pipeline/run_pipeline.py` from backend/
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from pipeline.clean import clean_data
from pipeline.evaluate import evaluate_models, persist_metrics_to_mongodb_sync
from pipeline.features import engineer_features
from pipeline.gather import gather_data
from pipeline.model import train_models

logger = logging.getLogger(__name__)


def run_full_pipeline(persist_mongo: bool = True) -> Dict[str, Any]:
    """Run all five ML pipeline stages sequentially and return a combined summary."""
    raw_df, gather_summary = gather_data()
    cleaned_df, clean_summary = clean_data(raw_df=raw_df)
    X_train, X_test, y_train, y_test, _, feature_summary = engineer_features(cleaned_df=cleaned_df)
    trained_models = train_models(X_train, y_train)
    eval_report = evaluate_models(trained_models, X_test, y_test)

    mongo_saved = False
    if persist_mongo:
        mongo_saved = persist_metrics_to_mongodb_sync(eval_report)

    return {
        "gather": gather_summary,
        "clean": clean_summary,
        "features": feature_summary,
        "evaluation": eval_report,
        "mongo_saved": mongo_saved,
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    summary = run_full_pipeline(persist_mongo=True)
    print("\n=== Pipeline Complete ===")
    for code, m in summary["evaluation"]["models"].items():
        print(
            f"{code:<4} ({m['name']:<20}) | Acc: {m['accuracy']:.4f} | "
            f"Prec: {m['precision']:.4f} | Rec: {m['recall']:.4f} | F1: {m['f1_score']:.4f} | AUC: {m['roc_auc']:.4f}"
        )
