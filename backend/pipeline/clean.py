"""
Stage 2: Data Cleaning
----------------------
Cleans the gathered news dataset by:
1. Dropping rows missing body text and imputing missing title/subject/date metadata.
2. Removing duplicate news articles based on normalized text.
3. Detecting and removing length outliers using the Interquartile Range (IQR) rule.
4. Normalizing text and structural fields, then logging a before/after summary.
"""

import logging
from pathlib import Path
from typing import Optional, Tuple, Dict, Any

import pandas as pd

from config import DATA_DIR
from utils import wordopt

logger = logging.getLogger(__name__)


def clean_data(
    raw_df: Optional[pd.DataFrame] = None,
    output_path: Optional[Path] = None,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Run missing-value handling, deduplication, IQR outlier filtering, and normalization.
    Returns the cleaned DataFrame and a before/after audit summary.
    """
    if raw_df is None:
        raw_file = DATA_DIR / "raw" / "latest_raw.csv"
        if not raw_file.exists():
            raise FileNotFoundError(
                f"Raw dataset not found at {raw_file}. Run gather.py first."
            )
        df = pd.read_csv(raw_file)
    else:
        df = raw_df.copy()

    initial_rows = len(df)
    initial_nulls = int(df.isna().sum().sum())

    # Preserve raw text/title copies for stylistic feature extraction in Stage 3.
    df["text"] = df["text"].replace(r"^\s*$", pd.NA, regex=True)
    before_missing = len(df)
    # Body text cannot be meaningfully imputed for fact classification, so drop empty texts.
    df = df.dropna(subset=["text"]).copy()
    dropped_missing_text = before_missing - len(df)

    # Metadata columns can safely be imputed with neutral defaults rather than losing articles.
    df["title"] = df["title"].fillna("Untitled").astype(str).str.strip().replace("", "Untitled")
    df["subject"] = df["subject"].fillna("General").astype(str).str.strip().replace("", "General")
    df["date"] = df["date"].fillna("Unknown").astype(str).str.strip().replace("", "Unknown")
    df["label"] = df["label"].astype(int)

    # Normalize text for modeling while retaining raw_text/raw_title for structural cues.
    df["raw_text"] = df["text"].astype(str)
    df["raw_title"] = df["title"].astype(str)
    df["clean_text"] = df["raw_text"].apply(wordopt)

    # Drop records whose normalized text became empty (e.g. URL-only or punctuation-only).
    before_empty_clean = len(df)
    df = df[df["clean_text"].str.len() > 0].copy()
    dropped_empty_clean = before_empty_clean - len(df)

    # Remove duplicate articles so identical reprints do not leak across train/test splits.
    before_dedup = len(df)
    df = df.drop_duplicates(subset=["clean_text"]).reset_index(drop=True)
    duplicates_removed = before_dedup - len(df)

    # Outlier detection on article word count via IQR (using 3*IQR upper fence to keep long reports).
    df["word_count"] = df["clean_text"].str.split().str.len()
    q1 = df["word_count"].quantile(0.25)
    q3 = df["word_count"].quantile(0.75)
    iqr = q3 - q1
    lower_bound = max(5, q1 - 1.5 * iqr)  # Minimum 5 words filters empty/stub noise.
    upper_bound = q3 + 3.0 * iqr

    before_outliers = len(df)
    df = df[(df["word_count"] >= lower_bound) & (df["word_count"] <= upper_bound)].reset_index(drop=True)
    outliers_removed = before_outliers - len(df)

    # Shuffle deterministically so class order from CSV concatenation is mixed.
    df = df.sample(frac=1.0, random_state=42).reset_index(drop=True)

    processed_dir = DATA_DIR / "processed"
    processed_dir.mkdir(parents=True, exist_ok=True)
    target_path = output_path or (processed_dir / "cleaned_news.csv")
    df.to_csv(target_path, index=False)

    summary = {
        "rows_before": int(initial_rows),
        "initial_null_cells": int(initial_nulls),
        "dropped_missing_text": int(dropped_missing_text),
        "dropped_empty_after_normalization": int(dropped_empty_clean),
        "duplicates_removed": int(duplicates_removed),
        "outliers_removed": int(outliers_removed),
        "iqr_word_bounds": [round(float(lower_bound), 2), round(float(upper_bound), 2)],
        "rows_after": int(len(df)),
        "nulls_after": int(df.isna().sum().sum()),
        "processed_file": str(target_path),
    }

    logger.info("Stage 2 [Clean] before/after summary: %s", summary)
    print(
        f"[Clean Summary] Before: {summary['rows_before']} rows ({summary['initial_null_cells']} nulls) -> "
        f"After: {summary['rows_after']} rows ({summary['nulls_after']} nulls) | "
        f"Duplicates removed: {summary['duplicates_removed']}, Outliers removed: {summary['outliers_removed']}"
    )
    return df, summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    clean_data()
