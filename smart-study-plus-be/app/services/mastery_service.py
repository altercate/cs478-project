import logging
from datetime import datetime, timezone
from typing import List, Dict, Optional, Any
from bson import ObjectId
from bson.errors import InvalidId
from app.database.connection import db
import uuid
from fastapi.encoders import jsonable_encoder
from app.schemas.topic_mastery_schemas import MasteryThreshold, MASTERY_THRESHOLD
from app.services.bloom_mastery_service import is_topic_mastered, is_topic_unlocked
import time
import random

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Use the same mastery threshold as bloom_mastery_service
MASTERY_THRESHOLD = MasteryThreshold()

# --- Confidence Thresholds for Adaptive Selection ---
HIGH_CONFIDENCE_THRESHOLD = 0.7
LOW_CONFIDENCE_THRESHOLD = 0.4  

# Add new function to store test attempts as an array
def process_test_attempt(
    user_id: str,
    test_id: str,
    study_guide_id: str,
    questions: List[Dict],
    score: float,
    accuracy: float,
    time_taken: float,
    is_retry: bool = False,
    previous_attempt_id: Optional[str] = None,
    attempt_number: Optional[int] = None,
    section_title: Optional[str] = None,
    chapter_title: Optional[str] = None
) -> Dict:
    """
    Process a test attempt by either:
    1. Creating a new submission record if this is a first attempt
    2. Adding to the attempts array if this is a retry
    
    Following Bloom's Mastery Theory implementation:
    - A test is considered mastered if accuracy >= 80%
    - After 3 failed attempts, mark as "review_recommended" and allow proceeding to next test
    - Track if mastery was achieved on first attempt
    
    Returns:
        Dict with submission_id, attempt details, and status information
    """
    try:
        current_time = datetime.now(timezone.utc)
        mastered = accuracy >= MASTERY_THRESHOLD.accuracy_threshold
        
        # Create the attempt object
        new_attempt = {
            "attempt_id": str(uuid.uuid4()),
            "attempt_number": attempt_number or 1,
            "score": score,
            "accuracy": accuracy,
            "submitted_at": current_time,
            "questions": questions,
            "time_taken": time_taken,
            "mastered": mastered,
            "remediation_provided": False
        }
        
        # Track if mastery status changed
        mastery_changed = False
        submission_id = None
        
        if is_retry and previous_attempt_id:
            # Find the existing submission
            try:
                existing_submission = db.test_submissions.find_one({"_id": ObjectId(previous_attempt_id)})
                if not existing_submission:
                    logger.error(f"Previous submission {previous_attempt_id} not found for retry")
                    return {
                        "error": True,
                        "message": f"Previous submission {previous_attempt_id} not found"
                    }
                
                # If attempt_number is not provided, calculate it
                if not attempt_number:
                    attempt_number = existing_submission.get("total_attempts", 1) + 1
                    new_attempt["attempt_number"] = attempt_number
                
                # Initialize attempts array if it doesn't exist
                if "attempts" not in existing_submission:
                    existing_submission["attempts"] = []
                
                # Calculate attempts remaining
                # Ensure max_attempts_before_remediation is available
                max_attempts = MASTERY_THRESHOLD.max_attempts_before_remediation
                attempts_remaining = max(0, max_attempts - attempt_number)
                
                # BLOOM THEORY LOGIC: Review recommendation after 3 attempts
                review_recommended = False
                can_proceed = False
                
                # Check if this is the 3rd attempt and still not mastered
                if attempt_number >= max_attempts and not mastered:
                    # After 3 attempts, mark as review_recommended but DO NOT allow proceeding yet
                    review_recommended = True
                    can_proceed = False  # Cannot proceed until remediation viewed and mastery achieved
                    
                    # Set needs_remediation to True to show the remediation choice component
                    needs_remediation = True
                    
                    logger.info(f"User {user_id} has reached max attempts ({max_attempts}) for test {test_id}. " +
                              f"Setting review_recommended=True, can_proceed=False, and needs_remediation=True. " +
                              f"Remediation must be viewed and mastery achieved to proceed.")
                else:
                    # Normal case - still have attempts remaining
                    review_recommended = existing_submission.get("review_recommended", False)
                    can_proceed = existing_submission.get("can_proceed", False)
                    needs_remediation = False
                
                # Check if mastery status changed
                previous_mastered = existing_submission.get("mastered", False)
                mastery_changed = previous_mastered != mastered
                
                # Update the existing submission with the new attempt
                update_fields = {
                    "$push": {"attempts": new_attempt},
                    "$inc": {"total_attempts": 1},
                    "$set": {
                        "last_attempt_at": current_time,
                        "score": score,
                        "accuracy": accuracy, 
                        "mastered": mastered,
                        "needs_remediation": needs_remediation,
                        "attempt_number": attempt_number,
                        "can_retry": not mastered and attempts_remaining > 0,
                        # Set review_recommended and can_proceed
                        "review_recommended": review_recommended,
                        "can_proceed": can_proceed,
                        # Ensure chapter_title is updated on retry
                        "chapter_title": chapter_title,
                        # Ensure section_title is also updated if provided (consistency)
                        "section_title": section_title
                    }
                }
                
                db.test_submissions.update_one(
                    {"_id": ObjectId(previous_attempt_id)},
                    update_fields
                )
                
                logger.info(f"Added attempt {attempt_number} to submission {previous_attempt_id}")
                submission_id = previous_attempt_id
                
                result = {
                    "submission_id": previous_attempt_id,
                    "is_new_submission": False,
                    "attempt": new_attempt,
                    "mastered": mastered,
                    "needs_remediation": needs_remediation,
                    "attempt_number": attempt_number,
                    "attempts_remaining": attempts_remaining,
                    "can_retry": not mastered and attempts_remaining > 0,
                    # Include review_recommended and can_proceed in result
                    "review_recommended": review_recommended,
                    "can_proceed": can_proceed
                }
                
            except InvalidId:
                logger.error(f"Invalid ObjectId format for previous_attempt_id: {previous_attempt_id}")
                return {
                    "error": True,
                    "message": f"Invalid previous attempt ID format: {previous_attempt_id}"
                }
        else:
            # This is a first attempt, create a new submission
            mastered_on_first_attempt = mastered
            
            new_submission = {
                "user_id": user_id,
                "test_id": test_id,
                "study_guide_id": study_guide_id,
                "section_title": section_title,
                "chapter_title": chapter_title,
                "score": score,
                "accuracy": accuracy,
                "submitted_at": current_time,
                "mastered": mastered,
                "attempt_number": 1,
                "total_attempts": 1,
                "attempts": [new_attempt],
                "needs_remediation": False,
                "can_retry": not mastered,
                "attempts_remaining": max(0, MASTERY_THRESHOLD.max_attempts_before_remediation - 1),
                # Add new fields
                "review_recommended": False,
                "can_proceed": False,
                "mastered_on_first_attempt": mastered_on_first_attempt
            }
            
            insert_result = db.test_submissions.insert_one(new_submission)
            submission_id = str(insert_result.inserted_id)
            
            logger.info(f"Created new test submission {submission_id} for test {test_id}")
            
            # If first attempt and it's already mastered, we need to update mastery data
            mastery_changed = mastered
            
            result = {
                "submission_id": submission_id,
                "is_new_submission": True,
                "attempt": new_attempt,
                "mastered": mastered,
                "needs_remediation": False,
                "attempt_number": 1,
                "attempts_remaining": max(0, MASTERY_THRESHOLD.max_attempts_before_remediation - 1),
                "can_retry": not mastered,
                # Add new fields to result
                "review_recommended": False,
                "can_proceed": False,
                "mastered_on_first_attempt": mastered_on_first_attempt
            }
        
        # If mastery status changed, synchronize with topic mastery data
        if mastery_changed and submission_id and section_title:
            logger.info(f"Mastery status changed to {mastered}. Synchronizing topic mastery data...")
            sync_mastery_status(user_id, study_guide_id, section_title, mastered, accuracy)
        
        # If this is the 3rd attempt and not mastered, update prerequisites to allow progression
        if attempt_number == MASTERY_THRESHOLD.max_attempts_before_remediation and not mastered and section_title:
            logger.info(f"Max attempts reached without mastery. Updating prerequisites to allow progression.")
            update_prerequisites_status(user_id, study_guide_id, section_title, "attempted_all_allowed")
        
        return result
    
    except Exception as e:
        logger.error(f"Error processing test attempt: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return {
            "error": True,
            "message": f"Error processing test attempt: {str(e)}"
        }

