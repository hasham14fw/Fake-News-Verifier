"""
Stage 3: Feature Engineering
----------------------------
Extracts length-invariant stylistic, lexical, and attribution features alongside
leakage-free cleaned text, then combines four scikit-learn transformations inside
a single ColumnTransformer:
  1. TfidfVectorizer (text n-grams)
  2. StandardScaler (length-invariant stylistic ratios)
  3. MinMaxScaler (punctuation/digit density rates)
  4. OneHotEncoder (tone & attribution buckets)

Transformers are fitted strictly on the training split and saved via joblib so
inference applies the exact same feature space without data leakage.
"""

import logging
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler, OneHotEncoder, StandardScaler

from config import ARTIFACTS_DIR, DATA_DIR
from utils import wordopt

logger = logging.getLogger(__name__)

STYLISTIC_COLS = [
    "avg_word_len",
    "avg_sentence_len",
    "uppercase_ratio",
    "quote_ratio",
]
LEXICAL_COLS = ["exclamation_rate", "question_rate", "digit_ratio"]
CATEGORICAL_COLS = ["tone_bucket", "attribution_bucket"]

_RE_ATTRIBUTION = re.compile(
    r"\b(said|according to|reported|spokesman|spokeswoman|spokesperson|"
    r"officials?|statement|ministry|minister|court|police|confirmed)\b",
    re.IGNORECASE,
)


def build_feature_dataframe(texts: Iterable[str], titles: Optional[Iterable[str]] = None) -> pd.DataFrame:
    """
    Compute engineered numeric, categorical, and cleaned-text columns for either
    batch training or single-claim inference without penalizing short claims or empty titles.
    """
    text_list = [str(t or "") for t in texts]
    title_list = [str(t or "") for t in titles] if titles is not None else [""] * len(text_list)

    rows: List[Dict[str, Any]] = []
    for raw_text, raw_title in zip(text_list, title_list):
        clean_title_raw = "" if raw_title.strip().lower() in {"", "untitled"} else raw_title.strip()
        combined_raw = f"{clean_title_raw}. {raw_text}".strip() if clean_title_raw else raw_text

        clean_text = wordopt(combined_raw)
        tokens = clean_text.split()
        word_count = max(1, len(tokens))
        char_count = max(1, len(combined_raw))
        avg_word_len = sum(len(tok) for tok in tokens) / word_count

        exclamation_count = combined_raw.count("!")
        question_count = combined_raw.count("?")
        digit_count = sum(ch.isdigit() for ch in combined_raw)
        upper_chars = sum(ch.isupper() for ch in combined_raw)
        quote_count = combined_raw.count('"') + combined_raw.count("“") + combined_raw.count("”")
        sentence_count = max(
            1,
            combined_raw.count(".") + exclamation_count + question_count,
        )

        uppercase_ratio = upper_chars / char_count
        avg_sentence_len = word_count / sentence_count
        exclamation_rate = exclamation_count / word_count
        question_rate = question_count / word_count
        digit_ratio = digit_count / char_count
        quote_ratio = quote_count / word_count

        # Flag emphatic/clickbait phrasing without leaking dataset source tags.
        tone_bucket = "emphatic" if (exclamation_count >= 2 or uppercase_ratio > 0.12) else "neutral"
        has_attribution = bool(quote_count >= 2 or _RE_ATTRIBUTION.search(combined_raw))
        attribution_bucket = "attributed" if has_attribution else "unattributed"

        rows.append(
            {
                "clean_text": clean_text,
                "avg_word_len": float(avg_word_len),
                "avg_sentence_len": float(avg_sentence_len),
                "uppercase_ratio": float(uppercase_ratio),
                "quote_ratio": float(quote_ratio),
                "exclamation_rate": float(exclamation_rate),
                "question_rate": float(question_rate),
                "digit_ratio": float(digit_ratio),
                "tone_bucket": tone_bucket,
                "attribution_bucket": attribution_bucket,
            }
        )

    return pd.DataFrame(rows)


