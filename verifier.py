import urllib.parse
from datetime import datetime
import re
from duckduckgo_search import DDGS

class NewsVerifier:
    def __init__(self):
        # Strict Trusted Sources Domains
        self.target_domains = [
            "bbc.com", "bbc.co.uk",      
            "reuters.com",
            "apnews.com",
            "aljazeera.com",
            "who.int",                   
            "nature.com",
            "cdc.gov",
            "dawn.com",                  
            "tribune.com.pk",
            "nih.gov",
            "gov.uk",
            "gov", 
            "state.gov",
            "abc.net.au", # Added for Australian context
            "sbs.com.au"
        ]
        
    def _is_trusted_source(self, url, source_name):
        """Check if the source is in the trusted list."""
        if not url:
            return False
            
        domain_check = any(d in url.lower() for d in self.target_domains)
        
        name_lower = source_name.lower()
        name_check = name_lower in [
            "bbc", "bbc news", "reuters", "associated press", "ap", 
            "al jazeera", "who", "nature", "cdc", "dawn", "express tribune",
            "abc news", "sbs news"
        ]
        
        return domain_check or name_check

    def _extract_keywords(self, text):
        """Extract meaningful keywords for search query."""
        
        # 1. PRIORITY: Check for quoted phrases (e.g. "globalise the intifada")
        quoted = re.findall(r'"([^"]*)"', text)
        if quoted:
            # If we have quotes, use the longest quoted phrase + maybe 1-2 other distinct words
            longest_quote = max(quoted, key=len)
            
            # Find a few context words (Capitalized)
            clean = text.replace('"', '').replace("'", "")
            words = clean.split()
            context = [w for w in words if w[0].isupper() and w not in longest_quote]
            
            # Construct query: Quote + top 2 context words
            query = f'"{longest_quote}" ' + " ".join(context[:2])
            return query.strip()

        # 2. Fallback: Capitalized / Long words
        clean = text.replace('"', '').replace("'", "")
        words = clean.split()
        
        potential_keywords = []
        for w in words:
            if w.lower() in ['the', 'and', 'for', 'that', 'this', 'with', 'from', 'where', 'when', 'plans', 'part', 'phrase', 'shooting', 'occurred']: # Added ignore for generic action words
                continue
                
            if w[0].isupper() or len(w) > 5:
                potential_keywords.append(w)
                
        return " ".join(potential_keywords[:6])

    def verify(self, text):
        try:
            # Step 1: Improved Query Generation
            query = self._extract_keywords(text)
            
            # Fallback if keywords failed
            if len(query) < 5:
                query = " ".join(text.split()[:6])
                
            print(f"DEBUG: Initial Query: [{query}]")
            
            # Helper to fetch using DuckDuckGo News Search
            def fetch_ddg_news(q):
                 try:
                     with DDGS() as ddgs:
                         # Use 'news' backend for articles. 
                         # region='wt-wt' (world), safe='off', timelimit='m' (month) or no limit
                         results = list(ddgs.news(keywords=q, max_results=10))
                         return results
                 except Exception as ex:
                     print(f"DEBUG: DDG Exception: {ex}")
                     return []

            articles = fetch_ddg_news(query)
            
            # Step 1.5: Fallback Mechanism if no results
            if not articles:
                # Try a broader query: Remove quotes, just keep main nouns
                clean = text.replace('"', '').replace("'", "")
                words = clean.split()
                # Just take 4-5 distinctive capitalized words or long words
                fallback_keywords = [w for w in words if w[0].isupper() and w.lower() not in ['the','a','an','in','on','at','for','to','of']]
                if not fallback_keywords:
                     fallback_keywords = [w for w in words if len(w) > 5]
                
                fallback_query = " ".join(fallback_keywords[:4])
                print(f"DEBUG: Initial search empty. Retrying with Fallback Query: [{fallback_query}]")
                
                if fallback_query and fallback_query != query:
                     articles = fetch_ddg_news(fallback_query)
            
            # Step 2: Strict Filtering
            trusted_matches = []
            other_matches = []
            
            for article in articles:
                # DDG News returns: {'date':..., 'title':..., 'body':..., 'url':..., 'image':..., 'source':...}
                source_name = article.get('source', 'Unknown')
                article_url = article.get('url', '')
                article_title = article.get('title', '')
                published_at = article.get('date', 'Recent')
                
                match_data = {
                    "source": source_name,
                    "title": article_title,
                    "url": article_url,
                    "date": published_at
                }
                
                if self._is_trusted_source(article_url, source_name):
                    trusted_matches.append(match_data)
                else:
                    other_matches.append(match_data)
            
            # Step 4: Classification
            num_matches = len(trusted_matches)
            
            if num_matches >= 2:
                classification = "TRUE (Verified by authentic sources)"
                confidence = 0.90 + (min(num_matches, 3) * 0.03)
            elif num_matches == 1:
                classification = "LIKELY TRUE (Found in 1 authentic source)"
                confidence = 0.85
            else:
                 # If we found OTHER sources but NO trusted ones:
                 if len(other_matches) > 0:
                     classification = "UNVERIFIED (Found in other sources, but not in Trusted List)"
                     confidence = 0.45
                 else:
                     classification = "UNVERIFIED (No matching news found)"
                     confidence = 0.0
                
            # Evidence
            if num_matches > 0:
                sources_str = ", ".join(set([m['source'] for m in trusted_matches[:3]]))
                reasoning = f"Corroborated by {num_matches} authentic reports: {sources_str}."
            else:
                reasoning = f"No reports found in strict authentic sources (BBC, Reuters, etc.). query used: '{query}'."
            
            result_structure = {
                "claim_checked": query,
                "truth_classification": classification,
                "confidence_score": round(confidence, 2),
                "reasoning": reasoning,
                "trusted_evidence": trusted_matches[:5], 
                "other_sources": other_matches[:2] # Return others for context if trusted fails?
            }
            
            return result_structure
            
        except Exception as e:
            return {
                "status": "ERROR",
                "message": f"Verification exception: {str(e)}"
            }

if __name__ == "__main__":
    verifier = NewsVerifier()
    # Test with the user's specific text
    text = 'The Australian state where the Bondi shooting occurred plans to ban the phrase "globalise the intifada"'
    import json
    print(json.dumps(verifier.verify(text), indent=2))
