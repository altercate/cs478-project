import os
import sys

# Ensure project root is in path
script_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(os.path.dirname(script_dir))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import pandas as pd
from pymongo import MongoClient
from datetime import datetime, timezone
from collections import defaultdict
import logging
from dotenv import load_dotenv
from bson import ObjectId # Import ObjectId if needed for IDs

# Import connection settings and db object from the existing connection module
from app.database.connection import MONGO_URL, db as app_db

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Load environment variables (optional, might be useful)
load_dotenv()

# --- Database Connection (Reused from usage_log.py) ---
def get_db_connection():
    """Establishes connection to the MongoDB database using config from connection.py."""
    try:
        mongodb_uri = MONGO_URL
        db_name = app_db.name

        if not mongodb_uri:
            logging.error("MONGO_URL is not defined (check connection.py or environment variables).")
            return None

        client = MongoClient(mongodb_uri)
        db = client[db_name]
        logging.info(f"Successfully connected to MongoDB database: {db_name}")
        client.admin.command('ping')
        return db
    except Exception as e:
        logging.error(f"Error connecting to MongoDB: {e}")
        return None

# --- Data Fetching Functions ---
def fetch_users(db):
    """Fetches all non-anonymous users (Reused from usage_log.py)."""
    logging.info("Fetching users...")
    try:
        query = {
            "supabase_id": {"$exists": True, "$ne": None, "$not": {"$regex": "^anon_"}}
        }
        users = list(db.users.find(query, {"_id": 0, "supabase_id": 1, "email": 1})) # Fetch only needed fields
        logging.info(f"Fetched {len(users)} users.")
        # Create a direct map from supabase_id to email
        user_map = {user["supabase_id"]: user.get("email", "N/A") for user in users if "supabase_id" in user}
        return user_map
    except Exception as e:
        logging.error(f"Error fetching users: {e}")
        return {}

def fetch_all_hints(db):
    """Fetches all hint generation records."""
    # !!! IMPORTANT: This assumes 'hints' collection has a 'user_id' field.
    # Adjust query/logic if user association is different.
    logging.info("Fetching all hints...")
    try:
        # Assuming 'user_id' exists. If not, this query needs modification.
        query = {"user_id": {"$exists": True, "$ne": None}}
        hints = list(db.hints.find(query)) # Fetch all fields for now
        logging.info(f"Fetched {len(hints)} hint records.")
        return hints
    except Exception as e:
        logging.error(f"Error fetching hints: {e}")
        if "user_id" in str(e):
             logging.warning("Could not query hints by 'user_id'. Ensure 'hints' collection has 'user_id' or adjust fetching logic.")
        return []

# --- Main Processing Function ---
def generate_hint_log(db):
    """Fetches hints and user data, maps them, and returns a DataFrame."""
    user_map = fetch_users(db)
    hints = fetch_all_hints(db)

    if not user_map:
        logging.warning("No users found or error fetching users. Cannot map emails to hints.")
        # Decide whether to proceed without emails or stop
        # Proceeding, but emails will be 'N/A' for users not in the map

    if not hints:
        logging.warning("No hints found or error fetching hints. Log will be empty.")
        return pd.DataFrame()

    output_data = []
    logging.info("Processing and structuring hint data...")
    for hint in hints:
        user_id = hint.get("user_id") # Assumes user_id field exists
        user_email = user_map.get(user_id, "N/A") # Get email from map

        # Convert ObjectId to string for CSV compatibility
        hint_id = str(hint.get("_id")) if hint.get("_id") else None

        # Safely get nested source_context fields
        source_context = hint.get("source_context", {})
        topic = source_context.get("topic")
        source_page = source_context.get("source_page")

        # Format timestamp if it exists
        created_at = hint.get("created_at")
        timestamp_iso = None
        if isinstance(created_at, datetime):
            timestamp_iso = created_at.isoformat()
        elif isinstance(created_at, str):
             # Basic check if it's already ISO format (might need refinement)
             if 'T' in created_at and ('Z' in created_at or '+' in created_at or '-' in created_at[10:]):
                  timestamp_iso = created_at
             else:
                  logging.warning(f"Hint {hint_id}: created_at is a string but not recognized ISO format: {created_at}")
        
        output_data.append({
            "hint_id": hint_id,
            "user_id": user_id,
            "user_email": user_email,
            "test_id": hint.get("test_id"),
            "question_id": hint.get("question_id"),
            "hint_text": hint.get("hint"),
            "created_at": timestamp_iso,
            "topic": topic,
            "source_page": source_page
            # Add other fields from hint or source_context if needed
        })

    if not output_data:
        logging.warning("No hint data could be structured. Returning empty DataFrame.")
        return pd.DataFrame()

    return pd.DataFrame(output_data)

# --- Main Execution ---
if __name__ == "__main__":
    logging.info("Starting hint generation log script.")
    db = get_db_connection()

    if db is not None:
        hint_df = generate_hint_log(db)

        if not hint_df.empty:
            # Save CSV in the same directory as the script
            script_dir = os.path.dirname(os.path.abspath(__file__))
            output_filename = os.path.join(script_dir, "hint_generation_log.csv")
            try:
                hint_df.to_csv(output_filename, index=False)
                logging.info(f"Successfully generated hint log: {output_filename}")
            except Exception as e:
                logging.error(f"Error writing CSV file: {e}")
        else:
            logging.warning("No hint data generated. CSV file not created.")
    else:
        logging.error("Failed to connect to database. Exiting.")

    logging.info("Script finished.") 