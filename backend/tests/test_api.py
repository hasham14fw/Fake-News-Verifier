"""Integration tests for FastAPI endpoints, OAuth2/JWT auth, RBAC, and MongoDB CRUD."""

from datetime import datetime, timezone
from pathlib import Path
import sys
import uuid

from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main as api_main


class FakeCursor:
    """Minimal async cursor mimicking Motor's sort/skip/limit/async iteration."""

    def __init__(self, docs):
        self._docs = list(docs)

    def sort(self, field, direction):
        reverse = direction == -1
        self._docs.sort(key=lambda d: d.get(field) or "", reverse=reverse)
        return self

    def skip(self, n):
        self._docs = self._docs[n:]
        return self

    def limit(self, n):
        self._docs = self._docs[:n]
        return self

    def __aiter__(self):
        self._iter = iter(self._docs)
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration


class FakeCollection:
    """In-memory async collection for testing FastAPI routes without external MongoDB."""

    def __init__(self, unique_fields=None):
        self.docs = []
        self.unique_fields = unique_fields or []

    @staticmethod
    def _matches(doc, query):
        if not query:
            return True
        for key, val in query.items():
            if key == "$or":
                if not any(FakeCollection._matches(doc, clause) for clause in val):
                    return False
            elif isinstance(val, dict) and "$regex" in val:
                import re

                flags = re.IGNORECASE if "i" in val.get("$options", "") else 0
                if not re.search(val["$regex"], str(doc.get(key, "")), flags):
                    return False
            elif doc.get(key) != val:
                return False
        return True

    async def insert_one(self, doc):
        for field in self.unique_fields:
            if any(existing.get(field) == doc.get(field) for existing in self.docs):
                raise DuplicateKeyError(f"Duplicate value for {field}")
        stored = dict(doc)
        stored.setdefault("_id", ObjectId())
        self.docs.append(stored)

        class Result:
            inserted_id = stored["_id"]

        return Result()

    async def find_one(self, query, sort=None):
        matches = [d for d in self.docs if self._matches(d, query)]
        if sort and matches:
            field, direction = sort[0]
            matches.sort(key=lambda d: d.get(field) or "", reverse=(direction == -1))
        return dict(matches[0]) if matches else None

    def find(self, query, projection=None):
        matches = []
        for d in self.docs:
            if self._matches(d, query):
                item = dict(d)
                if projection:
                    for k, v in projection.items():
                        if v == 0:
                            item.pop(k, None)
                matches.append(item)
        return FakeCursor(matches)

    async def count_documents(self, query):
        return sum(1 for d in self.docs if self._matches(d, query))

    async def update_one(self, query, update):
        matched = 0
        for d in self.docs:
            if self._matches(d, query):
                matched += 1
                if "$set" in update:
                    d.update(update["$set"])
                break

        class Result:
            matched_count = matched

        return Result()

    async def delete_one(self, query):
        for idx, d in enumerate(self.docs):
            if self._matches(d, query):
                self.docs.pop(idx)

                class Result:
                    deleted_count = 1

                return Result()

        class Result:
            deleted_count = 0

        return Result()

    async def delete_many(self, query):
        self.docs = [d for d in self.docs if not self._matches(d, query)]


class FakeDatabase:
    def __init__(self):
        self._cols = {
            "users": FakeCollection(unique_fields=["email", "username"]),
            "predictions": FakeCollection(),
            "model_metrics": FakeCollection(),
        }

    def __getitem__(self, name):
        return self._cols[name]


class StubModelRegistry:
    loaded = True
    models = {"LR": object(), "DT": object(), "GBC": object(), "RFC": object()}

    def load(self):
        return True

    def predict_claim(self, text: str, title: str = ""):
        return {
            "prediction": "Not A Fake News",
            "predicted_class": 1,
            "confidence": 0.91,
            "model_results": {k: "Not A Fake News" for k in self.models},
            "model_confidences": {k: 0.91 for k in self.models},
        }


