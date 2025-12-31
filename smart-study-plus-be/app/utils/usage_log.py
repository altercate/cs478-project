import os
import sys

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
from bson import ObjectId # Import ObjectId

# Import connection settings from the existing connection module
from app.database.connection import MONGO_URL, db as app_db # Use db directly or just the name

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Load environment variables from .env file if it exists (might be useful for other things)
load_dotenv() 

# --- Database Connection ---
def get_db_connection():
    """Establishes connection to the MongoDB database using config from connection.py."""
    try:
        # Use MONGO_URL from connection.py (includes default)
        mongodb_uri = MONGO_URL 
        # Use the database name from the imported db object
        db_name = app_db.name 

        if not mongodb_uri:
            # This case might not happen if MONGO_URL has a default, but keep for safety
            logging.error("MONGO_URL is not defined (check connection.py or environment variables).")
            return None

        client = MongoClient(mongodb_uri)
        # Get the specific database instance using the name
        db = client[db_name]
        logging.info(f"Successfully connected to MongoDB database: {db_name} using URI from connection.py")
        # Optional: Test connection
        client.admin.command('ping') 
        return db
    except Exception as e:
        logging.error(f"Error connecting to MongoDB using config from connection.py: {e}")
        return None

# --- Data Fetching Functions ---
def fetch_users(db):
    """Fetches all non-anonymous users."""
    logging.info("Fetching users...")
    try:
        # Filter out users without supabase_id or anonymous users
        query = {
            "supabase_id": {"$exists": True, "$ne": None, "$not": {"$regex": "^anon_"}}
        }
        users = list(db.users.find(query, {"_id": 1, "supabase_id": 1, "email": 1}))
        logging.info(f"Fetched {len(users)} users.")
        return users
    except Exception as e:
        logging.error(f"Error fetching users: {e}")
        return []

def fetch_submissions(db):
    """Fetches all test submissions."""
    logging.info("Fetching test submissions...")
    try:
        submissions = list(db.test_submissions.find({}))
        logging.info(f"Fetched {len(submissions)} test submissions.")
        return submissions
    except Exception as e:
        logging.error(f"Error fetching submissions: {e}")
        return []

def fetch_hints(db):
    """Fetches all hint generation records."""
    # !!! IMPORTANT: This assumes 'hints' collection has a 'user_id' field.
    # Adjust query if user association is handled differently.
    logging.info("Fetching hints...")
    try:
        # Assuming 'user_id' exists in the hints collection.
        # Add error handling or adjustments if 'user_id' is not directly available.
        query = {"user_id": {"$exists": True, "$ne": None}} 
        hints = list(db.hints.find(query))
        logging.info(f"Fetched {len(hints)} hint records.")
        return hints
    except Exception as e:
        logging.error(f"Error fetching hints: {e}")
        # Consider specific error handling, e.g., if 'user_id' field is missing
        if "user_id" in str(e):
             logging.warning("Could not query hints by 'user_id'. Ensure the 'hints' collection has a 'user_id' field or adjust the fetching logic.")
        return []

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

# --- Calculation Functions ---
def calculate_time_spent(submissions):
    """Calculates time spent per user per day from submission attempts."""
    logging.info("Calculating time spent...")
    time_data = defaultdict(lambda: defaultdict(float))

    for sub in submissions:
        user_id = sub.get("user_id")
        submitted_at_dt = sub.get("submitted_at")

        if not user_id or not submitted_at_dt or not isinstance(submitted_at_dt, datetime):
            # Ensure submitted_at is a datetime object before getting the date
            # logging.warning(f"Skipping submission due to missing user_id or invalid submitted_at: {sub.get('_id')}")
            continue
        
        # Convert submitted_at to date string (YYYY-MM-DD)
        try:
            submission_date = submitted_at_dt.strftime('%Y-%m-%d')
        except AttributeError:
             # logging.warning(f"Skipping submission due to invalid submitted_at format: {sub.get('_id')}")
            continue # Skip if submitted_at is not a datetime object

        # Sum time_taken from all attempts within the submission
        total_time_for_submission = 0
        for attempt in sub.get("attempts", []):
            time_taken = attempt.get("time_taken")
            if isinstance(time_taken, (int, float)):
                total_time_for_submission += time_taken
        
        if total_time_for_submission > 0:
             time_data[user_id][submission_date] += total_time_for_submission

    logging.info(f"Finished calculating time spent for {len(time_data)} users.")
    return time_data

