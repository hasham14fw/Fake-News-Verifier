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


def test_trusted_source_50_50_confidence_blend():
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
                    "model_results": {k: "Fake News" for k in self.models},
                    "model_confidences": {k: 0.60 for k in self.models},
                }

        class TrustedVerifierStub:
            def verify(self, text: str):
                return {
                    "claim_checked": "BBC UK announcement",
                    "truth_classification": "LIKELY TRUE (Found in 1 authentic source)",
                    "confidence_score": 0.85,
                    "reasoning": "Corroborated by 1 authentic report(s): BBC.",
                    "trusted_evidence": [{"source": "BBC", "title": "Official report", "url": "https://www.bbc.com/news/1", "date": "Today"}],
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
        # 50% from trusted source + 50% * 0.40 from models = 0.70 True
        assert body["prediction"] == "Not A Fake News"
        assert body["confidence"] == 0.70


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
