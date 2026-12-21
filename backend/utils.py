"""Shared text-cleaning helpers used across pipeline stages and inference."""

import re
import string

# Precompiled patterns avoid catastrophic regex backtracking and speed up batch cleaning.
_RE_DATELINE = re.compile(
    r"^\s*(?:[A-Za-z.,/-]+(?:\s+[A-Za-z.,/-]+){0,6}\s*)?\((?:reuters|ap|afp)\)\s*[-—:]?\s*",
    re.IGNORECASE,
)
_RE_BRACKET = re.compile(r"\[[^\]]*\]")
_RE_URL = re.compile(r"https?://\S+|www\.\S+")
_RE_HTML = re.compile(r"<[^>]+>")
_RE_LEAKAGE_TAGS = re.compile(
    r"\b(?:"
    r"reuters|getty\s+images?|getty|featured\s+image|21st\s+century\s+wire|"
    r"read\s+more|bit\s+ly|pic\s+twitter|flickr?|screenshot|shutterstock|wireimage"
    r")\b"
)
_RE_PUNCT = re.compile(rf"[{re.escape(string.punctuation)}]")
_RE_DIGIT_WORD = re.compile(r"\w*\d\w*")
_RE_WHITESPACE = re.compile(r"\s+")


def wordopt(text: str) -> str:
    """
    Normalize raw news text for TF-IDF vectorization while stripping dataset-specific
    publisher datelines and image-credit boilerplate so models learn content and tone
    rather than wire-service tags.
    """
    cleaned = _RE_DATELINE.sub(" ", str(text)).lower()
    cleaned = _RE_BRACKET.sub(" ", cleaned)
    cleaned = _RE_URL.sub(" ", cleaned)
    cleaned = _RE_HTML.sub(" ", cleaned)
    cleaned = _RE_LEAKAGE_TAGS.sub(" ", cleaned)
    cleaned = _RE_PUNCT.sub(" ", cleaned)
    cleaned = cleaned.replace("\n", " ")
    cleaned = _RE_DIGIT_WORD.sub(" ", cleaned)
    cleaned = _RE_WHITESPACE.sub(" ", cleaned).strip()
    return cleaned