def calculate_completion_metrics(submissions):
    """Calculates completion percentages for tests, topics, chapters, sections."""
    logging.info("Calculating completion metrics...")
    test_completion = []
    # Structure: {user_id: {guide_id: {topic_title: [accuracies]}}} 
    topic_completion = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    # Structure: {user_id: {guide_id: {chapter_title: {section_title: [accuracies]}}}}
    section_completion = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(list))))
    # Chapter completion can be derived or aggregated later if needed
    # chapter_completion = defaultdict(lambda: defaultdict(list))

    for sub in submissions:
        user_id = sub.get("user_id")
        accuracy = sub.get("accuracy")
        submitted_at_dt = sub.get("submitted_at")
        guide_id = sub.get("study_guide_id")
        chapter_title = sub.get("chapter_title")
        section_title = sub.get("section_title")
        test_id = sub.get("test_id")
        submission_id = sub.get("_id")

        # Basic validation
        if user_id is None or accuracy is None or submitted_at_dt is None:
            # logging.warning(f"Skipping submission due to missing user_id, accuracy, or timestamp: {submission_id}")
            continue
        
        # Ensure accuracy is a number
        if not isinstance(accuracy, (int, float)):
            # logging.warning(f"Skipping submission due to non-numeric accuracy: {submission_id}")
            continue
            
        # Ensure timestamp is valid datetime for reporting
        timestamp_iso = None
        if isinstance(submitted_at_dt, datetime):
            timestamp_iso = submitted_at_dt.isoformat()
        else:
            # logging.warning(f"Using current time as timestamp for submission with invalid date: {submission_id}")
            timestamp_iso = datetime.now(timezone.utc).isoformat()
            
        # Convert ObjectId to string if necessary for IDs
        if isinstance(submission_id, ObjectId):
            submission_id = str(submission_id)
            
        # 1. Test Completion (Individual Submission Accuracy)
        test_completion.append({
            "user_id": user_id,
            "submission_id": submission_id,
            "test_id": test_id,
            "study_guide_id": guide_id,
            "study_guide_title": sub.get("study_guide_title"), # Include title if available
            "chapter_title": chapter_title,
            "section_title": section_title,
            "accuracy": accuracy,
            "timestamp": timestamp_iso
        })

        # 2. Differentiate between Book and Slide guides for aggregation
        # Using chapter_title == "All Topics" as the indicator for slides based guides
        is_slides_guide = chapter_title == "All Topics" 

        if guide_id and section_title: # Need guide and section/topic title for aggregation
            if is_slides_guide:
                # 3. Topic Completion (Slides)
                # Use section_title as the topic identifier for slides
                topic_completion[user_id][guide_id][section_title].append(accuracy)
            elif chapter_title: # Requires chapter_title for book structure
                # 4. Section Completion (Books)
                section_completion[user_id][guide_id][chapter_title][section_title].append(accuracy)
            # else: Handle cases without chapter_title if necessary

    logging.info(f"Finished calculating completion metrics. Found {len(test_completion)} individual test records.")
    # Chapter completion can be aggregated from section_completion if needed later
    return test_completion, topic_completion, section_completion #, chapter_completion