def build_test_client():
    fake_db = FakeDatabase()
    fake_db._cols["model_metrics"].docs.append(
        {
            "_id": ObjectId(),
            "model_version": "test-v1",
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
            "test_samples": 1000,
            "best_model": "LR",
            "models": {
                "LR": {
                    "code": "LR",
                    "name": "Logistic Regression",
                    "accuracy": 0.98,
                    "precision": 0.98,
                    "recall": 0.98,
                    "f1_score": 0.98,
                    "roc_auc": 0.99,
                    "confusion_matrix": [[490, 10], [10, 490]],
                    "roc_curve": [{"fpr": 0.0, "tpr": 0.0}, {"fpr": 1.0, "tpr": 1.0}],
                }
            },
        }
    )

    client = TestClient(api_main.app)
    api_main.app.state.db = fake_db
    api_main.app.state.model_registry = StubModelRegistry()
    return client, fake_db


def test_auth_protected_routes_and_crud():
    with build_test_client()[0] as client:
        # Inject fake DB after lifespan runs
        fake_db = FakeDatabase()
        fake_db._cols["model_metrics"].docs.append(
            {
                "_id": ObjectId(),
                "model_version": "test-v1",
                "evaluated_at": datetime.now(timezone.utc).isoformat(),
                "test_samples": 1000,
                "best_model": "LR",
                "models": {
                    "LR": {
                        "code": "LR",
                        "name": "Logistic Regression",
                        "accuracy": 0.98,
                        "precision": 0.98,
                        "recall": 0.98,
                        "f1_score": 0.98,
                        "roc_auc": 0.99,
                        "confusion_matrix": [[490, 10], [10, 490]],
                        "roc_curve": [{"fpr": 0.0, "tpr": 0.0}, {"fpr": 1.0, "tpr": 1.0}],
                    }
                },
            }
        )
        api_main.app.state.db = fake_db
        api_main.app.state.model_registry = StubModelRegistry()

        # 1. Protected routes must reject unauthenticated calls with 401
        assert client.get("/metrics").status_code == 401
        assert client.post("/predict", json={"text": "Sample claim text long enough"}).status_code == 401

        # 2. Register user (password hashed, not returned)
        uname = f"user_{uuid.uuid4().hex[:6]}"
        reg_res = client.post(
            "/register",
            json={
                "username": uname,
                "email": f"{uname}@example.com",
                "password": "StrongPass123",
            },
        )
        assert reg_res.status_code == 201
        reg_body = reg_res.json()
        assert reg_body["username"] == uname
        assert "hashed_password" not in reg_body
        assert "password" not in reg_body

        # 3. OAuth2 login via /token
        tok_res = client.post(
            "/token",
            data={"username": uname, "password": "StrongPass123"},
        )
        assert tok_res.status_code == 200
        token = tok_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 4. Standard user cannot access admin-only route (403 Forbidden)
        assert client.get("/admin/logs", headers=headers).status_code == 403

        # 5. Run protected prediction and CRUD on /predictions
        pred_res = client.post(
            "/predict",
            headers=headers,
            json={
                "title": "Economic Report",
                "text": "The central bank released its quarterly inflation outlook today in Washington.",
                "subject": "Economy",
                "run_online_check": False,
            },
        )
        assert pred_res.status_code == 201
        pred_id = pred_res.json()["id"]

        list_res = client.get("/predictions", headers=headers)
        assert list_res.status_code == 200
        assert list_res.json()["total"] == 1

        put_res = client.put(
            f"/predictions/{pred_id}",
            headers=headers,
            json={"user_feedback": "Not A Fake News", "notes": "Verified against official press release"},
        )
        assert put_res.status_code == 200
        assert put_res.json()["user_feedback"] == "Not A Fake News"

        metrics_res = client.get("/metrics", headers=headers)
        assert metrics_res.status_code == 200
        assert "models" in metrics_res.json()

        del_res = client.delete(f"/predictions/{pred_id}", headers=headers)
        assert del_res.status_code == 200
        assert client.get("/predictions", headers=headers).json()["total"] == 0


