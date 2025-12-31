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

# Import connection settings and db object from the existing connection module
from app.database.connection import MONGO_URL, db as app_db

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Load environment variables (optional)
load_dotenv()

# --- Database Connection (Reused) ---
def get_db_connection():
    """Establishes connection to the MongoDB database using config from connection.py."""
    try:
        mongodb_uri = MONGO_URL
        db_name = app_db.name

        if not mongodb_uri:
            logging.error("MONGO_URL is not defined.")
            return None

        client = MongoClient(mongodb_uri)
        db = client[db_name]
        logging.info(f"Successfully connected to MongoDB database: {db_name}")
        client.admin.command('ping')
        return db
    except Exception as e:
        logging.error(f"Error connecting to MongoDB: {e}")
        return None

# --- Main Sync Function ---
def sync_users(db, csv_filepath):
    """Reads users from CSV and inserts missing ones into MongoDB."""

    # 1. Read CSV
    try:
        logging.info(f"Reading user data from CSV: {csv_filepath}")
        # Important: Specify dtype for potentially problematic columns if needed
        # Assuming standard CSV format from Supabase export
        users_df = pd.read_csv(csv_filepath)
        logging.info(f"Read {len(users_df)} users from CSV.")
        
        # Basic validation: Check for essential columns 'id' and 'email'
        if 'id' not in users_df.columns or 'email' not in users_df.columns:
             logging.error("CSV file must contain 'id' and 'email' columns.")
             return
        if 'created_at' not in users_df.columns:
            logging.warning("CSV missing 'created_at' column. New users will get current timestamp.")

    except FileNotFoundError:
        logging.error(f"Error: CSV file not found at {csv_filepath}")
        return
    except Exception as e:
        logging.error(f"Error reading or parsing CSV file: {e}")
        return

    # 2. Get existing Supabase IDs from MongoDB
    try:
        logging.info("Fetching existing supabase_ids from db.users...")
        existing_user_docs = list(db.users.find({}, {"_id": 0, "supabase_id": 1}))
        existing_supabase_ids = {user['supabase_id'] for user in existing_user_docs if 'supabase_id' in user}
        logging.info(f"Found {len(existing_supabase_ids)} existing users in db.users.")
    except Exception as e:
        logging.error(f"Error fetching existing users from MongoDB: {e}")
        return

    # 3. Iterate and insert missing users
    users_to_insert = []
    users_processed = 0
    users_skipped = 0
    users_added = 0

    logging.info("Comparing CSV users with existing DB users...")
    for index, row in users_df.iterrows():
        supabase_id = row['id']
        email = row['email']
        
        # Simple check for valid-looking UUID and email (optional but recommended)
        if not isinstance(supabase_id, str) or len(supabase_id) < 30: # Basic UUID check
            logging.warning(f"Skipping row {index + 2}: Invalid or missing 'id': {supabase_id}")
            users_skipped += 1
            continue
        if not isinstance(email, str) or '@' not in email:
            logging.warning(f"Skipping row {index + 2} (User ID: {supabase_id}): Invalid or missing 'email': {email}")
            users_skipped += 1
            continue

        users_processed += 1
        if supabase_id not in existing_supabase_ids:
            logging.info(f"Found missing user: ID={supabase_id}, Email={email}. Preparing for insertion.")
            
            # Try to parse created_at from CSV, default to now if missing/invalid
            created_at_str = row.get('created_at')
            created_at_dt = datetime.now(timezone.utc)
            if pd.notna(created_at_str):
                try:
                    # Attempt parsing common formats, adjust as needed for your CSV
                    created_at_dt = pd.to_datetime(created_at_str).replace(tzinfo=timezone.utc)
                except Exception as parse_err:
                    logging.warning(f"Could not parse created_at '{created_at_str}' for user {supabase_id}. Using current time. Error: {parse_err}")
            
            # Construct the new user document based on db.users schema
            new_user_doc = {
                "supabase_id": supabase_id,
                "email": email,
                # Use email prefix as username or generate one if needed
                "username": email.split('@')[0] + f"_{supabase_id[:4]}", 
                "name": "", # Default empty name
                "created_at": created_at_dt.isoformat(), 
                "password": None,
                "diagnostic_test_completed": False,
                "study_log": [],
                "preferences": {
                    "mode": "Learn",
                    "ai_assistance": True
                }
                # Add other fields from your specific db.users schema if they 
                # have required defaults or are necessary for app function.
            }
            users_to_insert.append(new_user_doc)
            users_added += 1
        # else: User already exists, do nothing

    logging.info(f"Comparison complete. Processed: {users_processed}, Skipped: {users_skipped}, To Add: {users_added}")

    # 4. Bulk insert new users if any
    if users_to_insert:
        logging.info(f"Attempting to insert {len(users_to_insert)} new users into db.users...")
        try:
            result = db.users.insert_many(users_to_insert, ordered=False) # ordered=False continues on error
            logging.info(f"Successfully inserted {len(result.inserted_ids)} new users.")
        except Exception as e:
            # Note: insert_many with ordered=False might partially succeed.
            # More sophisticated error handling could check the BulkWriteError details.
            logging.error(f"Error during bulk insertion: {e}")
            logging.warning("Some users might not have been inserted.")
    else:
        logging.info("No new users needed to be added.")

# --- Main Execution ---
if __name__ == "__main__":
    logging.info("Starting user sync script.")
    
    # Define the path to the CSV file relative to this script
    csv_filename = "users.csv" # Assuming it's in the same directory
    script_dir = os.path.dirname(os.path.abspath(__file__))
    csv_file_path = os.path.join(script_dir, csv_filename)
    
    db = get_db_connection()

    if db is not None:
        sync_users(db, csv_file_path)
    else:
        logging.error("Failed to connect to database. Exiting.")

    logging.info("User sync script finished.") 