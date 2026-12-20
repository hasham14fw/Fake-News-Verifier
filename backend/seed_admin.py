"""Utility script to create or promote an administrator account in MongoDB."""

import argparse
from datetime import datetime, timezone

from pymongo import MongoClient

from auth import hash_password
from config import get_settings
from database import ensure_srv_dns_if_needed


def seed_admin(username: str, email: str, password: str) -> None:
    """Insert a new admin user or promote an existing user with matching username/email."""
    settings = get_settings()
    ensure_srv_dns_if_needed(settings.mongo_uri)
    client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=8000)
    db = client[settings.mongo_db_name]

    existing = db["users"].find_one({"$or": [{"username": username}, {"email": email.lower()}]})
    if existing:
        db["users"].update_one(
            {"_id": existing["_id"]},
            {"$set": {"role": "admin", "hashed_password": hash_password(password)}},
        )
        print(f"Updated existing account '{existing['username']}' to role='admin'.")
    else:
        db["users"].insert_one(
            {
                "username": username,
                "email": email.lower(),
                "hashed_password": hash_password(password),
                "role": "admin",
                "created_at": datetime.now(timezone.utc),
            }
        )
        print(f"Created new admin account '{username}' ({email.lower()}).")

    client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create or promote an admin user in MongoDB.")
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    args = parser.parse_args()
    seed_admin(args.username, args.email, args.password)
