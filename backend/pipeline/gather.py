"""
Stage 1: Data Gathering
-----------------------
Collects the Kaggle Fake & Real News dataset (Fake.csv and True.csv), validates every
record against a Pydantic schema, logs and drops malformed rows, and stores a
versioned raw snapshot inside data/raw/ (plus optional MongoDB persistence).
"""

from datetime import datetime, timezone
import logging
from pathlib import Path
from typing import Optional, Tuple, Dict, Any

import pandas as pd
from pydantic import BaseModel, Field, field_validator

from config import DATA_DIR

logger = logging.getLogger(__name__)


class RawNewsRecord(BaseModel):
    """Schema enforced on every incoming news article before entering the pipeline."""

    title: Optional[str] = Field(default="")
    text: str = Field(..., min_length=1)
    subject: Optional[str] = Field(default="General")
    date: Optional[str] = Field(default="Unknown")
    label: int = Field(..., ge=0, le=1)

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("Article text cannot be empty or whitespace only.")
        return value


def gather_data(
    fake_csv: Optional[Path] = None,
    true_csv: Optional[Path] = None,
    raw_dir: Optional[Path] = None,
    version: Optional[str] = None,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Load raw CSV datasets, validate each row via Pydantic, and save a versioned raw CSV.
    Returns the validated DataFrame and a gathering summary dictionary.
    """
    fake_path = fake_csv or (DATA_DIR / "Fake.csv")
    true_path = true_csv or (DATA_DIR / "True.csv")
    output_dir = raw_dir or (DATA_DIR / "raw")
    output_dir.mkdir(parents=True, exist_ok=True)

    if not fake_path.exists() or not true_path.exists():
        raise FileNotFoundError(
            f"Expected dataset files at {fake_path} and {true_path}."
        )

    # Read both sources and tag ground-truth labels: 0 = Fake, 1 = Real.
    df_fake = pd.read_csv(fake_path, dtype=str, keep_default_na=False)
    df_fake["label"] = 0
    df_true = pd.read_csv(true_path, dtype=str, keep_default_na=False)
    df_true["label"] = 1

    combined = pd.concat([df_fake, df_true], ignore_index=True)

    valid_records = []
    rejected_count = 0

    # Validate records individually so malformed rows are caught and logged cleanly.
    for idx, row in enumerate(combined.to_dict(orient="records")):
        try:
            record = RawNewsRecord(
                title=row.get("title", ""),
                text=row.get("text", ""),
                subject=row.get("subject", "General"),
                date=row.get("date", "Unknown"),
                label=int(row.get("label", -1)),
            )
            valid_records.append(record.model_dump())
        except Exception as exc:
            rejected_count += 1
            if rejected_count <= 5:
                logger.warning("Rejected raw record at row %d: %s", idx, exc)

    validated_df = pd.DataFrame(valid_records)
    tag = version or datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    versioned_path = output_dir / f"raw_news_{tag}.csv"
    latest_path = output_dir / "latest_raw.csv"

    validated_df.to_csv(versioned_path, index=False)
    validated_df.to_csv(latest_path, index=False)

    summary = {
        "total_loaded": int(len(combined)),
        "valid_records": int(len(validated_df)),
        "rejected_records": int(rejected_count),
        "fake_count": int((validated_df["label"] == 0).sum()),
        "true_count": int((validated_df["label"] == 1).sum()),
        "versioned_file": str(versioned_path),
        "latest_file": str(latest_path),
    }
    logger.info("Stage 1 [Gather] complete: %s", summary)
    return validated_df, summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    _, stats = gather_data()
    print("Gather summary:", stats)