def calculate_hints_generated(hints):
    """Calculates the number of hints generated per user per day."""
    logging.info("Calculating hints generated...")
    hint_data = defaultdict(lambda: defaultdict(int))

    for hint in hints:
        user_id = hint.get("user_id") # Assumes user_id exists in hint document
        created_at_dt = hint.get("created_at")

        if not user_id or not created_at_dt:
            # logging.warning(f"Skipping hint due to missing user_id or created_at: {hint.get('_id')}")
            continue
        
        # Ensure created_at is a datetime object
        if not isinstance(created_at_dt, datetime):
             # Try parsing if it's a string (e.g., ISO format)
             if isinstance(created_at_dt, str):
                 try:
                     # Attempt ISO format parsing, make timezone-aware if needed
                     created_at_dt = datetime.fromisoformat(created_at_dt.replace('Z', '+00:00'))
                     if created_at_dt.tzinfo is None:
                         created_at_dt = created_at_dt.replace(tzinfo=timezone.utc) # Assume UTC if no timezone
                 except ValueError:
                     # logging.warning(f"Skipping hint {hint.get('_id')} due to unparsable created_at string: {created_at_dt}")
                     continue
             else:
                # logging.warning(f"Skipping hint {hint.get('_id')} due to invalid created_at type: {type(created_at_dt)}")
                continue

        # Convert created_at to date string (YYYY-MM-DD)
        try:
            # Ensure it's timezone-aware before converting if necessary (depends on storage)
            hint_date = created_at_dt.strftime('%Y-%m-%d')
        except AttributeError:
            # Should not happen after the checks above, but included for safety
             # logging.warning(f"Skipping hint due to invalid created_at format after checks: {hint.get('_id')}")
            continue

        hint_data[user_id][hint_date] += 1 # Increment hint count for the user on that day

    logging.info(f"Finished calculating hints generated for {len(hint_data)} users.")
    return hint_data

