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
import logging
from dotenv import load_dotenv
from bson import ObjectId # Import ObjectId if needed for IDs

# Import connection settings and db object from the existing connection module
from app.database.connection import MONGO_URL, db as app_db

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Load environment variables (optional, might be useful)
load_dotenv()

# --- Database Connection (Reused from usage_log.py / hint_log.py) ---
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
    """Fetches all non-anonymous users and returns a map of supabase_id to email."""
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

def fetch_topic_mastery(db):
    """Fetches all topic mastery data."""
    logging.info("Fetching topic mastery data...")
    try:
        # Fetch all documents from the topic_mastery_data collection
        mastery_data = list(db.topic_mastery_data.find({}))
        logging.info(f"Fetched {len(mastery_data)} topic mastery records.")
        return mastery_data
    except Exception as e:
        logging.error(f"Error fetching topic mastery data: {e}")
        return []

# --- Main Processing Function ---
def generate_topic_mastery_log(db):
    """Fetches topic mastery and user data, flattens it, and returns a DataFrame."""
    user_map = fetch_users(db)
    topic_mastery_list = fetch_topic_mastery(db)

    if not user_map:
        logging.warning("No users found or error fetching users. Cannot map emails.")
        # Proceeding, but emails might be 'N/A'

    if not topic_mastery_list:
        logging.warning("No topic mastery data found. Log will be empty.")
        return pd.DataFrame()

    output_data = []
    logging.info("Processing and structuring topic mastery data...")
    for user_mastery in topic_mastery_list:
        user_id = user_mastery.get("user_id")
        user_email = user_map.get(user_id, "N/A") # Get email from map

        for guide in user_mastery.get("study_guides", []):
            guide_id = guide.get("study_guide_id")
            guide_title = guide.get("study_guide_title")
            guide_type = guide.get("guide_type")

            for topic in guide.get("topics", []):
                topic_title = topic.get("topic_title")
                accuracy = topic.get("accuracy")
                mastered = topic.get("mastered")
                last_updated_dt = topic.get("last_updated")
                tests_attempted = topic.get("tests_attempted")

                # Format timestamp
                timestamp_iso = None
                if isinstance(last_updated_dt, datetime):
                    timestamp_iso = last_updated_dt.isoformat()
                elif isinstance(last_updated_dt, str):
                     try:
                         parsed_dt = datetime.fromisoformat(last_updated_dt.replace('Z', '+00:00'))
                         timestamp_iso = parsed_dt.isoformat()
                     except ValueError:
                          logging.warning(f"Could not parse last_updated timestamp string for user {user_id}, topic {topic_title}: {last_updated_dt}")
                          timestamp_iso = last_updated_dt # Keep original string

                output_data.append({
                    "user_id": user_id,
                    "user_email": user_email,
                    "study_guide_id": guide_id,
                    "study_guide_title": guide_title,
                    "guide_type": guide_type,
                    "topic_title": topic_title,
                    "topic_accuracy": accuracy,
                    "topic_mastered": mastered,
                    "topic_last_updated": timestamp_iso,
                    "tests_attempted": tests_attempted
                    # Add other fields from topic if needed
                })

    if not output_data:
        logging.warning("No topic mastery data could be structured. Returning empty DataFrame.")
        return pd.DataFrame()

    # Define columns explicitly for clarity
    columns = [
        "user_id", "user_email", "study_guide_id", "study_guide_title",
        "guide_type", "topic_title", "topic_accuracy", "topic_mastered",
        "topic_last_updated", "tests_attempted"
    ]
    df = pd.DataFrame(output_data, columns=columns)
    return df

# --- Main Execution ---
if __name__ == "__main__":
    logging.info("Starting topic mastery log generation script.")
    db = get_db_connection()

    if db is not None:
        mastery_df = generate_topic_mastery_log(db)

        if not mastery_df.empty:
            # Save CSV in the same directory as the script
            script_dir = os.path.dirname(os.path.abspath(__file__))
            output_filename = os.path.join(script_dir, "topic_mastery_log.csv") # Define output filename
            try:
                mastery_df.to_csv(output_filename, index=False)
                logging.info(f"Successfully generated topic mastery log: {output_filename}")
            except Exception as e:
                logging.error(f"Error writing CSV file: {e}")
        else:
            logging.warning("No topic mastery data generated. CSV file not created.")
    else:
        logging.error("Failed to connect to database. Exiting.")

    logging.info("Script finished.")
