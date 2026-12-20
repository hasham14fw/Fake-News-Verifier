"""MongoDB connection manager, index setup, and dependency helpers."""

from datetime import datetime, timezone
import json
import logging
from typing import Optional

from fastapi import HTTPException, Request, status
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING

from config import ARTIFACTS_DIR, get_settings

logger = logging.getLogger(__name__)


def ensure_srv_dns_if_needed(mongo_uri: str) -> None:
    """
    Some Windows/ISP DNS servers drop UDP SRV lookups required by mongodb+srv:// URIs.
    If the default DNS resolver cannot resolve the SRV host quickly, switch dnspython
    to public DNS resolvers so Atlas connections succeed reliably.
    """
    if not mongo_uri.startswith("mongodb+srv://"):
        return

    try:
        from urllib.parse import urlparse
        import dns.resolver

        host = urlparse(mongo_uri).hostname
        if not host:
            return

        probe = dns.resolver.Resolver()
        probe.lifetime = 1.5
        try:
            probe.resolve(f"_mongodb._tcp.{host}", "SRV")
        except Exception:
            fallback = dns.resolver.Resolver(configure=False)
            fallback.nameservers = ["8.8.8.8", "1.1.1.1"]
            fallback.lifetime = 3.0
            dns.resolver.default_resolver = fallback
            logger.info("Switched dnspython SRV resolver to public DNS (8.8.8.8, 1.1.1.1).")
    except Exception as exc:
        logger.debug("SRV DNS pre-check skipped: %s", exc)


async def connect_to_mongo() -> tuple[Optional[AsyncIOMotorClient], Optional[AsyncIOMotorDatabase]]:
    """
    Open an async Motor client, verify connectivity with a ping, and ensure
    required indexes exist on users, predictions, and model_metrics collections.
    """
    settings = get_settings()
    ensure_srv_dns_if_needed(settings.mongo_uri)
    client = AsyncIOMotorClient(settings.mongo_uri, serverSelectionTimeoutMS=15000)
    try:
        await client.admin.command("ping")
        db = client[settings.mongo_db_name]

        # Enforce unique emails/usernames and index user/metric lookups.
        await db["users"].create_index([("email", ASCENDING)], unique=True)
        await db["users"].create_index([("username", ASCENDING)], unique=True)
        await db["predictions"].create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
        await db["model_metrics"].create_index([("evaluated_at", DESCENDING)])

        logger.info("Connected to MongoDB database '%s'.", settings.mongo_db_name)
        return client, db
    except Exception as exc:
        logger.error("MongoDB connection failed (%s): %s", settings.mongo_uri, exc)
        client.close()

        if settings.allow_inmemory_db_fallback:
            try:
                from mongomock_motor import AsyncMongoMockClient

                mock_client = AsyncMongoMockClient()
                mock_db = mock_client[settings.mongo_db_name]
                await mock_db["users"].create_index([("email", ASCENDING)], unique=True)
                await mock_db["users"].create_index([("username", ASCENDING)], unique=True)
                logger.warning(
                    "Falling back to in-memory mongomock-motor database for local demo. "
                    "Start MongoDB and set ALLOW_INMEMORY_DB_FALLBACK=false for persistent storage."
                )
                return mock_client, mock_db
            except Exception as mock_exc:
                logger.error("In-memory MongoDB fallback also failed: %s", mock_exc)

        return None, None


async def seed_metrics_if_empty(db: Optional[AsyncIOMotorDatabase]) -> None:
    """Populate MongoDB model_metrics from artifacts/metrics.json on first boot if empty."""
    if db is None:
        return

    metrics_file = ARTIFACTS_DIR / "metrics.json"
    if not metrics_file.exists():
        return

    existing_count = await db["model_metrics"].count_documents({})
    if existing_count > 0:
        return

    try:
        with open(metrics_file, "r", encoding="utf-8") as handle:
            report = json.load(handle)
        report["created_at"] = datetime.now(timezone.utc)
        await db["model_metrics"].insert_one(report)
        logger.info("Seeded initial model_metrics document from %s.", metrics_file)
    except Exception as exc:
        logger.warning("Failed to seed model_metrics from JSON artifact: %s", exc)


def get_db(request: Request) -> AsyncIOMotorDatabase:
    """FastAPI dependency returning the active MongoDB handle or raising 503 if unavailable."""
    db = getattr(request.app.state, "db", None)
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection is unavailable. Ensure MongoDB is running and MONGO_URI is valid.",
        )
    return db