def test_trusted_source_context_weighted_blend():
    with build_test_client()[0] as client:
        fake_db = FakeDatabase()
        api_main.app.state.db = fake_db

        class LowModelProbStub:
            loaded = True
            models = {"LR": object(), "DT": object(), "GBC": object(), "RFC": object()}

            def load(self):
                return True

            def predict_claim(self, text: str, title: str = ""):
                return {
                    "prediction": "Fake News",
                    "predicted_class": 0,
                    "confidence": 0.60,
                    "model_real_probability": 0.40,
                    "ml_reliability": 1.0,
                    "model_results": {k: "Fake News" for k in self.models},
                    "model_confidences": {k: 0.60 for k in self.models},
                }

        class TrustedVerifierStub:
            def verify(self, text: str, title: str = ""):
                return {
                    "claim_checked": "UK safety guidance",
                    "context_status": "SUPPORTED",
                    "context_match_score": 0.90,
                    "online_real_probability": 0.85,
                    "truth_classification": "LIKELY TRUE (1 context-matched trusted source)",
                    "confidence_score": 0.85,
                    "reasoning": "Context-matched in 1 trusted report (BBC).",
                    "trusted_evidence": [
                        {
                            "source": "BBC",
                            "title": "Official report",
                            "url": "https://www.bbc.com/news/1",
                            "date": "Today",
                            "stance": "supports",
                            "context_score": 0.90,
                        }
                    ],
                    "refuting_evidence": [],
                    "mismatched_sources": [],
                    "other_sources": [],
                }

        api_main.app.state.model_registry = LowModelProbStub()
        api_main.app.state.online_verifier = TrustedVerifierStub()

        uname = f"blend_{uuid.uuid4().hex[:6]}"
        client.post("/register", json={"username": uname, "email": f"{uname}@example.com", "password": "StrongPass123"})
        token = client.post("/token", data={"username": uname, "password": "StrongPass123"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        res = client.post(
            "/predict",
            headers=headers,
            json={
                "title": "UK Policy Update",
                "text": "The UK government published updated safety guidance on its official portal today.",
                "subject": "Politics",
                "run_online_check": True,
            },
        )
        assert res.status_code == 201
        body = res.json()
        # 68% from 1 context-matched trusted source (0.85) + 32% * 0.40 from models = 0.706 True
        assert body["prediction"] == "Not A Fake News"
        assert body["confidence"] == 0.706
        assert body["scoring_breakdown"]["context_status"] == "SUPPORTED"


def test_context_mismatch_rejects_false_corroboration():
    """Ensure unrelated death articles (e.g. wife's death) do NOT corroborate 'Nawaz Sharif Died'."""
    from verifier import NewsVerifier

    verifier = NewsVerifier(enable_llm_context=False)
    sample_articles = [
        {
            "source": "The Guardian",
            "source_url": "https://www.theguardian.com",
            "title": "Nawaz Sharif granted 12 hours' parole after wife's death",
            "snippet": "Former Pakistan PM attends funeral of Kulsoom Nawaz.",
            "url": "https://www.theguardian.com/world/2018",
            "date": "Wed, 12 Sep 2018 07:00:00 GMT",
            "query_kind": "claim",
            "is_trusted": True,
        },
        {
            "source": "BBC",
            "source_url": "https://www.bbc.com",
            "title": "Kulsoom Nawaz: Ex-Pakistan PM's wife dies in London",
            "snippet": "Wife of Nawaz Sharif dies after cancer treatment.",
            "url": "https://www.bbc.com/news/2018",
            "date": "Tue, 11 Sep 2018 07:00:00 GMT",
            "query_kind": "claim",
            "is_trusted": True,
        },
        {
            "source": "India Today",
            "source_url": "https://www.indiatoday.in",
            "title": "Shehbaz Sharif, Nawaz reach Doha to condole former Qatar emir's death",
            "snippet": "",
            "url": "https://www.indiatoday.in/world/2026",
            "date": "Mon, 13 Jul 2026 07:00:00 GMT",
            "query_kind": "claim",
            "is_trusted": False,
        },
    ]

    verifier._gather_multi_angle_evidence = lambda profile, primary_query: (sample_articles, None)
    online_out = verifier.verify("Nawaz Sharif Died")
    assert online_out["trusted_evidence"] == []
    assert online_out["context_status"] in {"CONTEXT_MISMATCH", "REFUTED"}
    assert online_out["online_real_probability"] < 0.25

    fused = api_main._compute_contextual_verdict(
        ml_output={
            "prediction": "Not A Fake News",
            "confidence": 0.54,
            "model_real_probability": 0.54,
            "raw_model_real_probability": 0.70,
            "ml_reliability": 0.20,
        },
        online_result=online_out,
    )
    assert fused["prediction"] == "Fake News"
    assert fused["confidence"] >= 0.70


def test_refutation_evidence_detects_hoax_with_curly_apostrophe():
    """Ensure NASA / fact-check refutations are never counted as supporting a flat-earth claim."""
    from verifier import NewsVerifier

    verifier = NewsVerifier(enable_llm_context=False)
    articles = [
        {
            "source": "NASA (.gov)",
            "source_url": "https://www.nasa.gov",
            "title": "How Do We Know the Earth Isn’t Flat? We Asked a NASA Expert",
            "snippet": "",
            "url": "https://www.nasa.gov/episode-53",
            "date": "Tue, 11 Mar 2025 07:00:00 GMT",
            "query_kind": "claim",
            "is_trusted": True,
        },
        {
            "source": "www.aap.com.au",
            "source_url": "https://www.aap.com.au",
            "title": "No, NASA didn't admit the earth is flat",
            "snippet": "Fact check: false social media claim.",
            "url": "https://www.aap.com.au/factcheck/1",
            "date": "Tue, 22 Jul 2025 07:00:00 GMT",
            "query_kind": "claim",
            "is_trusted": True,
        },
    ]
    verifier._gather_multi_angle_evidence = lambda profile, primary_query: (articles, None)
    online_out = verifier.verify("Earth is flat and NASA admitted it")
    assert online_out["context_status"] == "REFUTED"
    assert online_out["trusted_evidence"] == []
    assert len(online_out["refuting_evidence"]) == 2
    assert online_out["online_real_probability"] < 0.15


def test_core_action_and_living_status_matching():
    """Ensure death claims require death concepts (rejecting 'Imran Khan Adiala jail' non-death hits) and alive claims match Wikipedia."""
    from verifier import NewsVerifier

    verifier = NewsVerifier(enable_llm_context=False)
    jail_articles = [
        {
            "source": "Dawn",
            "source_url": "https://www.dawn.com",
            "title": "Imran Khan appears in Adiala jail court hearing today",
            "snippet": "Former PM Imran Khan attended proceedings in Adiala jail.",
            "url": "https://www.dawn.com/news/1",
            "date": "Mon, 21 Dec 2026 07:00:00 GMT",
            "query_kind": "claim",
            "is_trusted": True,
        }
    ]
    wiki_alive = {
        "title": "Imran Khan",
        "description": "Pakistani politician",
        "extract": "Imran Ahmed Khan Niazi (born 5 October 1952) is a Pakistani politician and former cricketer.",
        "url": "https://en.wikipedia.org/wiki/Imran_Khan",
    }
    verifier._gather_multi_angle_evidence = lambda profile, primary_query: (jail_articles, wiki_alive)

    death_out = verifier.verify("Imran Khan died in Adiala jail today")
    assert death_out["trusted_evidence"] == []
    assert death_out["context_status"] == "REFUTED"
    assert death_out["online_real_probability"] < 0.15

    alive_out = verifier.verify("Imran Khan is alive")
    assert alive_out["context_status"] == "SUPPORTED"
    assert len(alive_out["trusted_evidence"]) >= 1
    assert alive_out["online_real_probability"] >= 0.75


def test_lowercase_and_mother_death_traps_and_cache_determinism():
    """
    Ensure lowercase claims like 'nawaz sharif is dead' still extract the subject,
    reject mother/wife/other-person death articles (including 2018/2008 stale hits),
    and return deterministic results on repeated calls.
    """
    from verifier import NewsVerifier

    verifier = NewsVerifier(enable_llm_context=False, enable_cache=True)
    calls = {"n": 0}
    traps = [
        {
            "source": "The New York Times",
            "source_url": "https://www.nytimes.com",
            "title": "Kulsoom Nawaz, Wife of Jailed Former Pakistan Leader, Is Dead (Published 2018)",
            "snippet": "",
            "url": "https://www.nytimes.com/2018",
            "date": "Tue, 11 Sep 2018 07:00:00 GMT",
            "query_kind": "claim",
            "is_trusted": True,
        },
        {
            "source": "Dawn",
            "source_url": "https://www.dawn.com",
            "title": "Ex-PM Nawaz Sharif's mother Begum Shamim Akhtar passes away in London",
            "snippet": "Mother of Nawaz Sharif dies at 89.",
            "url": "https://www.dawn.com/news/2020",
            "date": "Sun, 22 Nov 2020 07:00:00 GMT",
            "query_kind": "claim",
            "is_trusted": True,
        },
        {
            "source": "NBC News",
            "source_url": "https://www.nbcnews.com",
            "title": "After Bhutto's death, Sharif steps forward",
            "snippet": "",
            "url": "https://www.nbcnews.com/2008",
            "date": "Fri, 04 Jan 2008 08:00:00 GMT",
            "query_kind": "claim",
            "is_trusted": True,
        },
    ]

    def fake_gather(profile, primary_query):
        calls["n"] += 1
        assert profile["entities"] == ["nawaz sharif"]
        return traps, None  # Simulate Wikipedia timeout/429 too

    verifier._gather_multi_angle_evidence = fake_gather

    out1 = verifier.verify("nawaz sharif is dead")
    assert out1["trusted_evidence"] == []
    assert out1["context_status"] == "CONTEXT_MISMATCH"
    assert out1["online_real_probability"] < 0.25

    # Repeat call must return identical cached result without flapping
    out2 = verifier.verify("Nawaz Sharif is dead.")
    assert out2["trusted_evidence"] == []
    assert out2["context_status"] == out1["context_status"]
    assert out2["online_real_probability"] == out1["online_real_probability"]

    out3 = verifier.verify("nawaz sharif is dead")
    assert out3 == out1
    assert calls["n"] == 2  # Cache hit on exact repeat ('nawaz sharif is dead')


def test_wikipedia_description_lifespan_confirms_historical_death_without_llm():
    """Ensure past-tense bio + description lifespan (e.g. Kulsoom Nawaz 1948-2018) confirms death even without LLM."""
    from verifier import NewsVerifier

    verifier = NewsVerifier(enable_llm_context=False, enable_cache=False)
    kulsoom_articles = [
        {
            "source": "BBC",
            "source_url": "https://www.bbc.com",
            "title": "Kulsoom Nawaz: Ex-Pakistan PM's wife dies in London",
            "snippet": "",
            "url": "https://www.bbc.com/news/1",
            "date": "Tue, 11 Sep 2018 07:00:00 GMT",
            "query_kind": "claim",
            "is_trusted": True,
        }
    ]
    wiki_kulsoom = {
        "title": "Kulsoom Nawaz",
        "description": "Pakistani politician (1948–2018)",
        "extract": "Kulsoom Nawaz Sharif was a Pakistani politician and the wife of three-time Prime Minister Nawaz Sharif.",
        "url": "https://en.wikipedia.org/wiki/Kulsoom_Nawaz",
    }
    verifier._gather_multi_angle_evidence = lambda profile, primary_query: (kulsoom_articles, wiki_kulsoom)
    out = verifier.verify("Kulsoom Nawaz died")
    assert out["context_status"] == "SUPPORTED"
    assert len(out["trusted_evidence"]) >= 2
    assert out["online_real_probability"] >= 0.85


def test_analyst_chat_requires_auth_and_replies():
    with build_test_client()[0] as client:
        fake_db = FakeDatabase()
        api_main.app.state.db = fake_db

        class AnalystStub:
            model_name = "gemini-3.5-flash-lite"

            def reply(self, **kwargs):
                return f"Verified '{kwargs['claim_title']}' with {kwargs['verdict']}."

        api_main.app.state.analyst_bot = AnalystStub()

        chat_payload = {
            "claim_title": "UK Policy Update",
            "claim_text": "The UK government published updated safety guidance on its official portal today.",
            "verdict": "Not A Fake News",
            "confidence": 0.85,
            "model_results": {"LR": "Not A Fake News"},
            "online_verification": {"trusted_evidence": [{"source": "BBC", "title": "Report", "url": "https://bbc.com"}]},
            "message": "Why was this marked true?",
            "history": [],
        }

        assert client.post("/analyst/chat", json=chat_payload).status_code == 401

        uname = f"chat_{uuid.uuid4().hex[:6]}"
        client.post("/register", json={"username": uname, "email": f"{uname}@example.com", "password": "StrongPass123"})
        token = client.post("/token", data={"username": uname, "password": "StrongPass123"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        res = client.post("/analyst/chat", headers=headers, json=chat_payload)
        assert res.status_code == 200
        assert res.json()["model"] == "gemini-3.5-flash-lite"
        assert "Not A Fake News" in res.json()["reply"]