def sync_mastery_status(user_id: str, study_guide_id: str, topic_id: str, mastered: bool = None, accuracy: float = None) -> bool:
    """
    Explicitly synchronize mastery status from test submissions to topic mastery data.
    This function ONLY updates flags (mastered, accuracy, tests_attempted, last_updated)
    within the existing nested structure created by update_topic_mastery_data.
    It does NOT create the guide/chapter/section structure itself.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        topic_id: The topic or section ID (can be chapter title for slides)
        mastered: Whether the topic is mastered (usually from test submission)
        accuracy: The accuracy percentage (0-100)
        
    Returns:
        Boolean indicating success
    """
    try:
        logger.info(f"Syncing mastery status flags for user {user_id}, guide {study_guide_id}, topic/section {topic_id}")

        # --- Find the user's mastery document ---
        mastery_data = db.topic_mastery_data.find_one({"user_id": user_id})

        if not mastery_data:
            # If no document exists, we cannot sync specific flags yet.
            # The structure needs to be created by update_topic_mastery_data first.
            # Log the situation but return False as sync didn't happen.
            # (Previously created a minimal doc here, but that led to issues
            # if sync was called before update_topic_mastery_data added the guide structure)
            logger.warning(f"Sync: No base mastery document found for user {user_id}. Cannot sync flags.")
            return False

        # --- Find the specific study guide within the document ---
        guide_in_doc = None
        guide_index = -1
        for i, guide in enumerate(mastery_data.get("study_guides", [])):
            if guide.get("study_guide_id") == study_guide_id:
                guide_in_doc = guide
                guide_index = i
                break

        if not guide_in_doc:
            logger.warning(f"Sync: Study guide {study_guide_id} not found within mastery data for user {user_id}. Cannot sync flags.")
            return False

        guide_type = guide_in_doc.get("guide_type")
        if not guide_type:
            logger.warning(f"Sync: guide_type missing for study guide {study_guide_id} in mastery data for user {user_id}. Cannot sync flags.")
            return False

        # --- Get mastery status if not provided ---
        if mastered is None or accuracy is None:
            # Find the latest test submission for this specific section/topic
            submissions = list(db.test_submissions.find({
                "user_id": user_id,
                "study_guide_id": study_guide_id,
                # Use topic_id which corresponds to section_title or topic_title
                "section_title": topic_id
            }).sort("submitted_at", -1))
            
            if submissions:
                latest_submission = submissions[0]
                # Prioritize latest attempt within the submission if attempts array exists
                if "attempts" in latest_submission and latest_submission["attempts"]:
                    attempts = sorted(
                        latest_submission["attempts"], 
                        key=lambda x: x.get("attempt_number", 0), 
                        reverse=True
                    )
                    latest_attempt = attempts[0]
                    mastered = latest_attempt.get("mastered", False)
                    accuracy = latest_attempt.get("accuracy", 0.0)
                    logger.info(f"Sync: Using latest attempt data: mastered={mastered}, accuracy={accuracy}")
                else: # Fallback to submission level data
                    mastered = latest_submission.get("mastered", False)
                    accuracy = latest_submission.get("accuracy", 0.0)
                    logger.info(f"Sync: Using submission level data: mastered={mastered}, accuracy={accuracy}")
            else:
                logger.warning(f"Sync: No submissions found for user {user_id}, guide {study_guide_id}, topic {topic_id}. Cannot determine status.")
                return False # Cannot sync without status

        # --- Update mastery status based on guide_type ---
        if mastered is None or accuracy is None:
            logger.error(f"Sync: Could not determine mastery status for user {user_id}, guide {study_guide_id}, topic {topic_id}")
            return False
        
        update_filter = {
            "user_id": user_id,
            "study_guides.study_guide_id": study_guide_id
        }
        set_ops = {}
        inc_ops = {}
        array_filters = [{"sg.study_guide_id": study_guide_id}]
        now_iso = datetime.now(timezone.utc).isoformat() # Use UTC time

        if guide_type == 'standard':
            logger.info(f"Sync: Applying standard path update for topic {topic_id}")
            set_ops = {
                f"study_guides.$[sg].chapters.$[ch].sections.$[sc].mastered": mastered,
                f"study_guides.$[sg].chapters.$[ch].sections.$[sc].accuracy": accuracy,
                f"study_guides.$[sg].chapters.$[ch].sections.$[sc].last_updated": now_iso,
            }
            inc_ops = {
                 f"study_guides.$[sg].chapters.$[ch].sections.$[sc].tests_attempted": 1
            }
            # Need to find the correct chapter containing the section to filter properly
            # This assumes topic_id is unique within the guide for simplicity here.
            # A more robust approach might involve passing chapter_title if available.
            array_filters.extend([
                {"ch.sections.section_title": topic_id}, # Ensure chapter contains the section
                {"sc.section_title": topic_id} # Target the specific section
            ])

        elif guide_type == 'slides':
            logger.info(f"Sync: Applying slides path update for topic {topic_id}")
            set_ops = {
                f"study_guides.$[sg].topics.$[tp].mastered": mastered,
                f"study_guides.$[sg].topics.$[tp].accuracy": accuracy,
                f"study_guides.$[sg].topics.$[tp].last_updated": now_iso,
            }
            inc_ops = {
                 f"study_guides.$[sg].topics.$[tp].tests_attempted": 1
            }
            array_filters.append({"tp.topic_title": topic_id})

        else:
            logger.error(f"Sync: Unknown guide_type '{guide_type}' encountered for guide {study_guide_id}. Cannot sync.")
            return False
        
        # Execute the conditional update
        update_result = db.topic_mastery_data.update_one(
            update_filter,
            {"$set": set_ops, "$inc": inc_ops},
            array_filters=array_filters
        )

        if update_result.matched_count == 0:
             # This could happen if the array_filters didn't match (e.g., section/topic title wrong)
             logger.warning(f"Sync: No matching document found for update with arrayFilters. User: {user_id}, Guide: {study_guide_id}, Topic: {topic_id}, Filters: {array_filters}. Structure might be incorrect.")
             return False
        elif update_result.modified_count == 0:
             logger.info(f"Sync: Mastery status for user {user_id}, guide {study_guide_id}, topic {topic_id} is already up-to-date.")
        else:
            logger.info(f"Successfully synced mastery status flags for user {user_id}, guide {study_guide_id}, topic {topic_id}")

        return True
        
    except Exception as e:
        logger.error(f"Error syncing mastery status flags: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return False

def update_topic_mastery_data(
    user_id: str,
    test_id: str, # Note: test_id is received but not currently used in the logic below
    study_guide_id: str,
    submission_id: str, # Note: submission_id is received but not currently used in the logic below
    questions: List[Dict],
    section_title: Optional[str] = None, # For standard: section_title, For slides: topic_title
    chapter_title: Optional[str] = None, # Only relevant for standard guides
    guide_type: str = 'standard' # Now explicitly passed from route
):
    """
    Updates the topic mastery data for a user's test submission.
    This function handles both standard and slides-based study guides.
    """
    try:
        # --- Determine effective identifiers based on guide type ---
        # For slides, section_title effectively holds the topic_title from the submission
        topic_title_for_update = section_title if section_title else "Unknown Topic"
        # For standard guides, use provided chapter/section titles
        chapter_title_for_update = chapter_title if chapter_title else "Default Chapter"
        section_title_for_update = section_title if section_title else "Default Section"

        if guide_type == 'standard':
            if not chapter_title:
                logger.warning(f"Chapter title missing for standard guide submission, using '{chapter_title_for_update}'")
            if not section_title:
                logger.warning(f"Section title missing for standard guide submission, using '{section_title_for_update}'")
        elif guide_type == 'slides':
             if not section_title: # This is the topic title for slides
                  logger.warning(f"Topic title missing for slides guide submission, using '{topic_title_for_update}'")

        # --- Find the Study Guide Title (Moved Here) ---
        study_guide_doc_query = db.study_guides.find_one({"_id": ObjectId(study_guide_id)})
        if not study_guide_doc_query:
            study_guide_doc_query = db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)})
            if not study_guide_doc_query: # Check if it was found in slides collection
                 logger.error(f"Study guide not found in standard or slides collection: {study_guide_id}")
                 # Assign a default title to prevent NameError, but log the issue
                 study_guide_title = "Unknown Study Guide (Not Found)"
                 # Optionally, you might want to return False here or raise an error
                 # return False
            else:
                study_guide_title = study_guide_doc_query.get("title", "Unknown Study Guide")
        else:
            study_guide_title = study_guide_doc_query.get("title", "Unknown Study Guide")
        # --- End Moved Block ---

        # --- Group Questions by Topic ID (if available) ---
        # The goal is to process one submission per topic_id found within the test questions.
        # If topic_id is not in questions, group by the overall section/topic title passed in.
        topics_map = {}
        for question in questions:
            # Use topic_id from question if present, otherwise fallback to the main title
            # For slides, main title IS the topic title. For standard, it's the section title.
            topic_id = question.get("topic_id", topic_title_for_update if guide_type == 'slides' else section_title_for_update)
            topic_name = question.get("topic_name", topic_id) # Default name to ID if missing

            if topic_id not in topics_map:
                topics_map[topic_id] = {"title": topic_name, "questions": []}
            topics_map[topic_id]["questions"].append(question)

        current_time = datetime.now(timezone.utc)

        # --- Process each topic found in the submission ---
        for topic_id, topic_data in topics_map.items():
            topic_questions = topic_data["questions"]
            # Use the specific topic title if available, otherwise fallback
            current_topic_title = topic_data["title"] if topic_data["title"] != topic_id else topic_id

            if not topic_questions:
                logger.warning(f"No questions found for topic '{current_topic_title}' (ID: {topic_id}). Skipping.")
                continue

            # --- Calculate Mastery Scores (remains the same) ---
            correct_count = sum(1 for q in topic_questions if q.get("is_correct", False))
            accuracy_rate = (correct_count / len(topic_questions)) * 100 if topic_questions else 0
            confidence_levels = [q.get("confidence_level", 0.5) for q in topic_questions] # Default confidence 0.5
            confidence_score = (sum(confidence_levels) / len(confidence_levels)) * 100 if confidence_levels else 50
            recency_weight = 1.0 # Max recency for new submission
            recency_score = recency_weight * 100
            mastery_score = round(0.5 * accuracy_rate + 0.3 * recency_score + 0.2 * confidence_score)

            # --- Calculate Bloom's Mastery status ---
            # Calculate attempt number (will be updated properly by bloom_mastery_service later)
            attempt_number = 1
            # Determine if this submission meets the mastery threshold
            mastered = accuracy_rate >= MASTERY_THRESHOLD.accuracy_threshold

            logger.info(f"Calculated scores for topic '{current_topic_title}' (ID: {topic_id}): Accuracy={accuracy_rate:.1f}%, Confidence={confidence_score:.1f}%, Mastery={mastery_score}% | Mastered: {mastered}")

            topic_submission = {
                "_id": ObjectId(), # Generate new ID for this specific submission instance
                "user_id": user_id,
                "topic_id": topic_id, # Store the specific topic ID this submission covers
                "accuracy_rate": accuracy_rate,
                "confidence_score": confidence_score,
                "last_interaction": current_time,
                "mastery_score": mastery_score,
                "question_exposure_count": len(topic_questions),
                "recency_weight": recency_weight,
                "questions": topic_questions, # Store only questions relevant to this topic instance
                # Add Bloom's Mastery Model fields
                "attempt_number": attempt_number,
                "mastered": mastered
            }

            # --- Update MongoDB ---
            # Find the top-level document (remains the same)
            mastery_doc = db.topic_mastery_data.find_one({"user_id": user_id})
            if not mastery_doc:
                 db.topic_mastery_data.insert_one({"user_id": user_id, "study_guides": []})
                 logger.info("Created initial topic_mastery_data document.")

            # 1. Ensure Study Guide exists and has guide_type
            # Add user_id to the existence check filter
            guide_filter = {"user_id": user_id, "study_guides.study_guide_id": study_guide_id}
            study_guide_exists = db.topic_mastery_data.find_one(guide_filter)

            if not study_guide_exists:
                logger.info(f"Study guide {study_guide_id} not found in user {user_id}'s mastery data, adding it with type '{guide_type}'.")
                guide_data = {
                    "study_guide_title": study_guide_title, # Now defined
                    "study_guide_id": study_guide_id,
                    "guide_type": guide_type, # Store the guide type
                }
                if guide_type == 'standard':
                     guide_data["chapters"] = []
                else: # 'slides'
                     guide_data["topics"] = []
                # Add user_id to the update filter
                db.topic_mastery_data.update_one(
                    {"user_id": user_id}, # Filter by user_id
                    {"$push": {"study_guides": guide_data}},
                    upsert=True # Upsert handles case where user doc might not exist yet
                )
            else:
                 # Ensure the guide_type field is set if the guide already exists
                 # Use the guide_filter which now includes user_id
                 db.topic_mastery_data.update_one(
                      guide_filter,
                      {"$set": {"study_guides.$[sg].guide_type": guide_type}},
                      array_filters=[{"sg.study_guide_id": study_guide_id}]
                 )

            # --- Conditional Update Logic ---

            if guide_type == 'standard':
                logger.info(f"Applying standard update logic for chapter '{chapter_title_for_update}', section '{section_title_for_update}' for user {user_id}")

                # 2. Ensure Chapter exists using update_one with $addToSet or similar
                chapter_object = {
                    "chapter_title": chapter_title_for_update,
                    "sections": [],
                    # Add Bloom's Mastery Model fields for the chapter
                    "mastered": False,
                    "cumulative_mastery": 0.0,
                    "is_locked": False,
                    "prerequisites": []
                }
                # Use $addToSet to add the chapter only if it doesn't exist based on title
                chapter_update_result = db.topic_mastery_data.update_one(
                    {"user_id": user_id, "study_guides.study_guide_id": study_guide_id},
                    {"$addToSet": {"study_guides.$[sg].chapters": chapter_object}},
                    array_filters=[{"sg.study_guide_id": study_guide_id}]
                )
                if chapter_update_result.modified_count > 0:
                    logger.info(f"Added chapter '{chapter_title_for_update}' to standard guide {study_guide_id} for user {user_id}.")
                else:
                    logger.info(f"Chapter '{chapter_title_for_update}' already exists for user {user_id}, guide {study_guide_id}.")


                # 3. Ensure Section exists within the Chapter using update_one
                section_object = {
                    "section_title": current_topic_title, # Use derived topic title
                    "submissions": [],
                    # Add Bloom's Mastery Model fields for the section
                    "mastered": False,
                    "cumulative_mastery": 0.0,
                    "is_locked": False,
                    "prerequisite_sections": []
                }
                # Use update_one with $addToSet targeting the specific chapter
                section_update_result = db.topic_mastery_data.update_one(
                    {
                        "user_id": user_id,
                        "study_guides.study_guide_id": study_guide_id,
                        "study_guides.chapters.chapter_title": chapter_title_for_update
                    },
                    {"$addToSet": {"study_guides.$[sg].chapters.$[ch].sections": section_object}},
                    array_filters=[
                        {"sg.study_guide_id": study_guide_id},
                        {"ch.chapter_title": chapter_title_for_update}
                    ]
                 )
                if section_update_result.modified_count > 0:
                     logger.info(f"Added section '{current_topic_title}' to chapter '{chapter_title_for_update}' for user {user_id}.")
                else:
                     logger.info(f"Section '{current_topic_title}' already exists in chapter '{chapter_title_for_update}' for user {user_id}.")


                # 4. Add the Submission to the Section (Now that structure is ensured)
                update_path = "study_guides.$[sg].chapters.$[ch].sections.$[sc].submissions"
                logger.info(f"Adding submission to standard path: {update_path} for topic '{current_topic_title}'") # Log path

                # Assign the filters to a variable first
                array_filters=[
                    {"sg.study_guide_id": study_guide_id},
                    {"ch.chapter_title": chapter_title_for_update},
                    {"sc.section_title": current_topic_title} # Match by derived topic title
                ]

                # --- ADDED LOG: Log the data being pushed ---
                logger.debug(f"Pushing to topic_mastery_data for topic '{current_topic_title}': {topic_submission}")
                # --- END ADDED LOG ---

                result = db.topic_mastery_data.update_one(
                    {"user_id": user_id, "study_guides.study_guide_id": study_guide_id}, # Filter by user_id here as well
                    {"$push": {update_path: topic_submission}},
                    array_filters=array_filters # Use the variable here
                )
                # --- ADDED LOG: Log success/failure based on result ---
                if result.modified_count > 0:
                    logger.info(f"✅ Successfully added submission summary for standard topic '{current_topic_title}' (User: {user_id}). matched={result.matched_count}, modified={result.modified_count}")
                else:
                    # Keep existing error log, but maybe enhance slightly
                    logger.error(f"❌ Failed to add submission summary for standard topic '{current_topic_title}'. Filters: {array_filters}. Check document structure for user {user_id}. matched={result.matched_count}, modified={result.modified_count}")
                # --- END ADDED LOG ---

            elif guide_type == 'slides':
                 logger.info(f"Applying slides update logic for topic '{current_topic_title}'")
                 # 2. Ensure Topic exists within the Study Guide's 'topics' array
                 topic_object = {
                     "topic_title": current_topic_title,
                     "submissions": [],
                     # Add Bloom's Mastery Model fields for the topic
                     "mastered": False,
                     "cumulative_mastery": 0.0,
                     "is_locked": False,
                     "prerequisite_sections": [] # Keep naming consistent with standard guide
                 }
                 # Use $addToSet to add the topic only if it doesn't exist based on title
                 topic_update_result = db.topic_mastery_data.update_one(
                     {"user_id": user_id, "study_guides.study_guide_id": study_guide_id},
                     {"$addToSet": {"study_guides.$[sg].topics": topic_object}},
                     array_filters=[{"sg.study_guide_id": study_guide_id}]
                 )
                 if topic_update_result.modified_count > 0:
                      logger.info(f"Added topic '{current_topic_title}' to slides guide {study_guide_id} for user {user_id}.")
                 else:
                      logger.info(f"Topic '{current_topic_title}' already exists for user {user_id}, guide {study_guide_id}.")


                 # 3. Add the Submission to the Topic's 'submissions' array (Structure ensured)
                 update_path = "study_guides.$[sg].topics.$[tp].submissions"
                 logger.info(f"Adding submission to slides path: {update_path} for topic '{current_topic_title}'") # Log path

                 # Define array_filters for slides update
                 array_filters=[
                     {"sg.study_guide_id": study_guide_id},
                     {"tp.topic_title": current_topic_title} # Filter by topic_title in the topics array
                 ]
                 
                 # --- ADDED LOG: Log the data being pushed --- 
                 logger.debug(f"Pushing to topic_mastery_data for topic '{current_topic_title}': {topic_submission}")
                 # --- END ADDED LOG --- 
                 
                 result = db.topic_mastery_data.update_one(
                     {"user_id": user_id, "study_guides.study_guide_id": study_guide_id}, # Filter by user_id here as well
                     {"$push": {update_path: topic_submission}},
                     array_filters=array_filters # Pass the defined variable
                 )
                 # --- ADDED LOG: Log success/failure based on result --- 
                 if result.modified_count > 0:
                     logger.info(f"✅ Successfully added submission summary for slides topic '{current_topic_title}' (User: {user_id}). matched={result.matched_count}, modified={result.modified_count}")
                 else:
                     # Keep existing error log, but maybe enhance slightly
                     logger.error(f"❌ Failed to add submission summary for slides topic '{current_topic_title}'. Filters: {array_filters}. Check document structure for user {user_id}. matched={result.matched_count}, modified={result.modified_count}")
                 # --- END ADDED LOG ---
            else:
                 logger.error(f"Unknown guide_type '{guide_type}' encountered during update.")

        # Get the test submission to check mastery status
        submission = db.test_submissions.find_one({"_id": ObjectId(submission_id)})
        if submission:
            # Extract mastery status and accuracy
            mastered = submission.get("mastered", False)
            accuracy = submission.get("accuracy", 0.0)
            
            # Sync mastery status with topic mastery data
            topic_id = section_title if section_title else chapter_title
            if topic_id:
                sync_mastery_status(user_id, study_guide_id, topic_id, mastered, accuracy)

        return True
    except InvalidId:
         logger.error(f"Invalid ObjectId format for study_guide_id: {study_guide_id}")
         return False
    except Exception as e:
        logger.error(f"Error updating topic mastery data: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return False

def check_topic_eligibility(user_id: str, study_guide_id: str, chapter_title: str) -> tuple[bool, Optional[str]]:
    """
    Check if a user is eligible to take an adaptive test for a specific chapter.
    Eligibility requires attempting all standard tests within the chapter and mastering a certain percentage.

    Returns:
        tuple[bool, Optional[str]]: (is_eligible, reason_if_not_eligible)
    """
    try:
        logger.info(f"Checking adaptive test eligibility for user {user_id}, guide {study_guide_id}, chapter '{chapter_title}'")

        # Find the specific study guide document containing mastery data
        mastery_doc = db.topic_mastery_data.find_one(
            {"user_id": user_id, "study_guides.study_guide_id": study_guide_id},
            {"study_guides.$": 1} # Project only the matching study guide
        )

        if not mastery_doc or not mastery_doc.get("study_guides"):
            logger.warning(f"No mastery data found for user {user_id}, guide {study_guide_id}")
            return False, "No mastery data found for this study guide."

        target_guide = mastery_doc["study_guides"][0]
        guide_type = target_guide.get("guide_type", "standard")

        # Find the target chapter or topics based on guide_type
        sections_to_check = []
        if guide_type == "standard":
            target_chapter_data = None
            for chapter in target_guide.get("chapters", []):
                if chapter.get("chapter_title") == chapter_title:
                    target_chapter_data = chapter
                    break
            if not target_chapter_data:
                logger.warning(f"Chapter '{chapter_title}' not found in mastery data for standard guide {study_guide_id}")
                return False, f"Chapter '{chapter_title}' not found in study guide."
            sections_to_check = target_chapter_data.get("sections", [])
        elif guide_type == "slides":
            # For slides, "All Topics" chapter_title means check all topics in the guide
            if chapter_title == "All Topics":
                sections_to_check = target_guide.get("topics", [])
                logger.info(f"Slides guide: Checking all {len(sections_to_check)} topics for eligibility for guide {study_guide_id}")
            else:
                # This case should ideally not happen if FE sends "All Topics" for slides guide adaptive tests
                logger.warning(f"Slides guide: Received specific chapter_title '{chapter_title}' which is not 'All Topics'. Eligibility check might be incorrect.")
                return False, f"Adaptive tests for slides guides are typically for 'All Topics', not specific chapter '{chapter_title}'."


        # --- Eligibility Logic ---
        total_sections = 0
        attempted_sections = 0
        mastered_sections = 0

        # Determine sections within the chapter based on guide type
        sections_to_check = []
        if guide_type == "standard":
            sections_to_check = target_chapter_data.get("sections", [])
        elif guide_type == "slides":
             # Adapt: Maybe all topics in the guide are considered part of the "chapter"?
             sections_to_check = target_guide.get("topics", []) # Example assumption

        total_sections = len(sections_to_check)
        if total_sections == 0:
            logger.info(f"Chapter '{chapter_title}' has no sections defined. Eligibility check skipped (cannot generate test).")
            return False, "Chapter contains no sections."

        required_mastery_percentage = MASTERY_THRESHOLD.minimum_mastery_score # Use the defined threshold, e.g. 80%

        # Fetch relevant section titles to query submissions more efficiently (optional optimization)
        # section_titles = [sec.get("section_title") or sec.get("topic_title") for sec in sections_to_check]

        # Iterate through sections/topics defined in the chapter/guide
        for section in sections_to_check:
            section_id = section.get("section_title") or section.get("topic_title") # Get the correct identifier

            # Check if the user has attempted this section (look for any submission)
            has_attempted = any(sub.get("user_id") == user_id for sub in section.get("submissions", []))

            if has_attempted:
                attempted_sections += 1
                # Check if the section is marked as mastered for the user
                # Note: The 'mastered' flag should be reliably updated by update_section_mastery_status
                if section.get("mastered", False):
                    mastered_sections += 1

        # --- Evaluate Conditions ---
        all_attempted = attempted_sections == total_sections
        mastery_percentage = (mastered_sections / total_sections) * 100 if total_sections > 0 else 0

        eligibility_log_msg = f"Eligibility check: Attempted {attempted_sections}/{total_sections} sections ({attempted_sections/total_sections*100 if total_sections else 0:.1f}%), Mastered {mastered_sections}/{total_sections} sections ({mastery_percentage:.1f}%)"
        logger.info(eligibility_log_msg)

        # Condition 1: All sections must be attempted (ensure exposure)
        if not all_attempted:
            reason = f"Not all sections attempted ({attempted_sections}/{total_sections}). Please complete all standard tests in this chapter first."
            logger.info(f"User {user_id} is NOT eligible for adaptive test. Reason: {reason}")
            return False, reason

        # Condition 2: Sufficient mastery percentage must be reached
        # ADJUSTED THRESHOLD EXAMPLE: Let's use 60% for this example check
        required_mastery_percentage = 60.0
        if mastery_percentage < required_mastery_percentage:
            # THIS IS THE KEY CHANGE: Return the specific reason string
            reason = f"Not enough sections mastered ({mastery_percentage:.1f}% < {required_mastery_percentage:.1f}%)."
            logger.info(f"User {user_id} is NOT eligible for adaptive test. Reason: {reason}")
            return False, reason

        # If both conditions met
        logger.info(f"User {user_id} IS eligible for adaptive test for chapter '{chapter_title}'.")
        return True, None
        
    except Exception as e:
        logger.error(f"Error checking adaptive test eligibility: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return False, f"An internal error occurred during eligibility check: {str(e)}"

def generate_adaptive_test(user_id: str, study_guide_id: str, chapter_title: str) -> tuple[Optional[Dict], Optional[str]]:
    """
    Generates an adaptive test focusing on user metacognitive errors 
    (wrong but confident, correct but unsure) within a specific chapter/guide.
        
    Returns:
        tuple[Optional[Dict], Optional[str]]: (test_data, failure_reason)
    """
    try:
        logger.info(f"Attempting to generate adaptive test for user {user_id}, guide {study_guide_id}, chapter/context '{chapter_title}' based on metacognitive criteria.")

        # --- 1. Check Eligibility (Still relevant to ensure user has engaged) ---
        is_eligible, eligibility_reason = check_topic_eligibility(user_id, study_guide_id, chapter_title)
        if not is_eligible:
            logger.warning(f"Skipping adaptive test generation for chapter/context '{chapter_title}'. Reason: {eligibility_reason}")
            return None, eligibility_reason

        # --- 2. Fetch Study Guide and All Questions in Context ---
        guide_doc = db.study_guides.find_one({"_id": ObjectId(study_guide_id)})
        guide_type = "standard"
        actual_guide_title = "Unknown Study Guide"
        all_questions_in_context = [] # Store all questions (MC & SA)

        if not guide_doc:
            guide_doc = db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)})
            if guide_doc:
                guide_type = "slides"
            else:
                logger.error(f"Study guide {study_guide_id} not found in either collection.")
                return None, f"Study guide {study_guide_id} not found."
        
        actual_guide_title = guide_doc.get("title", "Unknown Study Guide")
        logger.info(f"Found guide '{actual_guide_title}' (type: {guide_type}) for adaptive test generation.")

        sections_or_topics_to_analyze = []
        if guide_type == "standard":
            found_chapter_data = None
            for ch in guide_doc.get("chapters", []):
                if ch.get("chapter_title") == chapter_title:
                    found_chapter_data = ch
                    break
            if not found_chapter_data:
                logger.warning(f"Chapter '{chapter_title}' not found in standard guide '{actual_guide_title}'.")
                return None, f"Chapter '{chapter_title}' not found in study guide."
            sections_or_topics_to_analyze = found_chapter_data.get("sections", [])
            logger.info(f"Standard guide: Analyzing {len(sections_or_topics_to_analyze)} sections from chapter '{chapter_title}'.")

        elif guide_type == "slides":
            if chapter_title == "All Topics": 
                sections_or_topics_to_analyze = guide_doc.get("topics", [])
                logger.info(f"Slides guide: Analyzing {len(sections_or_topics_to_analyze)} topics from guide '{actual_guide_title}'.")
                if not sections_or_topics_to_analyze:
                    logger.warning(f"No topics found in slides guide '{actual_guide_title}'.")
                    return None, f"No topics found in slides guide '{actual_guide_title}' to generate an adaptive test."
            else:
                logger.error(f"Slides guide: Unexpected chapter_title '{chapter_title}' for adaptive test. Expected 'All Topics'.")
                return None, f"Invalid request for slides guide adaptive test. Chapter should be 'All Topics'."

        if not sections_or_topics_to_analyze:
            logger.warning(f"No sections/topics found to analyze for adaptive test (Guide: {actual_guide_title}, Chapter/Context: {chapter_title}).")
            return None, "No content found to analyze for generating the adaptive test."

        # --- 2b. Extract All Questions from the context ---
        question_bank = {}
        for topic_data in sections_or_topics_to_analyze:
            topic_id = topic_data.get("title")
            quizzes_list = topic_data.get("quizzes", [])
            if isinstance(quizzes_list, list):
                for quiz_item in quizzes_list:
                    if isinstance(quiz_item, dict) and "quizzes" in quiz_item:
                        quiz_content = quiz_item.get("quizzes", {})
                        if isinstance(quiz_content, dict):
                            for mc_q in quiz_content.get("multiple_choice", []):
                                if isinstance(mc_q, dict) and mc_q.get("question"):
                                    mc_q["topic_id"] = topic_id
                                    mc_q["question_type"] = "multiple_choice"
                                    question_bank[mc_q["question"]] = mc_q # Use question text as key
                            for sa_q in quiz_content.get("short_answer", []):
                                 if isinstance(sa_q, dict) and sa_q.get("question"):
                                     sa_q["topic_id"] = topic_id
                                     sa_q["question_type"] = "short_answer"
                                     question_bank[sa_q["question"]] = sa_q # Use question text as key
        logger.info(f"Extracted {len(question_bank)} unique questions from the guide context.")
        if not question_bank:
            return None, "No questions found in the specified chapter/guide context."

        # --- 3. Gather User Performance Data ---
        latest_performance_map = {}
        # Fetch all submissions for the user within this context (guide/chapter)
        submission_query = {"user_id": user_id, "study_guide_id": study_guide_id}
        if guide_type == "standard":
            submission_query["chapter_title"] = chapter_title
        
        user_submissions = list(db.test_submissions.find(submission_query).sort("submitted_at", 1)) # Sort oldest to newest
        
        logger.info(f"Found {len(user_submissions)} submissions for user {user_id} in this context.")

        for submission in user_submissions:
             # Process questions from the latest attempt within the submission
             questions_in_submission = []
             if "attempts" in submission and submission["attempts"]:
                 latest_attempt_in_submission = submission["attempts"][-1]
                 questions_in_submission = latest_attempt_in_submission.get("questions", [])
             else: # Fallback for older structure
                 questions_in_submission = submission.get("questions", [])
             
             for q_result in questions_in_submission:
                 q_text = q_result.get("question")
                 if q_text:
                     # Overwrite with newer results for the same question
                     latest_performance_map[q_text] = {
                         "is_correct": q_result.get("is_correct", False),
                         "confidence": q_result.get("confidence_level", 0.5), # Default confidence if missing
                         "score": q_result.get("score", 0.0) # Store score for SA
                     }
        logger.info(f"Processed latest performance for {len(latest_performance_map)} unique questions attempted by user.")

        # --- 4. Apply New Selection Criteria ---
        selected_question_texts = set()
        wrong_but_confident_questions = []
        correct_but_low_confidence_questions = []

        for q_text, performance in latest_performance_map.items():
            is_correct = performance["is_correct"]
            confidence = performance["confidence"]
            # Use score for short answer correctness check
            is_sa_correct = performance.get("score", 0.0) >= 0.8 # Consider SA correct if score >= 80%

            # Check if the question exists in our bank (it should, but safety check)
            if q_text not in question_bank: continue

            question_type = question_bank[q_text].get("question_type", "multiple_choice")

            # Criterion 1: Incorrect but High Confidence
            # For SA, use score < 0.8 as incorrect
            is_effectively_incorrect = not is_correct if question_type == "multiple_choice" else not is_sa_correct
            if is_effectively_incorrect and confidence >= HIGH_CONFIDENCE_THRESHOLD:
                wrong_but_confident_questions.append(question_bank[q_text])
                selected_question_texts.add(q_text)
            
            # Criterion 2: Correct but Low Confidence
            # For SA, use score >= 0.8 as correct
            is_effectively_correct = is_correct if question_type == "multiple_choice" else is_sa_correct
            if is_effectively_correct and confidence <= LOW_CONFIDENCE_THRESHOLD:
                correct_but_low_confidence_questions.append(question_bank[q_text])
                selected_question_texts.add(q_text)

        logger.info(f"Selected {len(wrong_but_confident_questions)} wrong-but-confident questions.")
        logger.info(f"Selected {len(correct_but_low_confidence_questions)} correct-but-low-confidence questions.")

        # Combine the selected questions
        final_selected_questions = wrong_but_confident_questions + correct_but_low_confidence_questions
        random.shuffle(final_selected_questions) # Shuffle the combined list

        # Separate back into MC and SA lists for saving
        selected_questions_for_adaptive_test = [q for q in final_selected_questions if q.get("question_type") == "multiple_choice"]
        selected_short_answer_questions = [q for q in final_selected_questions if q.get("question_type") == "short_answer"]

        if not selected_questions_for_adaptive_test and not selected_short_answer_questions:
            logger.warning("Adaptive test generation failed: No questions met the metacognitive criteria.")
            return None, "No questions matching the adaptive criteria (wrong+confident or correct+unsure) were found."
            
        logger.info(f"Final selection: {len(selected_questions_for_adaptive_test)} MC and {len(selected_short_answer_questions)} SA questions for the adaptive test.")

        # --- 5. Assemble and Save Test ---
        # Replace spaces and slashes in chapter_title for the ID
        safe_chapter_title = chapter_title.replace(' ', '_').replace('/', '_')
        adaptive_test_id = f"adaptive_{study_guide_id}_{safe_chapter_title}_{user_id[:4]}_{int(time.time())}"
        
        adaptive_test_data_to_save = {
            "_id": adaptive_test_id, 
            "practice_test_id": adaptive_test_id,
            "study_guide_id": study_guide_id,
            "study_guide_title": actual_guide_title,
            "chapter_title": chapter_title, # Will be "All Topics" for slides guide scenario
            "section_title": f"Adaptive Test for {chapter_title}", # Or derive more specifically
            "test_type": "adaptive",
            "created_at": datetime.now(timezone.utc),
            "generated_for_user": user_id,
            # --- Ensure questions have unique IDs within the test if needed ---
            "questions": [dict(q, question_id=f"adpt_mc_{i}") for i, q in enumerate(selected_questions_for_adaptive_test)],
            "short_answer": [dict(q, question_id=f"adpt_sa_{i}") for i, q in enumerate(selected_short_answer_questions)],
            "source_type": guide_type # Indicate if it was from standard or slides
        }

        try:
            db.adaptive_tests.insert_one(adaptive_test_data_to_save.copy())
            logger.info(f"Successfully generated and SAVED adaptive test {adaptive_test_id} for chapter/context '{chapter_title}' based on metacognitive criteria.")
        except Exception as db_error:
            logger.error(f"DATABASE ERROR saving adaptive test {adaptive_test_id}: {db_error}")
            import traceback
            logger.error(traceback.format_exc())
            return None, "Failed to save the generated adaptive test to the database."

        # Prepare response data for AdaptiveTestResponse Pydantic model
        response_practice_test_data = {
            "practice_test_id": adaptive_test_id,
            "study_guide_id": study_guide_id,
            "study_guide_title": actual_guide_title,
            "chapter_title": chapter_title,
        }
        return response_practice_test_data, None

    except Exception as e:
        logger.error(f"Error in generate_adaptive_test for chapter/context '{chapter_title}': {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return None, f"An internal error occurred during adaptive test generation: {str(e)}"

def get_knowledge_gaps(
    user_id: str, 
    # test_id: str, # Removed test_id
    study_guide_id: str, 
    topic_id: str,
    incorrect_questions: List[Dict] # Added incorrect_questions
) -> List[str]:
    """
    Identifies knowledge gaps for a user based on a provided list of incorrect questions from a specific attempt.
    Analyzes incorrect answers to identify concepts that need remediation.
    
    Args:
        user_id: The user's ID (for logging/context)
        study_guide_id: The ID of the study guide (for logging/context)
        topic_id: The section/topic ID (for logging/context)
        incorrect_questions: List of dictionaries, where each dictionary represents an incorrectly answered question 
                             from the latest test attempt.
        
    Returns:
        List of concept names that represent knowledge gaps
    """
    try:
        logger.info(f"Identifying knowledge gaps for user {user_id}, topic {topic_id} based on {len(incorrect_questions)} incorrect questions.")
        
        # Removed database fetching logic for user_submissions
        
        if not incorrect_questions:
            logger.warning(f"No incorrect questions provided for user {user_id}, topic {topic_id}. Returning default gap.")
            return ["General comprehension of topic"]
            
        # Analyze the provided incorrect questions to find patterns
        concept_counters = {}  # Track frequency of mistakes by concept
        
        # Process the provided incorrect_questions list directly
        for question in incorrect_questions:
            # Track by topic/concept name if available in the question data
            question_topic = question.get("topic_name") or question.get("concept") # Check both potential fields
            if question_topic and question_topic not in ["unknown", "Unknown Topic", None, ""]:
                concept_counters[question_topic] = concept_counters.get(question_topic, 0) + 1
            else:
                # Fallback: Track a generic "unidentified concept" if no specific topic found
                # You might want to refine this fallback based on your data structure
                concept_counters["unidentified_concept"] = concept_counters.get("unidentified_concept", 0) + 1

        # If only unidentified concepts were found, use the fallback text extraction
        if not concept_counters or all(k == "unidentified_concept" for k in concept_counters.keys()):
            logger.info(f"No specific concepts identified from question data for topic {topic_id}. Using text extraction fallback.")
            # Extract potential concepts from questions text
            from collections import Counter
            import re
            
            extracted_concepts = []
            for question in incorrect_questions:
                q_text = question.get("question", "")
                # Simple extraction: Get first sentence or up to 10 words
                first_part = q_text.split(".")[0].strip() if "." in q_text else " ".join(q_text.split()[:10])
                if first_part: # Avoid adding empty strings
                     extracted_concepts.append(first_part)
            
            if not extracted_concepts:
                 logger.warning(f"Fallback text extraction yielded no concepts for topic {topic_id}. Returning default.")
                 return ["General comprehension of topic"]
                 
            # Count occurrences and update concept_counters
            concept_counter = Counter(extracted_concepts)
            # Replace the generic counter with the extracted text counts
            concept_counters = {k: v for k, v in concept_counter.items()}
        
        # Sort by frequency and return top concepts
        # Filter out the generic fallback key if better concepts were found
        filtered_counters = {k: v for k, v in concept_counters.items() if k != "unidentified_concept"}
        if not filtered_counters and "unidentified_concept" in concept_counters:
             # If ONLY the generic counter exists, use it as a basis for default
             pass # Will fall through to the default message logic below
        elif filtered_counters:
             concept_counters = filtered_counters # Use the filtered list if specific concepts found
             
        sorted_concepts = sorted(concept_counters.items(), key=lambda x: x[1], reverse=True)
        top_concepts = [concept for concept, count in sorted_concepts[:3]]  # Top 3 concepts
        
        logger.info(f"Identified {len(top_concepts)} knowledge gap concepts for user {user_id}, topic {topic_id}: {top_concepts}")
        
        # If none were found after filtering, return a default
        if not top_concepts:
            top_concepts = ["General comprehension of topic"]
        
        return top_concepts
        
    except Exception as e:
        logger.error(f"Error identifying knowledge gaps: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        # Return a default concept on error
        return ["General comprehension of topic"]

def generate_remediation_content(
    user_id: str, 
    test_id: str, 
    study_guide_id: str, 
    topic_id: str,
    knowledge_gaps: List[str]
) -> str:
    """
    Generates remedial content for the identified knowledge gaps.
    
    Args:
        user_id: The user's ID
        test_id: The ID of the test
        study_guide_id: The ID of the study guide
        topic_id: The section/topic ID
        knowledge_gaps: List of concepts that need remediation
        
    Returns:
        String containing the remedial content
    """
    try:
        logger.info(f"Generating remediation content for user {user_id} on topic {topic_id}")
        
        # 1. Get the original study guide to extract topic content
        study_guide = None
        guide_type = "standard"
        
        # Try standard guide first
        study_guide = db.study_guides.find_one({"_id": ObjectId(study_guide_id)})
        if not study_guide:
            # Try slides guide
            study_guide = db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)})
            if study_guide:
                guide_type = "slides"
            else:
                logger.error(f"Study guide {study_guide_id} not found in either collection")
                return "Error: Unable to find study guide content for remediation."
        
        # 2. Extract topic content based on guide type
        topic_content = ""
        topic_title = ""
        
        if guide_type == "standard":
            # Standard guide: chapters -> sections
            for chapter in study_guide.get("chapters", []):
                for section in chapter.get("sections", []):
                    if section.get("title") == topic_id:
                        topic_title = section.get("title", "")
                        # --- MODIFICATION START ---
                        # Extract content from section's key_concepts and source_texts
                        if "key_concepts" in section:
                            topic_content += "Key Concepts:\n"
                            for concept in section.get("key_concepts", []):
                                topic_content += f"- {concept}\n"
                            topic_content += "\n"
                            
                        # Extract source texts if available
                        if "source_texts" in section:
                            topic_content += "Relevant Excerpts:\n"
                            for text in section.get("source_texts", []):
                                topic_content += f"{text}\n\n" # Removed blockquote format
                        # --- MODIFICATION END ---
                        break # Found the section
                if topic_content: # Break chapter loop if content found
                     break
        else:
            # Slides guide: topics
            for topic in study_guide.get("topics", []):
                if topic.get("title") == topic_id:
                    topic_title = topic.get("title", "")
                    # Extract content from topic
                    if "explanation" in topic:
                        topic_content += f"{topic.get('explanation', '')}\n\n"
                    # Extract from key points
                    if "key_points" in topic:
                        topic_content += "Key points:\n"
                        for point in topic.get("key_points", []):
                            topic_content += f"- {point}\n"
                        topic_content += "\n"
                    # Get source texts
                    if "source_texts" in topic:
                        topic_content += "Additional information:\n"
                        for text in topic.get("source_texts", []):
                            topic_content += f"{text}\n"
                        topic_content += "\n"
        
        # 4. Create the remediation content
        remediation = f"# Remedial Content for: {topic_title}\n\n"
        
        # Add the knowledge gaps
        remediation += "## Areas Needing Improvement\n\n"
        for gap in knowledge_gaps:
            remediation += f"- {gap}\n"
        remediation += "\n\n"
        
        # Add topic content
        remediation += "## Topic Review\n\n"
        remediation += topic_content or "No detailed content available for this topic."
        remediation += "\n\n"
        
        # Add suggestions for improvement
        remediation += "## Suggestions for Improvement\n\n"
        remediation += "1. Review the key concepts listed above.\n"
        remediation += "2. Practice with additional examples.\n"
        remediation += "3. Focus on understanding rather than memorization.\n"
        remediation += "4. Try to explain these concepts in your own words.\n\n"
        
        logger.info(f"Generated remediation content for user {user_id}, topic {topic_id}")
        
        return remediation
        
    except Exception as e:
        logger.error(f"Error generating remediation content: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        # Return a simple error message on exception
        return f"Error generating remediation content: {str(e)}\n\nPlease try again later or contact support."

# Add the helper function to update prerequisites status
def update_prerequisites_status(user_id: str, study_guide_id: str, topic_id: str, status: str) -> bool:
    """
    Update the prerequisite status for a topic to allow progression despite not mastering.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        topic_id: The topic ID (section or chapter title)
        status: The status to set (e.g., "attempted_all_allowed")
        
    Returns:
        True if successful, False otherwise
    """
    try:
        logger.info(f"Updating prerequisite status for user {user_id}, topic {topic_id} to {status}")
        
        # Find the mastery data document
        mastery_data = db.topic_mastery_data.find_one({
            "study_guides.study_guide_id": study_guide_id
        })
        
        if not mastery_data:
            logger.warning(f"No mastery data found for study guide {study_guide_id}")
            return False
        
        # Update based on guide type (standard or slides)
        for guide in mastery_data.get("study_guides", []):
            if guide.get("study_guide_id") != study_guide_id:
                continue
                
            if guide.get("guide_type", "standard") == "standard":
                # Standard guide: chapters -> sections
                for chapter in guide.get("chapters", []):
                    for section in chapter.get("sections", []):
                        if section.get("section_title") == topic_id:
                            # Found the section - update prerequisite status
                            for submission in section.get("submissions", []):
                                if submission.get("user_id") == user_id:
                                    # Update the submission with the new status
                                    db.topic_mastery_data.update_one(
                                        {
                                            "study_guides.study_guide_id": study_guide_id,
                                            "study_guides.chapters.sections.section_title": topic_id,
                                            "study_guides.chapters.sections.submissions.user_id": user_id
                                        },
                                        {
                                            "$set": {
                                                "study_guides.$[guide].chapters.$[chapter].sections.$[section].submissions.$[submission].prerequisite_status": status,
                                                "study_guides.$[guide].chapters.$[chapter].sections.$[section].submissions.$[submission].can_proceed": True
                                            }
                                        },
                                        array_filters=[
                                            {"guide.study_guide_id": study_guide_id},
                                            {"chapter.sections.section_title": topic_id},
                                            {"section.section_title": topic_id},
                                            {"submission.user_id": user_id}
                                        ]
                                    )
                                    return True
            else:
                # Slides guide: topics -> submissions
                for topic in guide.get("topics", []):
                    if topic.get("topic_title") == topic_id:
                        # Found the topic - update prerequisite status
                        for submission in topic.get("submissions", []):
                            if submission.get("user_id") == user_id:
                                # Update the submission with the new status
                                db.topic_mastery_data.update_one(
                                    {
                                        "study_guides.study_guide_id": study_guide_id,
                                        "study_guides.topics.topic_title": topic_id,
                                        "study_guides.topics.submissions.user_id": user_id
                                    },
                                    {
                                        "$set": {
                                            "study_guides.$[guide].topics.$[topic].submissions.$[submission].prerequisite_status": status,
                                            "study_guides.$[guide].topics.$[topic].submissions.$[submission].can_proceed": True
                                        }
                                    },
                                    array_filters=[
                                        {"guide.study_guide_id": study_guide_id},
                                        {"topic.topic_title": topic_id},
                                        {"submission.user_id": user_id}
                                    ]
                                )
                                return True
        
        logger.warning(f"Topic {topic_id} not found in mastery data for study guide {study_guide_id}")
        return False
        
    except Exception as e:
        logger.error(f"Error updating prerequisite status: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return False

# Helper functions for the enhanced adaptive test generation

def get_review_recommended_topics(user_id: str, study_guide_id: str, chapter_title: str) -> List[str]:
    """
    Get topics that have been marked with review_recommended status.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        chapter_title: The chapter title (used only for standard guides)
        
    Returns:
        List of topic IDs with review_recommended status
    """
    try:
        review_recommended_topics = []
        
        # For standard guides, we need to filter by chapter
        guide_type = "standard"
        # Check if it's a slides guide
        if db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)}):
            guide_type = "slides"
        
        if guide_type == "standard":
            # Standard guide: find submissions in the specified chapter
            submissions = db.test_submissions.find({
                "user_id": user_id,
                "study_guide_id": study_guide_id,
                "chapter_title": chapter_title,
                "review_recommended": True
            })
        else:
            # Slides guide: find all submissions
            submissions = db.test_submissions.find({
                "user_id": user_id,
                "study_guide_id": study_guide_id,
                "review_recommended": True
            })
        
        # Extract section titles (topic IDs)
        for submission in submissions:
            topic_id = submission.get("section_title")
            if topic_id and topic_id not in review_recommended_topics:
                review_recommended_topics.append(topic_id)
        
        logger.info(f"Found {len(review_recommended_topics)} review recommended topics for user {user_id} in chapter {chapter_title}")
        return review_recommended_topics
        
    except Exception as e:
        logger.error(f"Error getting review recommended topics: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return []

def get_non_mastered_topics(user_id: str, study_guide_id: str, chapter_title: str) -> List[str]:
    """
    Get topics that have been attempted but not mastered.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        chapter_title: The chapter title (used only for standard guides)
        
    Returns:
        List of topic IDs that have not been mastered
    """
    try:
        non_mastered_topics = []
        
        # For standard guides, we need to filter by chapter
        guide_type = "standard"
        # Check if it's a slides guide
        if db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)}):
            guide_type = "slides"
        
        if guide_type == "standard":
            # Standard guide: find submissions in the specified chapter
            submissions = db.test_submissions.find({
                "user_id": user_id,
                "study_guide_id": study_guide_id,
                "chapter_title": chapter_title,
                "mastered": False
            })
        else:
            # Slides guide: find all submissions
            submissions = db.test_submissions.find({
                "user_id": user_id,
                "study_guide_id": study_guide_id,
                "mastered": False
            })
        
        # Extract section titles (topic IDs)
        for submission in submissions:
            topic_id = submission.get("section_title")
            if topic_id and topic_id not in non_mastered_topics:
                non_mastered_topics.append(topic_id)
        
        logger.info(f"Found {len(non_mastered_topics)} non-mastered topics for user {user_id} in chapter {chapter_title}")
        return non_mastered_topics
        
    except Exception as e:
        logger.error(f"Error getting non-mastered topics: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return []

def get_multi_attempt_mastered_topics(user_id: str, study_guide_id: str, chapter_title: str) -> List[str]:
    """
    Get topics that have been mastered but required multiple attempts.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        chapter_title: The chapter title (used only for standard guides)
        
    Returns:
        List of topic IDs mastered with multiple attempts
    """
    try:
        multi_attempt_topics = []
        
        # For standard guides, we need to filter by chapter
        guide_type = "standard"
        # Check if it's a slides guide
        if db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)}):
            guide_type = "slides"
        
        if guide_type == "standard":
            # Standard guide: find submissions in the specified chapter
            submissions = db.test_submissions.find({
                "user_id": user_id,
                "study_guide_id": study_guide_id,
                "chapter_title": chapter_title,
                "mastered": True,
                "mastered_on_first_attempt": False,
                "total_attempts": {"$gt": 1}
            })
        else:
            # Slides guide: find all submissions
            submissions = db.test_submissions.find({
                "user_id": user_id,
                "study_guide_id": study_guide_id,
                "mastered": True,
                "mastered_on_first_attempt": False,
                "total_attempts": {"$gt": 1}
            })
        
        # Extract section titles (topic IDs)
        for submission in submissions:
            topic_id = submission.get("section_title")
            if topic_id and topic_id not in multi_attempt_topics:
                multi_attempt_topics.append(topic_id)
        
        logger.info(f"Found {len(multi_attempt_topics)} multi-attempt mastered topics for user {user_id} in chapter {chapter_title}")
        return multi_attempt_topics
        
    except Exception as e:
        logger.error(f"Error getting multi-attempt mastered topics: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return []

def has_attempted_all(user_id: str, study_guide_id: str, topic_id: str) -> bool:
    """
    Check if a user has attempted all allowed attempts for a topic, even if not mastered.
    Used to determine if a prerequisite is met despite not achieving mastery.
    
    According to Bloom's Mastery Theory, a user who has made 3 attempts without mastering
    should be allowed to proceed with a review recommendation ONLY AFTER viewing remediation
    content and achieving mastery (≥80% accuracy) on a subsequent attempt.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        topic_id: The topic ID
        
    Returns:
        True if mastery achieved OR (all attempts have been used AND remediation viewed AND mastery achieved), False otherwise
    """
    try:
        # Find the submission for this topic
        submission = db.test_submissions.find_one({
            "user_id": user_id,
            "study_guide_id": study_guide_id,
            "section_title": topic_id
        })
        
        if not submission:
            return False
        
        # If already mastered, the prerequisite is met regardless of attempts
        if submission.get("mastered", False):
            logger.info(f"Topic {topic_id} has been mastered by user {user_id}, prerequisite met")
            return True
        
        # Check if all attempts have been used (3 out of 3)
        attempt_number = submission.get("attempt_number", 1)
        max_attempts = MASTERY_THRESHOLD.max_attempts_before_remediation
        
        # If max attempts NOT reached, prerequisite is NOT met without mastery
        if attempt_number < max_attempts:
            return False
            
        # If max attempts reached but remediation not viewed, prerequisite is NOT met
        if not submission.get("remediation_viewed", False):
            logger.info(f"User {user_id} has used all {max_attempts} attempts for topic {topic_id} but has not viewed remediation")
            return False
            
        # If remediation viewed but still not mastered, prerequisite is NOT met
        if submission.get("remediation_viewed", False) and not submission.get("mastered", False):
            logger.info(f"User {user_id} has viewed remediation for topic {topic_id} but has not achieved mastery")
            return False
            
        # If remediation viewed AND mastery achieved, prerequisite is met
        if submission.get("remediation_viewed", False) and submission.get("mastered", False):
            logger.info(f"User {user_id} has viewed remediation and achieved mastery for topic {topic_id}, prerequisite met")
            return True
        
        return False
        
    except Exception as e:
        logger.error(f"Error checking if all attempts used: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return False
