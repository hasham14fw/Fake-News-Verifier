"""Online fact-checking helper that cross-references claims against trusted news and government outlets."""

import re
from typing import Any, Dict, List
import urllib.parse
import xml.etree.ElementTree as ET

import requests


class NewsVerifier:
    """Queries live news feeds and checks whether trusted government or news outlets corroborate a claim."""

    REQUEST_HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }

    def __init__(self) -> None:
        # Trusted international news, regional outlets, scientific journals, and official domains.
        self.target_domains = [
            "bbc.com",
            "bbc.co.uk",
            "reuters.com",
            "apnews.com",
            "afp.com",
            "aljazeera.com",
            "cnn.com",
            "cnbc.com",
            "nbcnews.com",
            "cbsnews.com",
            "abcnews.go.com",
            "sky.com",
            "news.sky.com",
            "dw.com",
            "france24.com",
            "euronews.com",
            "cbc.ca",
            "theglobeandmail.com",
            "theguardian.com",
            "independent.co.uk",
            "telegraph.co.uk",
            "npr.org",
            "pbs.org",
            "nytimes.com",
            "washingtonpost.com",
            "wsj.com",
            "bloomberg.com",
            "ft.com",
            "economist.com",
            "forbes.com",
            "time.com",
            "usatoday.com",
            "politico.com",
            "axios.com",
            "who.int",
            "un.org",
            "unicef.org",
            "unesco.org",
            "worldbank.org",
            "imf.org",
            "nature.com",
            "science.org",
            "thelancet.com",
            "nejm.org",
            "sciencedirect.com",
            "ieee.org",
            "cdc.gov",
            "nih.gov",
            "fda.gov",
            "nasa.gov",
            "state.gov",
            "whitehouse.gov",
            "gov.uk",
            "gov.pk",
            "gov.au",
            "canada.ca",
            "europa.eu",
            "dawn.com",
            "tribune.com.pk",
            "geo.tv",
            "arynews.tv",
            "thenews.com.pk",
            "samaa.tv",
            "dunyanews.tv",
            "app.com.pk",
            "radio.gov.pk",
            "abc.net.au",
            "sbs.com.au",
            "factcheck.org",
            "snopes.com",
            "politifact.com",
        ]
        self.trusted_names = {
            "bbc",
            "bbc news",
            "reuters",
            "associated press",
            "ap",
            "ap news",
            "afp",
            "agence france-presse",
            "al jazeera",
            "al jazeera english",
            "cnn",
            "cnbc",
            "nbc news",
            "cbs news",
            "abc news",
            "sky news",
            "dw",
            "deutsche welle",
            "france 24",
            "euronews",
            "cbc",
            "cbc news",
            "the globe and mail",
            "the guardian",
            "the independent",
            "the telegraph",
            "npr",
            "pbs",
            "pbs newshour",
            "the new york times",
            "new york times",
            "the washington post",
            "washington post",
            "the wall street journal",
            "wall street journal",
            "bloomberg",
            "financial times",
            "the economist",
            "forbes",
            "time",
            "usa today",
            "politico",
            "axios",
            "world health organization",
            "who",
            "united nations",
            "un news",
            "unicef",
            "unesco",
            "world bank",
            "imf",
            "nature",
            "science",
            "the lancet",
            "new england journal of medicine",
            "cdc",
            "nih",
            "fda",
            "nasa",
            "dawn",
            "the express tribune",
            "express tribune",
            "geo news",
            "geo.tv",
            "ary news",
            "the news international",
            "samaa tv",
            "dunya news",
            "associated press of pakistan",
            "radio pakistan",
            "sbs news",
            "gov.uk",
            "u.s. department of state",
            "factcheck.org",
            "snopes",
            "politifact",
        }

    def _is_trusted_source(self, url: str, source_name: str) -> bool:
        """Return True if the URL/source belongs to a trusted news outlet or official .gov/.int/.edu domain."""
        url_lower = (url or "").lower().strip()
        name_lower = (source_name or "").lower().strip()

        if not url_lower and not name_lower:
            return False

        # Match any official government, military, or educational domain (.gov, .gov.uk, .gov.pk, .mil, .edu)
        if re.search(r"https?://([^/]+\.)?(gov|mil|edu)(\.[a-z]{2})?(/|$)", url_lower):
            return True
        if ".gov" in url_lower and any(
            tld in url_lower for tld in [".gov/", ".gov.uk", ".gov.pk", ".gov.au", ".gov.ca", ".gov.in"]
        ):
            return True

        domain_match = any(domain in url_lower for domain in self.target_domains)
        name_match = name_lower in self.trusted_names or any(
            trusted in name_lower
            for trusted in (
                "bbc",
                "reuters",
                "associated press",
                "al jazeera",
                "gov.uk",
                "gov.pk",
                "the guardian",
                "new york times",
                "washington post",
                "bloomberg",
                "dawn",
                "geo news",
            )
        )
        return domain_match or name_match

    def _extract_keywords(self, text: str) -> str:
        """Pick either the longest quoted phrase or key capitalized/long words for search."""
        quoted = re.findall(r'"([^"]*)"', text)
        if quoted:
            longest_quote = max(quoted, key=len)
            clean = text.replace('"', "").replace("'", "")
            context = [w for w in clean.split() if w and w[0].isupper() and w not in longest_quote]
            return f'"{longest_quote}" {" ".join(context[:2])}'.strip()

        stopwords = {
            "the", "and", "for", "that", "this", "with", "from", "where", "when",
            "what", "which", "while", "about", "today", "yesterday", "reported", "announced",
        }
        clean = re.sub(r"[^\w\s-]", " ", text)
        keywords = [
            word
            for word in clean.split()
            if word and word.lower() not in stopwords and (word[0].isupper() or len(word) > 4)
        ]
        if not keywords:
            keywords = clean.split()
        return " ".join(keywords[:7])

    def _fetch_google_news_rss(self, query: str) -> List[Dict[str, Any]]:
        """Fetch live news items from Google News RSS (includes exact publisher domain in <source url=...>)."""
        try:
            encoded = urllib.parse.quote(query)
            rss_url = f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"
            resp = requests.get(rss_url, headers=self.REQUEST_HEADERS, timeout=8)
            if resp.status_code != 200:
                return []

            root = ET.fromstring(resp.text)
            articles: List[Dict[str, Any]] = []
            for item in root.findall(".//item")[:12]:
                source_el = item.find("source")
                source_name = source_el.text.strip() if source_el is not None and source_el.text else "Unknown"
                source_url = source_el.attrib.get("url", "") if source_el is not None else ""
                article_link = item.findtext("link") or source_url
                articles.append(
                    {
                        "source": source_name,
                        "source_url": source_url,
                        "title": (item.findtext("title") or "").strip(),
                        "url": article_link.strip(),
                        "date": (item.findtext("pubDate") or "Recent").strip(),
                    }
                )
            return articles
        except Exception:
            return []

    def _fetch_bing_news_rss(self, query: str) -> List[Dict[str, Any]]:
        """Fallback live news feed via Bing News RSS."""
        try:
            encoded = urllib.parse.quote(query)
            rss_url = f"https://www.bing.com/news/search?q={encoded}&format=rss"
            resp = requests.get(rss_url, headers=self.REQUEST_HEADERS, timeout=8)
            if resp.status_code != 200:
                return []

            root = ET.fromstring(resp.text)
            articles: List[Dict[str, Any]] = []
            ns = {"News": "http://www.bing.com/schema/news"}
            for item in root.findall(".//item")[:12]:
                link = (item.findtext("link") or "").strip()
                # Bing wraps target URL inside ?url=... parameter on apiclick links
                parsed = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
                real_url = parsed.get("url", [link])[0]
                source_name = item.findtext("News:Source", default="", namespaces=ns) or urllib.parse.urlparse(real_url).netloc
                articles.append(
                    {
                        "source": source_name.strip(),
                        "source_url": real_url,
                        "title": (item.findtext("title") or "").strip(),
                        "url": real_url,
                        "date": (item.findtext("pubDate") or "Recent").strip(),
                    }
                )
            return articles
        except Exception:
            return []

    def _fetch_ddgs_news(self, query: str) -> List[Dict[str, Any]]:
        """Secondary fallback using ddgs (or legacy duckduckgo_search) if RSS feeds return empty."""
        try:
            try:
                from ddgs import DDGS
            except ImportError:
                from duckduckgo_search import DDGS

            with DDGS() as ddgs:
                results = list(ddgs.news(query, max_results=10))
                return [
                    {
                        "source": r.get("source", "Unknown"),
                        "source_url": r.get("url", ""),
                        "title": r.get("title", ""),
                        "url": r.get("url", ""),
                        "date": r.get("date", "Recent"),
                    }
                    for r in results
                ]
        except Exception:
            return []

    def _search_articles(self, query: str) -> List[Dict[str, Any]]:
        articles = self._fetch_google_news_rss(query)
        if not articles:
            articles = self._fetch_bing_news_rss(query)
        if not articles:
            articles = self._fetch_ddgs_news(query)
        return articles

    def verify(self, text: str) -> Dict[str, Any]:
        """Search live news feeds for the claim and summarize corroboration from trusted outlets."""
        try:
            query = self._extract_keywords(text)
            if len(query) < 5:
                query = " ".join(text.split()[:6])

            articles = self._search_articles(query)

            # Retry with a broader noun-focused query if the initial query returned nothing.
            if not articles:
                clean = re.sub(r"[^\w\s]", " ", text)
                words = clean.split()
                fallback = [w for w in words if w and w[0].isupper() and len(w) > 2]
                if not fallback:
                    fallback = [w for w in words if len(w) > 5]
                fallback_query = " ".join(fallback[:4])
                if fallback_query and fallback_query != query:
                    query = fallback_query
                    articles = self._search_articles(fallback_query)

            trusted_matches = []
            other_matches = []
            for article in articles:
                source_name = article.get("source", "Unknown")
                article_url = article.get("url", "")
                source_domain_url = article.get("source_url", "") or article_url
                match_data = {
                    "source": source_name,
                    "title": article.get("title", ""),
                    "url": article_url,
                    "date": article.get("date", "Recent"),
                }
                if self._is_trusted_source(source_domain_url, source_name) or self._is_trusted_source(article_url, source_name):
                    trusted_matches.append(match_data)
                else:
                    other_matches.append(match_data)

            num_matches = len(trusted_matches)
            if num_matches >= 2:
                classification = "TRUE (Verified by authentic sources)"
                confidence = 0.90 + (min(num_matches, 3) * 0.03)
            elif num_matches == 1:
                classification = "LIKELY TRUE (Found in 1 authentic source)"
                confidence = 0.85
            elif other_matches:
                classification = "UNVERIFIED (Found in other sources, not on trusted list)"
                confidence = 0.45
            else:
                classification = "UNVERIFIED (No matching news found)"
                confidence = 0.0

            if num_matches > 0:
                sources_str = ", ".join(sorted({m["source"] for m in trusted_matches[:3]}))
                reasoning = f"Corroborated by {num_matches} authentic report(s): {sources_str}."
            elif other_matches:
                reasoning = (
                    f"Found {len(other_matches)} report(s) from general outlets, but none from the strict "
                    f"trusted list (BBC, Reuters, AP, .gov, WHO, etc.) for query: '{query}'."
                )
            else:
                reasoning = f"No matching reports found in trusted outlets for query: '{query}'."

            return {
                "claim_checked": query,
                "truth_classification": classification,
                "confidence_score": round(confidence, 2),
                "reasoning": reasoning,
                "trusted_evidence": trusted_matches[:5],
                "other_sources": other_matches[:3],
            }
        except Exception as exc:
            return {
                "claim_checked": "",
                "truth_classification": "UNAVAILABLE (Online lookup skipped)",
                "confidence_score": 0.0,
                "reasoning": f"Online lookup unavailable: {exc}",
                "trusted_evidence": [],
                "other_sources": [],
            }
