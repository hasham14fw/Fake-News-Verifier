"""Online fact-checking and context-matching engine against trusted news, fact-checkers, and reference sources."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import html
import json
import logging
import re
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple
import urllib.parse
import xml.etree.ElementTree as ET

import requests

from config import get_settings

logger = logging.getLogger(__name__)

# Synonym/concept expansion so context matching handles tense and phrasing variants.
CONCEPT_GROUPS: List[Set[str]] = [
    {"die", "dies", "died", "dead", "death", "demise", "passed", "passing", "obituary", "funeral", "fatal"},
    {"kill", "killed", "kills", "killing", "assassinate", "assassinated", "murder", "murdered"},
    {"arrest", "arrested", "arrests", "detain", "detained", "jailed", "custody", "indicted"},
    {"resign", "resigned", "resigns", "stepped", "stepdown", "ousted", "impeached"},
    {"win", "wins", "won", "victory", "elected", "reelected", "re-elected"},
    {"cure", "cures", "cured", "treat", "treats", "treatment", "heal", "heals", "prevent", "prevents"},
    {"admit", "admits", "admitted", "confirm", "confirms", "confirmed", "acknowledge", "acknowledged"},
    {"flat", "disc", "planar"},
    {"announce", "announced", "announces", "unveil", "unveiled", "publish", "published", "release", "released"},
    {"land", "landed", "lands", "landing", "touchdown"},
    {"boil", "boils", "boiled", "boiling"},
    {"buy", "bought", "buys", "acquire", "acquired", "acquisition", "purchased"},
    {"become", "became", "becomes", "elected", "inaugurated", "sworn"},
    {"alive", "living", "survived", "survives"},
]

_WORD_TO_CONCEPT: Dict[str, Set[str]] = {}
for _group in CONCEPT_GROUPS:
    for _tok in _group:
        _WORD_TO_CONCEPT[_tok] = _group

STOPWORDS: Set[str] = {
    "the", "and", "for", "that", "this", "with", "from", "where", "when", "what",
    "which", "while", "about", "today", "yesterday", "tomorrow", "reported", "reports",
    "announced", "breaking", "news", "update", "latest", "just", "says", "said",
    "according", "after", "before", "into", "over", "under", "been", "have", "has",
    "had", "was", "were", "are", "is", "be", "being", "will", "would", "could",
    "should", "can", "may", "might", "their", "they", "them", "his", "her", "its",
    "our", "your", "you", "who", "whom", "whose", "not", "former", "ex", "new",
    "very", "more", "most", "some", "many", "such", "than", "then", "also",
}

DEATH_TERMS: Set[str] = {"die", "dies", "died", "dead", "death", "demise", "passed", "passing"}
ALIVE_TERMS: Set[str] = {"alive", "living", "survived", "survives"}

# Patterns indicating a death/tragedy article refers to a relative, third party, or non-death threat.
_RE_RELATIONAL_DEATH = re.compile(
    r"\b(?:wife|husband|mother|mom|mama|father|dad|son|daughter|brother|sister|uncle|aunt|"
    r"grandfather|grandmother|grandma|grandpa|cousin|nephew|niece|spouse|widow|begum|"
    r"emir|king|queen|friend|aide|ally|leader)(?:'s|’s)?\s+(?:[A-Za-z.,'-]+\s+){0,5}"
    r"(?:death|demise|passing|funeral|dies|died|is dead|dead|passed away|passes away)\b"
    r"|\b(?:wife|husband|mother|mom|mama|father|dad|son|daughter|brother|sister|uncle|aunt|begum)\s+of\b"
    r"[^.;]{0,70}\b(?:death|demise|passing|funeral|dies|died|is dead|dead|passed away|passes away)\b"
    r"|\b(?:condole|condolence|condolences|mourn|mourns|mourned|parole after|death penalty|"
    r"death threat|death threats|death row|near[- ]death|sentenced to death|threatened with death)\b",
    re.IGNORECASE,
)

_RE_POSSESSIVE_DEATH = re.compile(
    r"\b([a-z]{3,})(?:'s|’s)\s+(?:death|demise|passing|funeral)\b",
    re.IGNORECASE,
)

_RE_COPULA_OR_VERB = re.compile(
    r"\b(?:is|are|was|were|has|have|had|died|dies|dead|passed|arrested|detained|"
    r"won|wins|resigned|became|admitted|bought|cures|cured|alive)\b",
    re.IGNORECASE,
)

# Patterns indicating an article debunks, denies, or refutes the claim.
_RE_REFUTATION = re.compile(
    r"\b(?:fact[- ]?check|debunked|debunk|false claim|fake news|hoax|rumor|rumour|baseless|"
    r"unfounded|misleading|fabricated|satire|not true|isn't true|is not true|"
    r"did not die|didn't die|has not died|not dead|is alive|alive and well|"
    r"didn't admit|did not admit|never admitted|isn't flat|is not flat|"
    r"does not cure|doesn't cure|no evidence|dismissed reports?|denies|denied|refutes|refuted)\b"
    r"|(?:^|[.!?]\s*)no,\s+[a-z0-9]",
    re.IGNORECASE,
)

_RE_LIVING_ACTIONS = re.compile(
    r"\b(?:condole|condoles|reaches|arrives|arrived|meets|met|addresses|addressed|"
    r"speaks|spoke|attends|attended|chairs|chaired|hosts|hosted|visits|visited|"
    r"returns|returned|inaugurates|congratulates|urges|warns|says|tells)\b",
    re.IGNORECASE,
)

_RE_HTML_TAGS = re.compile(r"<[^>]+>")
_RE_WS = re.compile(r"\s+")
_RE_YEAR = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")


_RE_CURLY_APOSTROPHE = re.compile(r"[’‘`]")
_RE_CURLY_QUOTE = re.compile(r"[“”]")
_ROMAN_NUMERALS = {"i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii"}


def _normalize_quotes(text: str) -> str:
    text = _RE_CURLY_APOSTROPHE.sub("'", text or "")
    return _RE_CURLY_QUOTE.sub('"', text)


def _clean_snippet(raw_html: str) -> str:
    text = html.unescape(raw_html or "")
    text = _RE_HTML_TAGS.sub(" ", text)
    return _RE_WS.sub(" ", _normalize_quotes(text)).strip()


def _strip_google_title_suffix(title: str, source_name: str) -> str:
    cleaned = (title or "").strip()
    if source_name and cleaned.endswith(f" - {source_name}"):
        cleaned = cleaned[: -len(f" - {source_name}")].strip()
    return cleaned


def _parse_article_year(date_str: str) -> Optional[int]:
    match = _RE_YEAR.search(date_str or "")
    return int(match.group(1)) if match else None


class NewsVerifier:
    """Queries live news + reference feeds and verifies context, entity alignment, and stance."""

    REQUEST_HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    WIKI_HEADERS = {
        "User-Agent": "SmartVerifier/2.0 (Educational Fact-Check Project; python-requests)"
    }

    def __init__(self, enable_llm_context: bool = True, enable_cache: bool = True, cache_ttl_seconds: int = 600) -> None:
        settings = get_settings()
        self.gemini_model = settings.gemini_model
        self.enable_cache = enable_cache
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        self._cache_lock = threading.Lock()
        api_key = (settings.gemini_api_key or "").strip()
        self._has_valid_gemini = bool(
            enable_llm_context
            and api_key
            and api_key != "your-gemini-api-key"
        )
        self._gemini_client = None
        if self._has_valid_gemini:
            try:
                from google import genai

                self._gemini_client = genai.Client(api_key=api_key)
            except Exception as exc:
                logger.warning("Could not initialize Gemini context client: %s", exc)
                self._gemini_client = None

        # Trusted international news, regional outlets, scientific journals, fact-checkers, and official domains.
        self.target_domains = [
            "bbc.com", "bbc.co.uk", "reuters.com", "apnews.com", "afp.com",
            "aljazeera.com", "cnn.com", "cnbc.com", "nbcnews.com", "cbsnews.com",
            "abcnews.go.com", "sky.com", "news.sky.com", "dw.com", "france24.com",
            "euronews.com", "cbc.ca", "theglobeandmail.com", "theguardian.com",
            "independent.co.uk", "telegraph.co.uk", "npr.org", "pbs.org",
            "nytimes.com", "washingtonpost.com", "wsj.com", "bloomberg.com",
            "ft.com", "economist.com", "forbes.com", "time.com", "usatoday.com",
            "politico.com", "axios.com", "who.int", "un.org", "unicef.org",
            "unesco.org", "worldbank.org", "imf.org", "nature.com", "science.org",
            "thelancet.com", "nejm.org", "sciencedirect.com", "ieee.org",
            "cdc.gov", "nih.gov", "fda.gov", "nasa.gov", "state.gov",
            "whitehouse.gov", "gov.uk", "gov.pk", "gov.au", "canada.ca", "europa.eu",
            "dawn.com", "tribune.com.pk", "geo.tv", "arynews.tv", "thenews.com.pk",
            "samaa.tv", "dunyanews.tv", "app.com.pk", "radio.gov.pk",
            "abc.net.au", "sbs.com.au", "aap.com.au",
            "factcheck.org", "snopes.com", "politifact.com", "fullfact.org",
            "leadstories.com", "en.wikipedia.org",
        ]
        self.factcheck_domains = {
            "factcheck.org", "snopes.com", "politifact.com", "fullfact.org",
            "aap.com.au", "leadstories.com",
        }
        self.trusted_names = {
            "bbc", "bbc news", "reuters", "associated press", "ap", "ap news",
            "afp", "agence france-presse", "al jazeera", "al jazeera english",
            "cnn", "cnbc", "nbc news", "cbs news", "abc news", "sky news",
            "dw", "dw.com", "deutsche welle", "france 24", "euronews",
            "cbc", "cbc news", "the globe and mail", "the guardian",
            "the independent", "the telegraph", "npr", "pbs", "pbs newshour",
            "the new york times", "new york times", "the washington post",
            "washington post", "the wall street journal", "wall street journal",
            "bloomberg", "financial times", "the economist", "forbes", "time",
            "usa today", "politico", "axios", "world health organization", "who",
            "united nations", "un news", "unicef", "unesco", "world bank", "imf",
            "nature", "science", "the lancet", "new england journal of medicine",
            "cdc", "nih", "fda", "nasa", "nasa (.gov)", "dawn",
            "the express tribune", "express tribune", "geo news", "geo.tv",
            "ary news", "the news international", "samaa tv", "dunya news",
            "associated press of pakistan", "radio pakistan", "sbs news",
            "gov.uk", "u.s. department of state", "factcheck.org", "snopes",
            "politifact", "full fact", "aap", "www.aap.com.au", "lead stories",
            "wikipedia",
        }

    def _is_trusted_source(self, url: str, source_name: str) -> bool:
        """Return True if the URL/source belongs to a trusted news outlet, fact-checker, or official domain."""
        url_lower = (url or "").lower().strip()
        name_lower = (source_name or "").lower().strip()

        if not url_lower and not name_lower:
            return False

        if re.search(r"https?://([^/]+\.)?(gov|mil|edu|int)(\.[a-z]{2})?(/|$)", url_lower):
            return True
        if ".gov" in url_lower and any(
            tld in url_lower for tld in [".gov/", ".gov.uk", ".gov.pk", ".gov.au", ".gov.ca", ".gov.in"]
        ):
            return True

        domain_match = any(domain in url_lower for domain in self.target_domains)
        name_match = name_lower in self.trusted_names or any(
            trusted in name_lower
            for trusted in (
                "bbc", "reuters", "associated press", "al jazeera", "gov.uk", "gov.pk",
                "the guardian", "new york times", "washington post", "bloomberg",
                "dawn", "geo news", "factcheck", "snopes", "politifact", "nasa",
            )
        )
        return domain_match or name_match

    def _extract_claim_profile(self, text: str, title: str = "") -> Dict[str, Any]:
        """Decompose the user's claim into named entities, predicate tokens, years, and claim type."""
        combined = f"{title.strip()} {text.strip()}".strip() if title.strip() else text.strip()
        clean = re.sub(r"[^\w\s'-]", " ", combined)
        raw_tokens = [tok for tok in clean.split() if tok]

        # Extract proper-noun entity phrases. Avoid treating ordinary sentence-initial nouns as standalone person entities.
        entities: List[str] = []
        current_phrase: List[str] = []
        predicate_break_words = {
            "died", "dies", "dead", "arrested", "wins", "won", "admitted",
            "confirmed", "breaking", "cures", "cured", "is", "are", "was", "were",
        }
        for idx, tok in enumerate(raw_tokens):
            lower = tok.lower()
            is_acronym = tok.isupper() and len(tok) >= 2
            is_cap = (tok[0].isupper() and (idx > 0 or is_acronym)) or is_acronym
            # Allow starting a multi-word proper phrase at idx == 0 if followed by another capitalized word.
            if idx == 0 and tok[0].isupper() and len(raw_tokens) > 1 and raw_tokens[1][0].isupper() and lower not in STOPWORDS:
                is_cap = True
            if is_cap and (lower not in STOPWORDS or (idx > 0 and current_phrase)) and lower not in predicate_break_words:
                current_phrase.append(tok)
            else:
                if len(current_phrase) >= 2:
                    entities.append(" ".join(current_phrase).lower())
                elif len(current_phrase) == 1 and (
                    current_phrase[0].isupper() or len(current_phrase[0]) > 3
                ) and current_phrase[0].lower() not in STOPWORDS:
                    entities.append(current_phrase[0].lower())
                current_phrase = []
        if len(current_phrase) >= 2:
            entities.append(" ".join(current_phrase).lower())
        elif len(current_phrase) == 1 and (
            current_phrase[0].isupper() or len(current_phrase[0]) > 3
        ) and current_phrase[0].lower() not in STOPWORDS:
            entities.append(current_phrase[0].lower())

        # Deduplicate preserving order; prefer multi-word named entities first.
        seen_ent: Set[str] = set()
        unique_entities: List[str] = []
        for ent in entities:
            if ent not in seen_ent and len(ent) > 2:
                seen_ent.add(ent)
                unique_entities.append(ent)

        # Fallback for lowercase inputs (e.g. "nawaz sharif is dead", "imran khan died"):
        # infer the subject phrase preceding the main verb/copula so Wikipedia & subject matching still work.
        all_content = [
            tok.lower()
            for tok in raw_tokens
            if len(tok) > 2 and tok.lower() not in STOPWORDS
        ]
        claim_is_death = any(w in DEATH_TERMS for w in all_content)
        claim_has_negation = bool(re.search(r"\b(?:not|never|didn't|did not|isn't|is not|no)\b", combined, re.I))
        claim_is_alive = any(w in ALIVE_TERMS for w in all_content) and not claim_has_negation

        if not unique_entities:
            verb_match = _RE_COPULA_OR_VERB.search(combined)
            if verb_match and verb_match.start() > 0:
                subj_tokens = [
                    tok.lower()
                    for tok in re.findall(r"[A-Za-z'-]+", combined[: verb_match.start()])
                    if tok.lower() not in STOPWORDS and len(tok) > 2
                ]
                if len(subj_tokens) >= 2 or ((claim_is_death or claim_is_alive) and len(subj_tokens) >= 1):
                    unique_entities.append(" ".join(subj_tokens[:4]))

        unique_entities.sort(key=lambda e: (len(e.split()) == 1, -len(e)))

        # Predicate/content tokens excluding entity tokens when we have predicates.
        entity_word_set = {w for ent in unique_entities for w in ent.split()}
        predicates = [w for w in all_content if w not in entity_word_set]
        if not predicates:
            predicates = all_content

        claim_years = [int(y) for y in _RE_YEAR.findall(combined)]

        return {
            "combined": combined,
            "entities": unique_entities,
            "predicates": predicates,
            "all_content": all_content,
            "claim_years": claim_years,
            "claim_is_death": claim_is_death,
            "claim_is_alive": claim_is_alive,
            "claim_has_negation": claim_has_negation,
        }

    def _extract_keywords(self, text: str, title: str = "") -> str:
        """Build a concise primary search query preserving quotes and key entities/actions."""
        combined = f"{title.strip()} {text.strip()}".strip() if title.strip() else text.strip()
        quoted = re.findall(r'"([^"]*)"', combined)
        if quoted:
            longest_quote = max(quoted, key=len)
            clean = combined.replace('"', "").replace("'", "")
            context = [w for w in clean.split() if w and w[0].isupper() and w not in longest_quote]
            return f'"{longest_quote}" {" ".join(context[:2])}'.strip()

        clean = re.sub(r"[^\w\s-]", " ", combined)
        keywords = [
            word
            for word in clean.split()
            if word and word.lower() not in STOPWORDS and (word[0].isupper() or len(word) > 3)
        ]
        if not keywords:
            keywords = clean.split()
        # Preserve order without duplicates
        dedup: List[str] = []
        seen: Set[str] = set()
        for w in keywords:
            wl = w.lower()
            if wl not in seen:
                seen.add(wl)
                dedup.append(w)
        return " ".join(dedup[:8])

    def _fetch_google_news_rss(self, query: str) -> List[Dict[str, Any]]:
        """Fetch live news items from Google News RSS (preserving exact publisher domain in <source url>)."""
        try:
            encoded = urllib.parse.quote(query)
            rss_url = f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"
            resp = requests.get(rss_url, headers=self.REQUEST_HEADERS, timeout=7)
            if resp.status_code != 200:
                return []

            root = ET.fromstring(resp.text)
            articles: List[Dict[str, Any]] = []
            for item in root.findall(".//item")[:10]:
                source_el = item.find("source")
                source_name = source_el.text.strip() if source_el is not None and source_el.text else "Unknown"
                source_url = source_el.attrib.get("url", "") if source_el is not None else ""
                article_link = (item.findtext("link") or source_url).strip()
                raw_title = (item.findtext("title") or "").strip()
                clean_title = _strip_google_title_suffix(raw_title, source_name)
                snippet = _clean_snippet(item.findtext("description") or "")
                # Google RSS description often just repeats the title + source; keep only extra info.
                if clean_title.lower() in snippet.lower() and len(snippet) < len(clean_title) + len(source_name) + 15:
                    snippet = ""
                articles.append(
                    {
                        "source": source_name,
                        "source_url": source_url,
                        "title": clean_title or raw_title,
                        "snippet": snippet,
                        "url": article_link,
                        "date": (item.findtext("pubDate") or "Recent").strip(),
                    }
                )
            return articles
        except Exception:
            return []

    def _fetch_bing_news_rss(self, query: str) -> List[Dict[str, Any]]:
        """Fetch live news items and descriptions via Bing News RSS."""
        try:
            encoded = urllib.parse.quote(query)
            rss_url = f"https://www.bing.com/news/search?q={encoded}&format=rss"
            resp = requests.get(rss_url, headers=self.REQUEST_HEADERS, timeout=7)
            if resp.status_code != 200:
                return []

            root = ET.fromstring(resp.text)
            articles: List[Dict[str, Any]] = []
            ns = {"News": "http://www.bing.com/schema/news"}
            for item in root.findall(".//item")[:10]:
                link = (item.findtext("link") or "").strip()
                parsed = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
                real_url = parsed.get("url", [link])[0]
                source_name = (
                    item.findtext("News:Source", default="", namespaces=ns)
                    or urllib.parse.urlparse(real_url).netloc
                )
                articles.append(
                    {
                        "source": source_name.strip(),
                        "source_url": real_url,
                        "title": (item.findtext("title") or "").strip(),
                        "snippet": _clean_snippet(item.findtext("description") or ""),
                        "url": real_url,
                        "date": (item.findtext("pubDate") or "Recent").strip(),
                    }
                )
            return articles
        except Exception:
            return []

    def _fetch_ddgs_news(self, query: str) -> List[Dict[str, Any]]:
        """Fallback live news lookup via ddgs when RSS feeds return empty."""
        try:
            try:
                from ddgs import DDGS
            except ImportError:
                from duckduckgo_search import DDGS

            with DDGS() as ddgs:
                results = list(ddgs.news(query, max_results=8))
                return [
                    {
                        "source": r.get("source", "Unknown"),
                        "source_url": r.get("url", ""),
                        "title": r.get("title", ""),
                        "snippet": _clean_snippet(r.get("body", "")),
                        "url": r.get("url", ""),
                        "date": r.get("date", "Recent"),
                    }
                    for r in results
                ]
        except Exception:
            return []

    def _fetch_wikipedia_summary(self, entity: str) -> Optional[Dict[str, Any]]:
        """Fetch biographical/entity lead summary from Wikipedia REST API for factual grounding."""
        if not entity or len(entity.split()) < 2:
            return None
        try:
            slug_parts = []
            for word in entity.split():
                if word.lower() in _ROMAN_NUMERALS:
                    slug_parts.append(word.upper())
                elif word.islower():
                    slug_parts.append(word.capitalize())
                else:
                    slug_parts.append(word)
            title_slug = "_".join(slug_parts)
            url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(title_slug)}"
            resp = None
            for attempt in range(2):
                try:
                    resp = requests.get(url, headers=self.WIKI_HEADERS, timeout=7)
                    if resp.status_code in {429, 500, 502, 503, 504} and attempt == 0:
                        time.sleep(0.5)
                        continue
                    break
                except Exception:
                    if attempt == 0:
                        time.sleep(0.5)
                        continue
                    return None
            if resp is None:
                return None
            if resp.status_code == 404:
                # Try MediaWiki opensearch to resolve alternate titles (e.g., "Begum Kulsoom Nawaz")
                search_url = (
                    f"https://en.wikipedia.org/w/api.php?action=opensearch&search="
                    f"{urllib.parse.quote(' '.join(slug_parts))}&limit=1&format=json"
                )
                sr = requests.get(search_url, headers=self.WIKI_HEADERS, timeout=6)
                if sr.ok:
                    arr = sr.json()
                    if isinstance(arr, list) and len(arr) >= 2 and arr[1]:
                        resolved_slug = arr[1][0].replace(" ", "_")
                        resp = requests.get(
                            f"https://en.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(resolved_slug)}",
                            headers=self.WIKI_HEADERS,
                            timeout=7,
                        )
            if resp.status_code != 200:
                return None
            data = resp.json()
            if data.get("type") == "disambiguation" or not data.get("extract"):
                return None
            return {
                "title": data.get("title", entity),
                "description": data.get("description", ""),
                "extract": _normalize_quotes(data.get("extract", "")[:700]),
                "url": data.get("content_urls", {}).get("desktop", {}).get("page", url),
            }
        except Exception:
            return None

    def _fetch_wikipedia_topic_articles(self, profile: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Query Wikipedia search for timeless scientific/historical claims when news feeds lack coverage."""
        tokens = [t for t in profile["all_content"] if t not in {"degrees", "level", "today", "yesterday"}]
        if not tokens:
            return []
        query_str = " ".join(tokens[:5])
        try:
            url = (
                "https://en.wikipedia.org/w/api.php?action=query&list=search"
                f"&srsearch={urllib.parse.quote(query_str)}&srlimit=2&format=json"
            )
            resp = requests.get(url, headers=self.WIKI_HEADERS, timeout=6)
            if not resp.ok:
                return []
            items = resp.json().get("query", {}).get("search", [])
            results: List[Dict[str, Any]] = []
            for item in items:
                title = item.get("title", "")
                snip = _clean_snippet(item.get("snippet", ""))
                if not title:
                    continue
                page_url = f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}"
                results.append(
                    {
                        "source": "Wikipedia",
                        "source_url": "https://en.wikipedia.org",
                        "title": title,
                        "snippet": snip,
                        "url": page_url,
                        "date": "Reference",
                        "query_kind": "wiki_ref",
                        "is_trusted": True,
                    }
                )
            return results
        except Exception:
            return []

    def _gather_multi_angle_evidence(
        self,
        profile: Dict[str, Any],
        primary_query: str,
    ) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """Run claim, fact-check, and entity queries concurrently and prioritize relevant articles."""
        queries: List[Tuple[str, str]] = [("claim", primary_query)]
        fact_query = f'"{primary_query}" fact check OR hoax OR false OR rumor'
        queries.append(("factcheck", fact_query))

        multi_word_entities = [e for e in profile["entities"] if len(e.split()) >= 2]
        primary_entity = multi_word_entities[0] if multi_word_entities else ""
        if primary_entity and (profile["claim_is_death"] or profile["claim_is_alive"] or len(profile["all_content"]) <= 6):
            queries.append(("entity", primary_entity))

        articles: List[Dict[str, Any]] = []
        wiki_summary: Optional[Dict[str, Any]] = None

        with ThreadPoolExecutor(max_workers=5) as pool:
            gnews_futures = [(kind, pool.submit(self._fetch_google_news_rss, q)) for kind, q in queries]
            bing_future = pool.submit(self._fetch_bing_news_rss, primary_query)
            wiki_future = pool.submit(self._fetch_wikipedia_summary, primary_entity) if primary_entity else None

            for kind, fut in gnews_futures:
                try:
                    for item in fut.result(timeout=9):
                        item["query_kind"] = kind
                        articles.append(item)
                except Exception:
                    pass

            try:
                for item in bing_future.result(timeout=9):
                    item["query_kind"] = "claim"
                    articles.append(item)
            except Exception:
                pass

            if wiki_future is not None:
                try:
                    wiki_summary = wiki_future.result(timeout=10)
                except Exception:
                    wiki_summary = None

        if len(articles) < 3:
            for item in self._fetch_ddgs_news(primary_query):
                item["query_kind"] = "claim"
                articles.append(item)

        # Deduplicate deterministically: kind priority, trusted outlets first, then normalized title.
        kind_rank = {"claim": 0, "factcheck": 1, "entity": 2}
        articles.sort(
            key=lambda a: (
                kind_rank.get(a.get("query_kind", "claim"), 3),
                re.sub(r"\W+", " ", _normalize_quotes(a.get("title") or "").lower()).strip(),
            )
        )

        by_kind_buckets: Dict[str, List[Dict[str, Any]]] = {"claim": [], "factcheck": [], "entity": []}
        seen_titles: Set[str] = set()
        for art in articles:
            clean_t = _normalize_quotes(art.get("title") or "")
            art["title"] = clean_t
            title_norm = re.sub(r"\W+", " ", clean_t.lower()).strip()
            if not title_norm or title_norm in seen_titles:
                continue
            seen_titles.add(title_norm)
            source_name = art.get("source", "Unknown")
            url = art.get("url", "")
            source_url = art.get("source_url", "") or url
            art["is_trusted"] = self._is_trusted_source(source_url, source_name) or self._is_trusted_source(url, source_name)
            bucket = art.get("query_kind", "claim")
            by_kind_buckets.setdefault(bucket, []).append(art)

        # Take up to 7 direct claim results (trusted first), up to 3 fact-check results, and up to 2 entity results.
        prioritized: List[Dict[str, Any]] = []
        prioritized.extend(sorted(by_kind_buckets["claim"], key=lambda a: (not a["is_trusted"], a["title"].lower()))[:7])
        prioritized.extend(sorted(by_kind_buckets["factcheck"], key=lambda a: (not a["is_trusted"], a["title"].lower()))[:3])
        prioritized.extend(sorted(by_kind_buckets["entity"], key=lambda a: (not a["is_trusted"], a["title"].lower()))[:2])
        return prioritized[:12], wiki_summary

    @staticmethod
    def _token_matches_concept(token: str, article_tokens: Set[str]) -> bool:
        if token in article_tokens:
            return True
        group = _WORD_TO_CONCEPT.get(token)
        if group:
            return bool(group & article_tokens)
        return False

    def _check_entity_in_text(self, entity: str, article_text_lower: str) -> float:
        """Score how accurately a named entity appears in article text without confusing relatives."""
        if entity in article_text_lower:
            # Guard against "Maryam Nawaz Sharif" matching when claim is "Nawaz Sharif" alone,
            # unless "nawaz sharif" appears without a preceding first name like Maryam.
            if f"maryam {entity}" in article_text_lower and article_text_lower.count(entity) == article_text_lower.count(f"maryam {entity}"):
                return 0.2
            return 1.0

        parts = [p for p in entity.split() if len(p) > 2]
        if not parts:
            return 0.0
        matched = sum(1 for p in parts if re.search(rf"\b{re.escape(p)}\b", article_text_lower))
        return matched / len(parts)

    def _evaluate_article_deterministic(
        self,
        profile: Dict[str, Any],
        article: Dict[str, Any],
        current_year: int,
        wiki_supports_death: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Score single article context relevance and stance using deterministic NLP guardrails."""
        title = _normalize_quotes(article.get("title", ""))
        snippet = _normalize_quotes(article.get("snippet", ""))
        combined_lower = f"{title} {snippet}".lower()
        article_tokens = set(re.findall(r"[a-z0-9'-]+", combined_lower))

        # 1. Entity alignment
        entities = profile["entities"]
        if entities:
            entity_scores = [self._check_entity_in_text(ent, combined_lower) for ent in entities]
            entity_coverage = sum(entity_scores) / len(entity_scores)
        else:
            entity_coverage = 1.0

        # 2. Predicate / action concept alignment
        predicates = profile["predicates"]
        if predicates:
            pred_matches = sum(1 for p in predicates if self._token_matches_concept(p, article_tokens))
            predicate_coverage = pred_matches / len(predicates)
        else:
            predicate_coverage = 0.0

        article_year = _parse_article_year(article.get("date", ""))
        is_stale_for_breaking = bool(
            article_year is not None
            and not profile["claim_years"]
            and (current_year - article_year) >= 3
            and profile["claim_is_death"]
            and wiki_supports_death is not True
        )

        # 3. Check explicit refutation / debunking ONLY when article addresses the claimed predicate too
        if entity_coverage >= 0.5 and predicate_coverage >= 0.35:
            if _RE_REFUTATION.search(combined_lower) and not profile["claim_has_negation"]:
                return {
                    "stance": "refutes",
                    "context_score": 0.90,
                    "context_reason": "Article explicitly debunks, denies, or refutes the claim.",
                }

        # 4. Guard against death claims matching relative deaths ("wife's death", "mother dies"),
        # third-party possessives ("Bhutto's death"), condolences, or threats
        primary_ent = entities[0] if entities else ""
        primary_last_word = primary_ent.split()[-1] if primary_ent else ""
        possessive_match = _RE_POSSESSIVE_DEATH.search(combined_lower) if profile["claim_is_death"] else None
        other_person_possessive_death = bool(
            possessive_match
            and primary_last_word
            and possessive_match.group(1).lower() != primary_last_word.lower()
        )
        # Also block "<entity>'s <relative> ... dies/dead" (e.g. "Nawaz Sharif's mother Shamim Akhtar dies")
        subject_relative_death = bool(
            primary_last_word
            and re.search(
                rf"\b(?:{re.escape(primary_ent)}|{re.escape(primary_last_word)})(?:'s|’s)\s+(?:wife|husband|mother|mom|mama|father|dad|son|daughter|brother|sister|uncle|aunt|cousin|begum)\b",
                combined_lower,
            )
        )

        if profile["claim_is_death"] and (
            _RE_RELATIONAL_DEATH.search(combined_lower)
            or other_person_possessive_death
            or subject_relative_death
        ):
            # Allow appositives like "Kulsoom Nawaz: Ex-Pakistan PM's wife dies in London" when primary entity leads the headline.
            subject_is_headline_lead = bool(
                primary_ent
                and re.match(rf"^\s*{re.escape(primary_ent)}\s*[:,-]", title.lower())
                and re.search(r"\b(?:dies|died|is dead|passed away|passes away)\b", title.lower())
            )
            relational_object = bool(
                primary_ent
                and re.search(
                    rf"\b(?:wife|husband|mother|mom|mama|father|dad|son|daughter|brother|sister|uncle|aunt|friend|aide|ally)\s+of\b[^.;:]{{0,65}}\b{re.escape(primary_ent)}\b",
                    combined_lower,
                )
            )
            direct_subject_death = bool(
                not relational_object
                and not subject_relative_death
                and not other_person_possessive_death
                and (
                    subject_is_headline_lead
                    or (
                        primary_ent
                        and re.search(
                            rf"\b{re.escape(primary_ent)}\b(?:\s+[^.,;]{{0,40}})?\s+(?:dies|died|is dead|passed away|passes away)\b",
                            combined_lower,
                        )
                    )
                )
            )
            if not direct_subject_death:
                if (
                    article_year is not None
                    and (current_year - article_year) <= 1
                    and _RE_LIVING_ACTIONS.search(combined_lower)
                    and primary_ent in combined_lower
                ):
                    return {
                        "stance": "refutes",
                        "context_score": 0.80,
                        "context_reason": (
                            f"Recent {article_year} report shows {primary_ent.title()} alive and condoling/acting; "
                            "death reference is to someone else."
                        ),
                    }
                return {
                    "stance": "context_mismatch",
                    "context_score": 0.18,
                    "context_reason": "Article discusses another person's death (e.g., mother/wife/leader), condolence, or threat rather than the claim subject dying.",
                }

        # 5. For breaking death claims with no historical year, check recent active living reports
        if (
            profile["claim_is_death"]
            and not profile["claim_years"]
            and entities
            and entity_coverage >= 0.9
            and article_year is not None
            and (current_year - article_year) <= 1
            and _RE_LIVING_ACTIONS.search(combined_lower)
            and not (DEATH_TERMS & article_tokens)
            and wiki_supports_death is not True
        ):
            return {
                "stance": "refutes",
                "context_score": 0.78,
                "context_reason": f"Recent {article_year} coverage reports the subject active/alive, with no death report.",
            }

        # 5b. For living-status claims ("X is alive"), recent non-death coverage supports living status
        if (
            profile.get("claim_is_alive")
            and entities
            and entity_coverage >= 0.9
            and article_year is not None
            and (current_year - article_year) <= 1
            and _RE_LIVING_ACTIONS.search(combined_lower)
            and not (DEATH_TERMS & article_tokens)
            and wiki_supports_death is not True
        ):
            return {
                "stance": "supports",
                "context_score": 0.80,
                "context_reason": f"Recent {article_year} coverage shows the subject active and alive.",
            }

        # 6. Check missing entity or missing action predicate
        if entity_coverage < 0.75:
            return {
                "stance": "unrelated",
                "context_score": round(0.3 * entity_coverage, 2),
                "context_reason": "Article does not match the primary subject/entity of the claim.",
            }

        # Core event verbs (e.g., died, arrested, cures, bought) MUST match to support the claim
        core_actions = [p for p in predicates if p in _WORD_TO_CONCEPT]
        if core_actions and not profile["claim_has_negation"]:
            missing_core = [p for p in core_actions if not self._token_matches_concept(p, article_tokens)]
            if len(missing_core) == len(core_actions):
                return {
                    "stance": "unrelated",
                    "context_score": round(0.25 * predicate_coverage, 2),
                    "context_reason": "Article shares context keywords but lacks the claim's core event/action.",
                }

        if profile["claim_is_death"] and not (DEATH_TERMS & article_tokens):
            return {
                "stance": "unrelated",
                "context_score": 0.2,
                "context_reason": "Article mentions the subject or location without reporting a death.",
            }

        if predicate_coverage < 0.5:
            return {
                "stance": "unrelated",
                "context_score": round(0.35 * predicate_coverage, 2),
                "context_reason": "Article shares the entity name but does not match the claimed event/action.",
            }

        if is_stale_for_breaking and wiki_supports_death is not True:
            return {
                "stance": "context_mismatch",
                "context_score": 0.25,
                "context_reason": f"Historical report from {article_year} does not verify a current claim.",
            }

        score = round(min(1.0, 0.50 * entity_coverage + 0.50 * predicate_coverage), 2)
        return {
            "stance": "supports",
            "context_score": score,
            "context_reason": "Article matches both the claim's subject and core event context.",
        }

    def _check_wikipedia_living_status(
        self,
        profile: Dict[str, Any],
        wiki_summary: Optional[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """Verify whether Wikipedia confirms a person is living or explicitly records their death."""
        if not wiki_summary or (not profile["claim_is_death"] and not profile.get("claim_is_alive")):
            return None

        extract = wiki_summary.get("extract", "")
        extract_lower = extract.lower()
        desc_lower = (wiki_summary.get("description") or "").lower()
        title_lower = wiki_summary.get("title", "").lower()
        primary_ent = profile["entities"][0] if profile["entities"] else ""

        if primary_ent and primary_ent not in title_lower and primary_ent not in extract_lower:
            # Handle titles like "Elizabeth II" when claim asks for "Queen Elizabeth II"
            stripped_title = re.sub(r"^(?:queen|king|president|pm|begum)\s+", "", primary_ent).strip()
            if not stripped_title or (stripped_title not in title_lower and stripped_title not in extract_lower):
                return None

        # Present-tense biographical lead ("X is a Pakistani politician...") with no death record.
        last_word = wiki_summary["title"].split()[-1].lower()
        is_present_living = bool(
            re.search(rf"\b{re.escape(last_word)}\b[^.]*\bis\s+(?:a|an|the)\b", extract_lower)
            or re.search(r"\bborn\s+\d{1,2}\s+\w+\s+\d{4}\)\s+is\s+(?:a|an|the)\b", extract_lower)
        )

        # Past-tense biographical lead ("X was a Pakistani politician...") paired with lifespan dates or death mention.
        first_sentence = extract_lower.split(".")[0]
        is_past_tense_bio = bool(
            not is_present_living
            and re.search(r"\bwas\s+(?:a|an|the)\b", first_sentence)
        )
        has_desc_lifespan = bool(
            is_past_tense_bio
            and re.search(r"\(\s*\d{4}\s*[–-]\s*\d{4}\s*\)", desc_lower)
        )

        # Check explicit death date, lifespan, or "died" in Wikipedia lead summary.
        has_death_record = bool(
            re.search(r"\b(?:died|death|assassinated|executed|was\s+a\s+[^.]{0,60}\buntil\s+(?:her|his)\s+death)\b", extract_lower)
            or re.search(r"\(\s*\d{1,2}\s+\w+\s+\d{4}\s*[–-]\s*\d{1,2}\s+\w+\s+\d{4}\s*\)", extract)
            or re.search(r"\(\s*\d{4}\s*[–-]\s*\d{4}\s*\)", extract)
            or has_desc_lifespan
        )
        if has_death_record:
            stance = "refutes" if profile.get("claim_is_alive") else "supports"
            return {
                "stance": stance,
                "evidence": {
                    "source": "Wikipedia",
                    "title": f"{wiki_summary['title']} — Reference Summary",
                    "url": wiki_summary["url"],
                    "date": "Reference",
                    "context_score": 0.92,
                    "context_reason": "Wikipedia biography explicitly records the subject's death.",
                },
            }

        if is_present_living:
            stance = "supports" if profile.get("claim_is_alive") else "refutes"
            return {
                "stance": stance,
                "evidence": {
                    "source": "Wikipedia",
                    "title": f"{wiki_summary['title']} (Living Status Reference)",
                    "url": wiki_summary["url"],
                    "date": "Reference",
                    "context_score": 0.90,
                    "context_reason": "Reference encyclopedia describes the subject in present tense with no recorded death.",
                },
            }
        return None

    def _evaluate_context_with_gemini(
        self,
        claim_text: str,
        claim_title: str,
        candidates: List[Dict[str, Any]],
        wiki_summary: Optional[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """Use Gemini structured JSON analysis to verify semantic context match and stance across retrieved items."""
        if not self._gemini_client or not candidates:
            return None

        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        items_payload = [
            {
                "id": idx,
                "source": c.get("source", "Unknown"),
                "trusted": bool(c.get("is_trusted")),
                "date": c.get("date", "Recent"),
                "title": c.get("title", ""),
                "snippet": (c.get("snippet") or "")[:240],
            }
            for idx, c in enumerate(candidates[:12])
        ]

        prompt = (
            f"Today's date: {today_str}\n"
            f"Claim Title: {claim_title or '(none)'}\n"
            f"Claim Text: {claim_text[:1000]}\n"
            f"Wikipedia Reference: {json.dumps(wiki_summary or {}, ensure_ascii=False)}\n"
            f"Candidate Articles: {json.dumps(items_payload, ensure_ascii=False)}\n\n"
            "1) Evaluate strict semantic context matching for each candidate article relative to the exact Claim:\n"
            "- 'supports': directly confirms the exact subject AND exact event/claim occurred.\n"
            "- 'refutes': debunks/denies the claim OR provides direct counter-evidence (e.g. subject is alive/active after claimed death, or fact-check says false).\n"
            "- 'context_mismatch': shares keywords/person name but talks about a DIFFERENT person/event (e.g. wife's death instead of person's death, condolence for someone else).\n"
            "- 'unrelated': does not substantively address the claim.\n"
            "2) Also set 'factual_grounding' ONLY when the claim is a well-established scientific, mathematical, historical, geographical, or major undisputed public fact "
            "(for example, boiling point of water, Apollo 11 moon landing in 1969, impossible mega-acquisitions, or who is US President), otherwise set verdict='UNCERTAIN'.\n\n"
            "Return ONLY valid JSON matching this schema:\n"
            "{\n"
            '  "assessments": [{"id": 0, "stance": "supports|refutes|context_mismatch|unrelated", "score": 0.0, "reason": "short reason"}],\n'
            '  "factual_grounding": {"verdict": "SUPPORTED|REFUTED|UNCERTAIN", "confidence": 0.0, "reason": "concise factual basis"},\n'
            '  "summary_reasoning": "1-2 concise sentences explaining whether sources and context support, refute, or mismatch the claim."\n'
            "}"
        )

        from google.genai import types

        for attempt in range(3):
            try:
                resp = self._gemini_client.models.generate_content(
                    model=self.gemini_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        max_output_tokens=750,
                        response_mime_type="application/json",
                    ),
                )
                raw = (resp.text or "").strip()
                if not raw:
                    return None
                parsed = json.loads(raw)
                if not isinstance(parsed, dict) or not isinstance(parsed.get("assessments"), list):
                    return None
                return parsed
            except Exception as exc:
                if attempt < 2 and ("503" in str(exc) or "429" in str(exc) or "UNAVAILABLE" in str(exc)):
                    time.sleep(0.5 * (attempt + 1))
                    continue
                logger.debug("Gemini context verification skipped/fallback: %s", exc)
                return None
        return None

    def verify(self, text: str, title: str = "") -> Dict[str, Any]:
        """Search live news & reference sources, match context strictly, and score corroboration vs refutation."""
        cache_key = f"{_RE_WS.sub(' ', (title or '').strip().lower())}||{_RE_WS.sub(' ', (text or '').strip().lower())}"
        if self.enable_cache:
            with self._cache_lock:
                cached = self._cache.get(cache_key)
                if cached and (time.monotonic() - cached[0]) < self.cache_ttl_seconds:
                    return json.loads(json.dumps(cached[1]))

        try:
            current_year = datetime.now(timezone.utc).year
            profile = self._extract_claim_profile(text=text, title=title)
            query = self._extract_keywords(text=text, title=title)
            if len(query) < 4:
                query = " ".join(profile["combined"].split()[:6])

            articles, wiki_summary = self._gather_multi_angle_evidence(profile=profile, primary_query=query)
            wiki_check = self._check_wikipedia_living_status(profile=profile, wiki_summary=wiki_summary)
            wiki_supports_death: Optional[bool] = None
            if wiki_check:
                if profile["claim_is_death"]:
                    wiki_supports_death = wiki_check["stance"] == "supports"
                elif profile.get("claim_is_alive"):
                    wiki_supports_death = wiki_check["stance"] == "refutes"

            # Tier 1: deterministic context + entity-relation + refutation evaluation for every candidate.
            evaluated: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
            for art in articles:
                det = self._evaluate_article_deterministic(
                    profile=profile,
                    article=art,
                    current_year=current_year,
                    wiki_supports_death=wiki_supports_death,
                )
                evaluated.append((art, det))

            # Tier 2: Gemini semantic context check refines stances when available (never loosening hard mismatch guards).
            llm_analysis = self._evaluate_context_with_gemini(
                claim_text=text,
                claim_title=title,
                candidates=articles,
                wiki_summary=wiki_summary,
            )
            llm_summary = ""
            if llm_analysis:
                llm_summary = str(llm_analysis.get("summary_reasoning") or "").strip()
                by_id = {
                    int(item["id"]): item
                    for item in llm_analysis.get("assessments", [])
                    if isinstance(item, dict) and "id" in item
                }
                refined: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
                for idx, (art, det) in enumerate(evaluated):
                    llm_item = by_id.get(idx)
                    if llm_item and llm_item.get("stance") in {"supports", "refutes", "context_mismatch", "unrelated"}:
                        llm_stance = llm_item["stance"]
                        llm_score = float(llm_item.get("score", det["context_score"]))
                        llm_reason = str(llm_item.get("reason") or det["context_reason"])
                        # Keep deterministic safety: never allow LLM to promote a relational/stale mismatch,
                        # explicit refutation, or non-death hit (for death claims) into "supports".
                        art_year = _parse_article_year(art.get("date", ""))
                        is_stale = bool(
                            art_year is not None
                            and not profile["claim_years"]
                            and (current_year - art_year) >= 3
                            and profile["claim_is_death"]
                            and wiki_supports_death is not True
                        )
                        art_tokens = set(
                            re.findall(
                                r"[a-z0-9'-]+",
                                f"{art.get('title', '')} {art.get('snippet', '')}".lower(),
                            )
                        )
                        missing_death_term = bool(profile["claim_is_death"] and not (DEATH_TERMS & art_tokens))
                        if (
                            (det["stance"] in {"context_mismatch", "refutes"} and llm_stance == "supports")
                            or (llm_stance == "supports" and (is_stale or missing_death_term))
                        ):
                            refined.append((art, det))
                        else:
                            refined.append(
                                (
                                    art,
                                    {
                                        "stance": llm_stance,
                                        "context_score": round(max(0.0, min(1.0, llm_score)), 2),
                                        "context_reason": llm_reason,
                                    },
                                )
                            )
                    else:
                        refined.append((art, det))
                evaluated = refined

            trusted_supporting: List[Dict[str, Any]] = []
            other_supporting: List[Dict[str, Any]] = []
            refuting_evidence: List[Dict[str, Any]] = []
            context_mismatches: List[Dict[str, Any]] = []
            unrelated_sources: List[Dict[str, Any]] = []

            for art, ctx in evaluated:
                entry = {
                    "source": art.get("source", "Unknown"),
                    "title": art.get("title", ""),
                    "url": art.get("url", ""),
                    "date": art.get("date", "Recent"),
                    "stance": ctx["stance"],
                    "context_score": ctx["context_score"],
                    "context_reason": ctx["context_reason"],
                }
                stance = ctx["stance"]
                if stance == "supports":
                    if art.get("is_trusted"):
                        trusted_supporting.append(entry)
                    else:
                        other_supporting.append(entry)
                elif stance == "refutes":
                    refuting_evidence.append(entry)
                elif stance == "context_mismatch":
                    context_mismatches.append(entry)
                else:
                    unrelated_sources.append(entry)

            # Incorporate Wikipedia living/death status verification for biographical status claims.
            if wiki_check:
                if wiki_check["stance"] == "supports":
                    trusted_supporting.insert(0, {**wiki_check["evidence"], "stance": "supports"})
                elif wiki_check["stance"] == "refutes":
                    refuting_evidence.insert(0, {**wiki_check["evidence"], "stance": "refutes"})

            # Incorporate Gemini factual grounding ONLY when news RSS found neither support nor refutation
            # (e.g., timeless scientific facts or historical events like Apollo 11).
            if llm_analysis and not trusted_supporting and not refuting_evidence:
                fg = llm_analysis.get("factual_grounding")
                if isinstance(fg, dict):
                    fg_verdict = str(fg.get("verdict") or "").upper()
                    fg_conf = float(fg.get("confidence") or 0.0)
                    fg_reason = str(fg.get("reason") or "").strip()
                    if fg_verdict == "SUPPORTED" and fg_conf >= 0.85:
                        trusted_supporting.append(
                            {
                                "source": "Factual Reference",
                                "title": f"Established Consensus: {query}",
                                "url": (wiki_summary or {}).get("url", "https://en.wikipedia.org"),
                                "date": "Reference",
                                "stance": "supports",
                                "context_score": round(min(1.0, fg_conf), 2),
                                "context_reason": fg_reason or "Verified against established scientific/historical consensus.",
                            }
                        )
                        if fg_reason:
                            llm_summary = fg_reason
                    elif fg_verdict == "REFUTED" and fg_conf >= 0.85:
                        refuting_evidence.append(
                            {
                                "source": "Factual Reference",
                                "title": f"Factual Refutation: {query}",
                                "url": (wiki_summary or {}).get("url", "https://en.wikipedia.org"),
                                "date": "Reference",
                                "stance": "refutes",
                                "context_score": round(min(1.0, fg_conf), 2),
                                "context_reason": fg_reason or "Contradicts established factual and historical record.",
                            }
                        )
                        if fg_reason:
                            llm_summary = fg_reason

            # If still neither supporting nor refuting on non-biographical claims, query Wikipedia search fallback.
            if not trusted_supporting and not refuting_evidence and articles and not profile["claim_is_death"] and not profile.get("claim_is_alive"):
                wiki_articles = self._fetch_wikipedia_topic_articles(profile)
                for wart in wiki_articles:
                    w_ctx = self._evaluate_article_deterministic(
                        profile=profile,
                        article=wart,
                        current_year=current_year,
                        wiki_supports_death=wiki_supports_death,
                    )
                    if w_ctx["stance"] == "supports":
                        trusted_supporting.append(
                            {
                                "source": "Wikipedia",
                                "title": wart["title"],
                                "url": wart["url"],
                                "date": "Reference",
                                "stance": "supports",
                                "context_score": w_ctx["context_score"],
                                "context_reason": w_ctx["context_reason"],
                            }
                        )

            mismatched_sources = context_mismatches + unrelated_sources

            # Determine final context status, classification, and calibrated online_real_probability.
            n_trusted_sup = len(trusted_supporting)
            n_other_sup = len(other_supporting)
            n_refute = len(refuting_evidence)
            n_mismatch = len(context_mismatches)

            if n_refute > 0 and n_trusted_sup == 0:
                context_status = "REFUTED"
                classification = "FALSE (Refuted by context & fact-check evidence)"
                avg_refute = sum(r["context_score"] for r in refuting_evidence[:3]) / min(n_refute, 3)
                refute_conf = min(0.96, 0.80 + 0.12 * avg_refute + 0.03 * min(n_refute, 2))
                confidence_score = round(refute_conf, 2)
                online_real_prob = round(max(0.04, 1.0 - refute_conf), 4)
                context_match_score = 0.0
                sources_str = ", ".join(sorted({r["source"] for r in refuting_evidence[:3]}))
                reasoning = llm_summary or (
                    f"Refuted by {n_refute} context check(s) ({sources_str}); "
                    f"0 trusted articles confirmed the exact claim."
                )
            elif n_trusted_sup >= 2 and n_refute == 0:
                context_status = "SUPPORTED"
                classification = "TRUE (Verified by context-matched trusted sources)"
                avg_ctx = sum(s["context_score"] for s in trusted_supporting[:3]) / min(n_trusted_sup, 3)
                support_conf = min(0.97, 0.86 + 0.08 * avg_ctx + 0.02 * min(n_trusted_sup, 3))
                confidence_score = round(support_conf, 2)
                online_real_prob = round(support_conf, 4)
                context_match_score = round(avg_ctx, 2)
                sources_str = ", ".join(sorted({m["source"] for m in trusted_supporting[:3]}))
                reasoning = llm_summary or (
                    f"Context-matched and corroborated by {n_trusted_sup} trusted report(s): {sources_str}."
                )
            elif n_trusted_sup == 1 and n_refute == 0:
                context_status = "SUPPORTED"
                classification = "LIKELY TRUE (1 context-matched trusted source)"
                ctx_score = trusted_supporting[0]["context_score"]
                support_conf = round(0.76 + 0.12 * ctx_score, 2)
                confidence_score = support_conf
                online_real_prob = round(support_conf, 4)
                context_match_score = round(ctx_score, 2)
                reasoning = llm_summary or (
                    f"Context-matched in 1 trusted report ({trusted_supporting[0]['source']})."
                )
            elif n_trusted_sup >= 1 and n_refute >= 1:
                # Contested claim: both supporting and refuting sources exist
                context_status = "REFUTED" if n_refute > n_trusted_sup else "UNVERIFIED"
                classification = "UNVERIFIED (Conflicting reports across sources)"
                confidence_score = 0.45
                online_real_prob = 0.42
                context_match_score = 0.45
                reasoning = llm_summary or "Sources disagree on this claim; both supporting and refuting evidence were found."
            elif n_other_sup >= 2:
                context_status = "SUPPORTED"
                classification = "UNVERIFIED (Context matched general outlets, not top trusted list)"
                confidence_score = 0.60
                online_real_prob = 0.60
                context_match_score = round(sum(s["context_score"] for s in other_supporting[:2]) / 2, 2)
                reasoning = llm_summary or (
                    f"Found {n_other_sup} general outlet report(s) matching context, but none from the strict trusted list."
                )
            elif n_mismatch > 0 or len(mismatched_sources) > 0:
                context_status = "CONTEXT_MISMATCH"
                classification = "UNVERIFIED (Context mismatch — no supporting reports)"
                confidence_score = 0.15
                online_real_prob = 0.18
                context_match_score = 0.0
                reasoning = llm_summary or (
                    f"Found {len(mismatched_sources)} keyword match(es) (e.g., different subject or historical event), "
                    f"but 0 sources actually corroborated '{query}'."
                )
            else:
                context_status = "UNVERIFIED"
                classification = "UNVERIFIED (No matching news found)"
                confidence_score = 0.0
                online_real_prob = 0.30
                context_match_score = 0.0
                reasoning = llm_summary or f"No matching reports found for query: '{query}'."

            result = {
                "claim_checked": query,
                "context_status": context_status,
                "context_match_score": context_match_score,
                "online_real_probability": online_real_prob,
                "truth_classification": classification,
                "confidence_score": confidence_score,
                "reasoning": reasoning,
                "trusted_evidence": trusted_supporting[:5],
                "refuting_evidence": refuting_evidence[:5],
                "mismatched_sources": mismatched_sources[:5],
                "other_sources": other_supporting[:3],
            }
            if self.enable_cache and context_status != "UNAVAILABLE":
                with self._cache_lock:
                    if len(self._cache) >= 256:
                        self._cache.clear()
                    self._cache[cache_key] = (time.monotonic(), json.loads(json.dumps(result)))
            return result
        except Exception as exc:
            return {
                "claim_checked": "",
                "context_status": "UNAVAILABLE",
                "context_match_score": 0.0,
                "online_real_probability": 0.5,
                "truth_classification": "UNAVAILABLE (Online lookup skipped)",
                "confidence_score": 0.0,
                "reasoning": f"Online lookup unavailable: {exc}",
                "trusted_evidence": [],
                "refuting_evidence": [],
                "mismatched_sources": [],
                "other_sources": [],
            }
