"""
Stage 3: Feature Engineering
----------------------------
Extracts stylistic, lexical, and structural features alongside cleaned text, then
combines four scikit-learn transformations inside a single ColumnTransformer:
  1. TfidfVectorizer (text n-grams)
  2. StandardScaler (stylistic text metrics)
  3. MinMaxScaler (punctuation/sentence counts)
  4. OneHotEncoder (length tier & tone bucket categories)

Transformers are fitted strictly on the training split and saved via joblib so
inference applies the exact same feature space without data leakage.
"""

import logging
from pathlib import Path
from typing import Iterable, List, Optional, Tuple, Dict, Any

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
    "char_count",
    "word_count",
    "title_word_count",
    "avg_word_len",
    "exclamation_count",
    "uppercase_ratio",
]
LEXICAL_COLS = ["question_count", "digit_count", "sentence_count"]
CATEGORICAL_COLS = ["length_tier", "tone_bucket"]


def build_feature_dataframe(texts: Iterable[str], titles: Optional[Iterable[str]] = None) -> pd.DataFrame:
    """
    Compute engineered numeric, categorical, and cleaned-text columns for either
    batch training or single-claim inference.
    """
    text_list = [str(t or "") for t in texts]
    title_list = [str(t or "") for t in titles] if titles is not None else [""] * len(text_list)

    rows: List[Dict[str, Any]] = []
    for raw_text, raw_title in zip(text_list, title_list):
        clean_text = wordopt(raw_text)
        tokens = clean_text.split()
        word_count = len(tokens)
        char_count = len(raw_text)
        title_word_count = len(raw_title.split())
        avg_word_len = float(np.mean([len(tok) for tok in tokens])) if tokens else 0.0
        exclamation_count = raw_text.count("!") + raw_title.count("!")
        question_count = raw_text.count("?") + raw_title.count("?")
        digit_count = sum(ch.isdigit() for ch in raw_text)
        sentence_count = max(1, raw_text.count(".") + raw_text.count("!") + raw_text.count("?"))
        upper_chars = sum(ch.isupper() for ch in raw_text)
        uppercase_ratio = upper_chars / max(1, char_count)

        if word_count < 100:
            length_tier = "short"
        elif word_count <= 350:
            length_tier = "medium"
        else:
            length_tier = "long"

        # Flag emphatic/clickbait phrasing without leaking dataset source tags.
        tone_bucket = "emphatic" if (exclamation_count >= 2 or uppercase_ratio > 0.12) else "neutral"

        rows.append(
            {
                "clean_text": clean_text,
                "char_count": char_count,
                "word_count": word_count,
                "title_word_count": title_word_count,
                "avg_word_len": avg_word_len,
                "exclamation_count": exclamation_count,
                "uppercase_ratio": uppercase_ratio,
                "question_count": question_count,
                "digit_count": digit_count,
                "sentence_count": sentence_count,
                "length_tier": length_tier,
                "tone_bucket": tone_bucket,
            }
        )

    return pd.DataFrame(rows)


def create_feature_transformer() -> ColumnTransformer:
    """Build the multi-branch ColumnTransformer combining text, numeric, and categorical transforms."""
    return ColumnTransformer(
        transformers=[
            (
                "tfidf",
                TfidfVectorizer(max_features=12000, ngram_range=(1, 2), sublinear_tf=True),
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


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    engineer_features()