def create_feature_transformer() -> ColumnTransformer:
    """Build the multi-branch ColumnTransformer combining text, numeric, and categorical transforms."""
    return ColumnTransformer(
        transformers=[
            (
                "tfidf",
                TfidfVectorizer(max_features=12000, ngram_range=(1, 2), sublinear_tf=True, min_df=3),
                "clean_text",
            ),
            ("stylistic_std", StandardScaler(), STYLISTIC_COLS),
            ("lexical_minmax", MinMaxScaler(), LEXICAL_COLS),
            ("cat_ohe", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL_COLS),
        ],
        remainder="drop",
    )


def engineer_features(
    cleaned_df: Optional[pd.DataFrame] = None,
    test_size: float = 0.20,
    artifact_path: Optional[Path] = None,
) -> Tuple[Any, Any, pd.Series, pd.Series, ColumnTransformer, Dict[str, Any]]:
    """
    Split cleaned data into 80/20 stratified train/test sets, fit the feature pipeline
    exclusively on training data, transform both splits, and save the pipeline via joblib.
    """
    if cleaned_df is None:
        cleaned_file = DATA_DIR / "processed" / "cleaned_news.csv"
        if not cleaned_file.exists():
            raise FileNotFoundError(
                f"Cleaned dataset not found at {cleaned_file}. Run clean.py first."
            )
        df = pd.read_csv(cleaned_file)
    else:
        df = cleaned_df.copy()

    raw_texts = df["raw_text"].fillna(df["clean_text"]).astype(str)
    raw_titles = df["raw_title"].fillna("").astype(str) if "raw_title" in df.columns else [""] * len(df)
    features_df = build_feature_dataframe(raw_texts, raw_titles)
    labels = df["label"].astype(int)

    # Stratified 80/20 split ensures both classes keep identical proportions in train & test.
    X_train_df, X_test_df, y_train, y_test = train_test_split(
        features_df,
        labels,
        test_size=test_size,
        random_state=42,
        stratify=labels,
    )

    transformer = create_feature_transformer()
    X_train = transformer.fit_transform(X_train_df)
    X_test = transformer.transform(X_test_df)

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    target_path = artifact_path or (ARTIFACTS_DIR / "feature_pipeline.joblib")
    joblib.dump(transformer, target_path)

    summary = {
        "train_rows": int(len(X_train_df)),
        "test_rows": int(len(X_test_df)),
        "feature_dimensions": int(X_train.shape[1]),
        "transformations": ["TfidfVectorizer", "StandardScaler", "MinMaxScaler", "OneHotEncoder"],
        "pipeline_artifact": str(target_path),
    }
    logger.info("Stage 3 [Features] complete: %s", summary)
    return X_train, X_test, y_train, y_test, transformer, summary


def transform_single_claim(transformer: ColumnTransformer, text: str, title: str = ""):
    """Apply the fitted training pipeline to a single incoming news claim."""
    single_df = build_feature_dataframe([text], [title])
    return transformer.transform(single_df)


def inspect_claim_coverage(transformer: ColumnTransformer, text: str, title: str = "") -> Dict[str, Any]:
    """
    Measure input word count and TF-IDF vocabulary coverage so inference can damp
    overconfident ML predictions on short headlines or out-of-distribution claims.
    """
    single_df = build_feature_dataframe([text], [title])
    clean_text = str(single_df.loc[0, "clean_text"])
    word_count = len(clean_text.split())

    matched_tfidf_terms = 0
    try:
        tfidf = transformer.named_transformers_.get("tfidf")
        if tfidf is not None:
            vec = tfidf.transform([clean_text])
            matched_tfidf_terms = int(vec.nnz)
    except Exception:
        matched_tfidf_terms = min(word_count, 5)

    # Full confidence only when claim resembles article length and covers known vocabulary.
    length_score = min(1.0, word_count / 35.0)
    vocab_score = min(1.0, matched_tfidf_terms / 10.0)
    ml_reliability = max(0.15, min(1.0, 0.45 * length_score + 0.55 * vocab_score))

    return {
        "word_count": word_count,
        "matched_tfidf_terms": matched_tfidf_terms,
        "ml_reliability": round(float(ml_reliability), 4),
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    engineer_features()
