from pymongo import IndexModel, ASCENDING
from datetime import datetime, timedelta, timezone
from app.database.connection import db

def init_indexes():
    """Initialize database indexes"""
    blacklisted_tokens = db['blacklisted_tokens']
    
    blacklisted_tokens.create_index([
        ("user_id", ASCENDING),
        ("blacklisted_at", ASCENDING)
    ])
    
    # Create TTL index to automatically remove expired tokens
    blacklisted_tokens.create_index(
        "blacklisted_at",
        expireAfterSeconds=60 * 60 * 24 * 7  # 7 days
    )

def cleanup_expired_tokens():
    blacklisted_tokens = db['blacklisted_tokens']
    expired_before = datetime.now(timezone.utc) - timedelta(days=7)
    
    blacklisted_tokens.delete_many({
        "blacklisted_at": {"$lt": expired_before}
    }) 