# --- Main Processing Function ---
def generate_usage_log(db):
    """Fetches data, calculates metrics, and returns a DataFrame."""
    users = fetch_users(db)
    submissions = fetch_submissions(db)
    hints = fetch_hints(db) # Fetch hints
    topic_mastery_list = fetch_topic_mastery(db) # Fetch topic mastery

    if not users:
        logging.warning("No users found. Cannot generate usage log.")
        return pd.DataFrame()
        
    if not submissions:
        logging.warning("No submissions found. Some metrics might be empty.")
        # We can still proceed if we want to log users even without submissions, 
        # but the current logic relies on submissions for metrics.
        # For now, let's return empty if no submissions, as metrics depend on them.
        return pd.DataFrame()

    user_map = {user["supabase_id"]: user.get("email", "N/A") for user in users if "supabase_id" in user}
    
    # Calculate metrics
    time_spent_data = calculate_time_spent(submissions)
    # Adjusted to only receive 3 return values from the modified function
    test_completion, topic_completion, section_completion = calculate_completion_metrics(submissions)
    hint_generated_data = calculate_hints_generated(hints) # Calculate hint counts

    # --- Structure Data for DataFrame ---
    # Define all potential columns to ensure consistency
    all_columns = [
        "user_id", "user_email", "timestamp", "metric_type",
        "study_guide_id", "study_guide_title", "chapter_title", "section_title",
        "test_id", "submission_id", "value", "mastered_status" # Add mastered_status
    ]
    output_data = []

    # 1. Process Time Spent
    logging.info("Structuring time spent data...")
    for user_id, daily_times in time_spent_data.items():
        user_email = user_map.get(user_id, "N/A")
        if user_email == "N/A": # Skip if user details not found in user_map (e.g., user deleted but submissions remain)
            # logging.warning(f"Skipping time spent for user_id {user_id} as user details not found.")
            continue
        for date_str, total_seconds in daily_times.items():
            output_data.append({
                "user_id": user_id,
                "user_email": user_email,
                "timestamp": f"{date_str}T00:00:00Z", # Representing the whole day
                "metric_type": "time_spent_daily",
                "study_guide_id": None,
                "study_guide_title": None,
                "chapter_title": None,
                "section_title": None, 
                "test_id": None,
                "submission_id": None,
                "value": round(total_seconds / 3600, 2), # Convert seconds to hours
                "mastered_status": None # Add None for this column
            })

    # 2. Process Test Completion (Accuracy)
    logging.info("Structuring test completion data...")
    for record in test_completion:
        user_id = record.get("user_id")
        user_email = user_map.get(user_id, "N/A")
        if user_email == "N/A":
             # logging.warning(f"Skipping test completion for user_id {user_id} / submission {record.get('submission_id')} as user details not found.")
            continue
        output_data.append({
            "user_id": user_id,
            "user_email": user_email,
            "timestamp": record.get("timestamp"), 
            "metric_type": "test_accuracy",
            "study_guide_id": record.get("study_guide_id"),
            "study_guide_title": record.get("study_guide_title"),
            "chapter_title": record.get("chapter_title"),
            "section_title": record.get("section_title"), 
            "test_id": record.get("test_id"),
            "submission_id": record.get("submission_id"),
            "value": record.get("accuracy"),
            "mastered_status": None # Add None for this column
         })

    # 3. Process Topic Completion (Slides)
    logging.info("Structuring topic completion data...")
    for user_id, guide_data in topic_completion.items():
        user_email = user_map.get(user_id, "N/A")
        if user_email == "N/A":
            # logging.warning(f"Skipping topic completion for user_id {user_id} as user details not found.")
            continue
        for guide_id, topic_data in guide_data.items():
            for topic_title, accuracies in topic_data.items():
                 if accuracies:
                     avg_accuracy = sum(accuracies) / len(accuracies)
                     output_data.append({
                         "user_id": user_id,
                         "user_email": user_email,
                         "timestamp": datetime.now(timezone.utc).isoformat(), # Use current time for aggregated metric
                         "metric_type": "topic_accuracy",
                         "study_guide_id": guide_id,
                         "study_guide_title": None, # TODO: Fetch guide title if needed
                         "chapter_title": "All Topics", # Indicator for slides
                         "section_title": topic_title, 
                         "test_id": None,
                         "submission_id": None,
                         "value": round(avg_accuracy, 2),
                         "mastered_status": None # Add None for this column
                     })

    # 4. Process Section Completion (Books)
    logging.info("Structuring section completion data...")
    for user_id, guide_data in section_completion.items():
        user_email = user_map.get(user_id, "N/A")
        if user_email == "N/A":
            # logging.warning(f"Skipping section completion for user_id {user_id} as user details not found.")
            continue
        for guide_id, chapter_data in guide_data.items():
            for chapter_title, section_data in chapter_data.items():
                 for section_title, accuracies in section_data.items():
                     if accuracies:
                         avg_accuracy = sum(accuracies) / len(accuracies)
                         output_data.append({
                            "user_id": user_id,
                            "user_email": user_email,
                            "timestamp": datetime.now(timezone.utc).isoformat(), # Use current time for aggregated metric
                            "metric_type": "section_accuracy",
                            "study_guide_id": guide_id,
                            "study_guide_title": None, # TODO: Fetch if needed
                            "chapter_title": chapter_title,
                            "section_title": section_title, 
                            "test_id": None,
                            "submission_id": None,
                            "value": round(avg_accuracy, 2),
                            "mastered_status": None # Add None for this column
                         })

    # 5. Process Hints Generated
    logging.info("Structuring hints generated data...")
    for user_id, daily_counts in hint_generated_data.items():
        user_email = user_map.get(user_id, "N/A")
        if user_email == "N/A":
             # logging.warning(f"Skipping hints generated for user_id {user_id} as user details not found.")
             continue
        for date_str, count in daily_counts.items():
            output_data.append({
                "user_id": user_id,
                "user_email": user_email,
                "timestamp": f"{date_str}T00:00:00Z", # Representing the whole day
                "metric_type": "hint_generated_daily",
                "study_guide_id": None,
                "study_guide_title": None,
                "chapter_title": None,
                "section_title": None,
                "test_id": None,
                "submission_id": None,
                "value": count, # Number of hints generated
                "mastered_status": None # Add None for this column
            })

    # 6. Process Topic Mastery Status
    logging.info("Structuring topic mastery status data...")
    for user_mastery in topic_mastery_list:
        user_id = user_mastery.get("user_id")
        user_email = user_map.get(user_id, "N/A")
        if user_email == "N/A":
            # logging.warning(f"Skipping topic mastery for user_id {user_id} as user details not found.")
            continue

        for guide in user_mastery.get("study_guides", []):
            guide_id = guide.get("study_guide_id")
            guide_title = guide.get("study_guide_title")
            guide_type = guide.get("guide_type") # 'slides' or 'book'

            for topic in guide.get("topics", []):
                topic_title = topic.get("topic_title")
                accuracy = topic.get("accuracy")
                mastered = topic.get("mastered")
                last_updated_dt = topic.get("last_updated") # Expecting datetime or ISO string

                # Format timestamp
                timestamp_iso = None
                if isinstance(last_updated_dt, datetime):
                    timestamp_iso = last_updated_dt.isoformat()
                elif isinstance(last_updated_dt, str):
                     try:
                         # Attempt to parse if it's a string, handle potential errors
                         parsed_dt = datetime.fromisoformat(last_updated_dt.replace('Z', '+00:00'))
                         timestamp_iso = parsed_dt.isoformat()
                     except ValueError:
                          # logging.warning(f"Could not parse last_updated timestamp string for user {user_id}, topic {topic_title}: {last_updated_dt}")
                          timestamp_iso = last_updated_dt # Keep original string if parsing fails

                # Map topic_title to section_title for consistency
                # Chapter title is None for slides, could be 'All Topics' or similar if needed? Let's keep it None for now.
                current_chapter_title = None
                current_section_title = topic_title

                output_data.append({
                    "user_id": user_id,
                    "user_email": user_email,
                    "timestamp": timestamp_iso, # When the mastery status was last updated
                    "metric_type": "topic_mastery_status",
                    "study_guide_id": guide_id,
                    "study_guide_title": guide_title,
                    "chapter_title": current_chapter_title, # None for slides, potentially needs logic for books if schema differs
                    "section_title": current_section_title,
                    "test_id": None,
                    "submission_id": None,
                    "value": accuracy, # Using 'value' for the accuracy score
                    "mastered_status": mastered # Store the boolean mastered status
                })

    # Make sure the DataFrame creation uses the final output_data and defined columns
    if not output_data:
        logging.warning("No data structured for output. Returning empty DataFrame.")
        return pd.DataFrame()

    # Create DataFrame with explicit columns to handle potentially missing ones
    df = pd.DataFrame(output_data)
    # Reindex to ensure all columns are present, filling missing with None or NaN
    df = df.reindex(columns=all_columns) 
    return df

# --- Main Execution ---
if __name__ == "__main__":
    logging.info("Starting usage log generation script.")
    db = get_db_connection()

    if db is not None: # Check if the connection was successful
        usage_df = generate_usage_log(db)

        if not usage_df.empty:
            # Determine the directory of the current script
            script_dir = os.path.dirname(os.path.abspath(__file__))
            output_filename = os.path.join(script_dir, "usage_log_new_mastery.csv") # Construct full path
            try:
                usage_df.to_csv(output_filename, index=False)
                logging.info(f"Successfully generated usage log: {output_filename}")
            except Exception as e:
                logging.error(f"Error writing CSV file: {e}")
        else:
            logging.warning("No data generated. CSV file not created.")
    else:
        logging.error("Failed to connect to database. Exiting.")
    
    logging.info("Script finished.")
