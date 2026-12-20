"""Shared text-cleaning helpers used across pipeline stages and inference."""

import re
import string


def wordopt(text: str) -> str:
    """
    Normalize raw news text for TF-IDF vectorization.
    Removes URLs, HTML tags, bracketed notes, punctuation, digits, and extra spaces.
    """
    cleaned = str(text).lower()
    cleaned = re.sub(r"\[.*?\]", " ", cleaned)
    cleaned = re.sub(r"https?://\S+|www\.\S+", " ", cleaned)
    cleaned = re.sub(r"<.*?>+", " ", cleaned)
    cleaned = re.sub(rf"[{re.escape(string.punctuation)}]", " ", cleaned)
    cleaned = re.sub(r"\n", " ", cleaned)
    cleaned = re.sub(r"\w*\d\w*", " ", cleaned)
    # Collapse repeated whitespace so token counts stay consistent.
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned
