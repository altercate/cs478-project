import logging
import os
from typing import List, Dict, Optional, Set, Tuple, Any
from datetime import datetime, timezone
from bson import ObjectId
from app.database.connection import db
from app.schemas.topic_mastery_schemas import (
    MasteryThreshold, 
    PrerequisiteStatus,
    TestAccessStatus,
    SectionAccessStatus,
    ChapterAccessStatus, 
    StudyGuideAccessStatus,
    UserProgressResponse
)

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --- ADDED DEV FLAG --- 
# Set this to True to unlock all tests/topics, bypassing mastery checks
DEV_UNLOCK_ALL_TESTS_FLAG = False 
# --- END DEV FLAG --- 

# Global mastery threshold settings
MASTERY_THRESHOLD = MasteryThreshold()

def calculate_test_mastery(
    accuracy_rate: float, 
    confidence_score: float, 
    threshold: MasteryThreshold = MASTERY_THRESHOLD
) -> bool:
    """
    Determines if a test has been mastered based on accuracy rate and confidence score.
    
    Args:
        accuracy_rate: The accuracy rate (0-100%) of the test
        confidence_score: The confidence score (0-100%) of the test
        threshold: Mastery threshold settings
        
    Returns:
        bool: True if test meets mastery threshold, False otherwise
    """
    # Simple threshold check - can be expanded to include confidence and other factors
    return accuracy_rate >= threshold.accuracy_threshold

def calculate_topic_mastery(user_id: str, study_guide_id: str, topic_id: str) -> float:
    """
    Calculate the current mastery level for a topic.
    
    Args:
        user_id: User ID
        study_guide_id: Study guide ID 
        topic_id: Topic ID (section title or topic title)
        
    Returns:
        Mastery level as a percentage (0-100)
    """
    try:
        logger.info(f"Calculating mastery level for user {user_id}, guide {study_guide_id}, topic {topic_id}")
        
        # 1. Get the test submissions for this topic
        submissions = list(db.test_submissions.find({
            "user_id": user_id,
            "study_guide_id": study_guide_id,
            "section_title": topic_id
        }).sort("submitted_at", -1))  # Sort by newest first
        
        if not submissions:
            logger.info(f"No submissions found for topic {topic_id}")
            return 0.0
        
        # 2. Use the LATEST attempt's accuracy score (Bloom's model focuses on eventual mastery)
        latest_submission = submissions[0]
        
        # If the submission has multiple attempts, use the latest attempt's accuracy
        if "attempts" in latest_submission and latest_submission["attempts"]:
            attempts = latest_submission["attempts"]
            # Sort attempts by attempt_number if available
            attempts.sort(key=lambda x: x.get("attempt_number", 0), reverse=True)
            latest_attempt = attempts[0]
            mastery_level = latest_attempt.get("accuracy", 0.0)
            logger.info(f"Using latest attempt #{latest_attempt.get('attempt_number', 0)} with accuracy {mastery_level}")
        else:
            # Fall back to the submission's overall accuracy
            mastery_level = latest_submission.get("accuracy", 0.0)
            logger.info(f"Using latest submission with accuracy {mastery_level}")
            
        # Check if mastery threshold met
        mastery_achieved = mastery_level >= MASTERY_THRESHOLD.accuracy_threshold
        logger.info(f"Mastery level: {mastery_level}, Threshold: {MASTERY_THRESHOLD.accuracy_threshold}, Mastered: {mastery_achieved}")
        
        return mastery_level
        
    except Exception as e:
        logger.error(f"Error calculating topic mastery: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return 0.0

def calculate_topic_cumulative_mastery(user_id: str, study_guide_id: str, topic_id: str) -> float:
    """
    Calculates the cumulative mastery score for a topic based on all test submissions.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        topic_id: The topic/section ID
        
    Returns:
        float: Cumulative mastery score (0-100%)
    """
    # Find all submissions for this topic by this user
    mastery_data = db.topic_mastery_data.find_one({
        "study_guides.study_guide_id": study_guide_id
    })
    
    if not mastery_data:
        return 0.0
        
    # Initialize variables
    total_accuracy = 0.0
    submission_count = 0
    
    # Traverse the nested structure to find topic submissions
    for guide in mastery_data.get("study_guides", []):
        if guide.get("study_guide_id") != study_guide_id:
            continue
            
        guide_type = guide.get("guide_type", "standard")
        
        if guide_type == "standard":
            # Navigate chapters -> sections -> submissions
            for chapter in guide.get("chapters", []):
                for section in chapter.get("sections", []):
                    if section.get("section_title") == topic_id:
                        # Found the section - now check all user submissions
                        for submission in section.get("submissions", []):
                            if submission.get("user_id") == user_id:
                                total_accuracy += submission.get("accuracy_rate", 0)
                                submission_count += 1
        elif guide_type == "slides":
            # Navigate topics -> submissions
            for topic in guide.get("topics", []):
                if topic.get("topic_title") == topic_id:
                    # Found the topic - now check all user submissions
                    for submission in topic.get("submissions", []):
                        if submission.get("user_id") == user_id:
                            total_accuracy += submission.get("accuracy_rate", 0)
                            submission_count += 1
    
    # Calculate average accuracy across all submissions
    if submission_count > 0:
        return total_accuracy / submission_count
    return 0.0

def get_topic_latest_submission(user_id: str, study_guide_id: str, topic_id: str) -> Optional[Dict]:
    """
    Gets the latest submission for a topic.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        topic_id: The topic/section ID
        
    Returns:
        Optional[Dict]: Latest submission or None if not found
    """
    # Find all submissions for this topic by this user
    mastery_data = db.topic_mastery_data.find_one({
        "study_guides.study_guide_id": study_guide_id
    })
    
    if not mastery_data:
        return None
        
    latest_submission = None
    latest_timestamp = None
    
    # Traverse the nested structure to find topic submissions
    for guide in mastery_data.get("study_guides", []):
        if guide.get("study_guide_id") != study_guide_id:
            continue
            
        guide_type = guide.get("guide_type", "standard")
        
        if guide_type == "standard":
            # Navigate chapters -> sections -> submissions
            for chapter in guide.get("chapters", []):
                for section in chapter.get("sections", []):
                    if section.get("section_title") == topic_id:
                        # Found the section - check for user's submissions
                        for submission in section.get("submissions", []):
                            if submission.get("user_id") == user_id:
                                sub_time = submission.get("last_interaction")
                                if latest_timestamp is None or (sub_time and sub_time > latest_timestamp):
                                    latest_timestamp = sub_time
                                    latest_submission = submission
        elif guide_type == "slides":
            # Navigate topics -> submissions
            for topic in guide.get("topics", []):
                if topic.get("topic_title") == topic_id:
                    # Found the topic - check for user's submissions
                    for submission in topic.get("submissions", []):
                        if submission.get("user_id") == user_id:
                            sub_time = submission.get("last_interaction")
                            if latest_timestamp is None or (sub_time and sub_time > latest_timestamp):
                                latest_timestamp = sub_time
                                latest_submission = submission
    
    return latest_submission

def count_topic_attempts(user_id: str, study_guide_id: str, topic_id: str) -> int:
    """
    Counts the number of attempts for a specific topic.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        topic_id: The topic/section ID
        
    Returns:
        int: Number of attempts
    """
    # Find all submissions for this topic by this user
    mastery_data = db.topic_mastery_data.find_one({
        "study_guides.study_guide_id": study_guide_id
    })
    
    if not mastery_data:
        return 0
        
    attempt_count = 0
    
    # Traverse the nested structure to find topic submissions
    for guide in mastery_data.get("study_guides", []):
        if guide.get("study_guide_id") != study_guide_id:
            continue
            
        guide_type = guide.get("guide_type", "standard")
        
        if guide_type == "standard":
            # Navigate chapters -> sections -> submissions
            for chapter in guide.get("chapters", []):
                for section in chapter.get("sections", []):
                    if section.get("section_title") == topic_id:
                        # Found the section - count user submissions
                        attempt_count += sum(1 for sub in section.get("submissions", []) 
                                         if sub.get("user_id") == user_id)
        elif guide_type == "slides":
            # Navigate topics -> submissions
            for topic in guide.get("topics", []):
                if topic.get("topic_title") == topic_id:
                    # Found the topic - count user submissions
                    attempt_count += sum(1 for sub in topic.get("submissions", []) 
                                     if sub.get("user_id") == user_id)
    
    return attempt_count

def is_topic_mastered(user_id: str, study_guide_id: str, topic_id: str, threshold: MasteryThreshold = MASTERY_THRESHOLD) -> bool:
    """
    Check if a topic has been mastered by the user.
    A topic is considered mastered if the user's latest attempt reached the mastery threshold.
    
    Args:
        user_id: User ID
        study_guide_id: Study guide ID
        topic_id: Topic ID (section title or topic title)
        threshold: Mastery threshold settings
        
    Returns:
        Boolean indicating if the topic is mastered
    """
    try:
        # Get the latest mastery level
        mastery_level = calculate_topic_mastery(user_id, study_guide_id, topic_id)
        
        # Check against threshold
        return mastery_level >= threshold.accuracy_threshold
        
    except Exception as e:
        logger.error(f"Error checking if topic is mastered: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return False

def get_topic_prerequisites(study_guide_id: str, topic_id: str) -> List[str]:
    """
    Gets the prerequisites for a topic.
    
    Args:
        study_guide_id: The study guide ID
        topic_id: The topic/section ID
        
    Returns:
        List[str]: List of prerequisite topic IDs
    """
    # Try to find the study guide in both collections
    study_guide = db.study_guides.find_one({"_id": ObjectId(study_guide_id)})
    guide_type = "standard"
    
    if not study_guide:
        study_guide = db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)})
        guide_type = "slides"
        
    if not study_guide:
        logger.error(f"Study guide {study_guide_id} not found in any collection")
        return []
        
    prerequisites = []
    
    if guide_type == "standard":
        # Navigate chapters -> sections to find the topic
        for chapter in study_guide.get("chapters", []):
            for section in chapter.get("sections", []):
                if section.get("title") == topic_id:
                    # Found the section - extract prerequisites
                    return section.get("prerequisite_sections", [])
    elif guide_type == "slides":
        # Navigate topics to find the topic
        for topic in study_guide.get("topics", []):
            if topic.get("title") == topic_id:
                # Found the topic - extract prerequisites
                return topic.get("topic_prerequisites", [])
                
    return prerequisites

def is_topic_unlocked(user_id: str, study_guide_id: str, topic_id: str) -> Dict[str, Any]:
    """
    Check if a topic is unlocked based on prerequisite mastery.
    
    Returns:
        Dict: {"is_unlocked": bool, "prerequisites_met": List[str], "prerequisites_missing": List[str], "all_prerequisites_met": bool, "is_mastered": bool}
    """
    # --- Using DEV FLAG instead of environment variable --- 
    if DEV_UNLOCK_ALL_TESTS_FLAG:
        logger.warning(f"DEV MODE (FLAG): Forcing topic '{topic_id}' to be unlocked for user {user_id}")
        return {
            "is_unlocked": True,
            "is_mastered": True, # Assume mastered in dev unlock mode
            "prerequisites": [],
            "prerequisites_met": [],
            "prerequisites_missing": [],
            "all_prerequisites_met": True,
            "attempts_used": 0, # Default value
            "mastery_percentage": 100.0, # Default value
            "review_recommended": False # Default value
        }
    # --- END DEV FLAG CHECK ---
    
    # Get prerequisites for this topic
    prerequisites_ids = get_topic_prerequisites(study_guide_id, topic_id)
    
    if not prerequisites_ids:
        # No prerequisites means the topic is unlocked by default
        # --- BUG FIX ---
        # Calculate the actual status for the topic itself instead of defaulting to mastered
        topic_is_mastered_actual = is_topic_mastered(user_id, study_guide_id, topic_id)
        topic_mastery_percentage_actual = calculate_topic_mastery(user_id, study_guide_id, topic_id)
        topic_attempts_actual = count_topic_attempts(user_id, study_guide_id, topic_id)
        # Fetch review recommended status from the latest submission for this topic
        topic_submission_actual = db.test_submissions.find_one({
            "user_id": user_id,
            "study_guide_id": study_guide_id,
            # Assuming section_title holds the topic ID for both guide types here
            # If test_submissions collection structure differs, adjust this query
            "section_title": topic_id
        }, sort=[("submitted_at", -1)]) # Get the latest submission
        topic_review_recommended_actual = topic_submission_actual and topic_submission_actual.get("review_recommended", False)

        return {
            "is_unlocked": True, # Correct: unlocked if no prereqs
            "is_mastered": topic_is_mastered_actual, # Use calculated value
            "prerequisites": [],
            "prerequisites_met": [],
            "prerequisites_missing": [],
            "all_prerequisites_met": True,
            "attempts_used": topic_attempts_actual, # Use calculated value
            "mastery_percentage": topic_mastery_percentage_actual, # Use calculated value
            "review_recommended": topic_review_recommended_actual # Use calculated value
        }
        # --- END BUG FIX ---
    
    # Check each prerequisite
    prerequisite_statuses = []
    all_met = True
    
    # Import has_attempted_all function from mastery_service to check attempts
    from app.services.mastery_service import has_attempted_all
    
    for prereq_id in prerequisites_ids:
        # Get the title for this prerequisite
        prereq_title = get_topic_title(study_guide_id, prereq_id)
        
        # Check if this prerequisite is mastered
        is_mastered = is_topic_mastered(user_id, study_guide_id, prereq_id)
        mastery_level = calculate_topic_cumulative_mastery(user_id, study_guide_id, prereq_id)
        
        # Check if review_recommended or can_proceed is set
        prereq_submission = db.test_submissions.find_one({
            "user_id": user_id, 
            "study_guide_id": study_guide_id,
            "section_title": prereq_id
        })
        prereq_review_recommended = prereq_submission and prereq_submission.get("review_recommended", False)
        prereq_can_proceed = prereq_submission and prereq_submission.get("can_proceed", False)
        
        # Check if all attempts have been used
        prereq_attempted_all = has_attempted_all(user_id, study_guide_id, prereq_id)
        
        # Consider prerequisite met if either:
        # 1. Mastered, OR
        # 2. All attempts used (3/3), OR
        # 3. review_recommended is set, OR
        # 4. can_proceed is set
        prereq_met = is_mastered or prereq_attempted_all or prereq_review_recommended or prereq_can_proceed
        
        if not prereq_met:
            all_met = False
            
        # Get the completion date if mastered
        completed_on = None
        if is_mastered:
            latest_submission = get_topic_latest_submission(user_id, study_guide_id, prereq_id)
            if latest_submission:
                completed_on = latest_submission.get("last_interaction")
                
        # Create the prerequisite status
        prereq_status = PrerequisiteStatus(
            id=prereq_id,
            title=prereq_title,
            is_mastered=is_mastered,
            mastery_level=mastery_level,
            completed_on=completed_on
        )
        
        prerequisite_statuses.append(prereq_status)
    
    # --- Fetch status for the topic being checked --- 
    topic_submission = db.test_submissions.find_one({
        "user_id": user_id, 
        "study_guide_id": study_guide_id,
        "section_title": topic_id
    })
    topic_review_recommended = topic_submission and topic_submission.get("review_recommended", False)
    topic_attempts_used = count_topic_attempts(user_id, study_guide_id, topic_id)
    topic_mastery_percentage = calculate_topic_mastery(user_id, study_guide_id, topic_id)
    topic_is_mastered = topic_mastery_percentage >= MASTERY_THRESHOLD.accuracy_threshold
    # --- End fetching topic status ---
    
    return {
        "is_unlocked": all_met,
        "is_mastered": topic_is_mastered, # Use the mastery status of the topic itself
        "prerequisites": prerequisite_statuses,
        "prerequisites_met": [str(p.id) for p in prerequisite_statuses if p.is_mastered],
        "prerequisites_missing": [str(p.id) for p in prerequisite_statuses if not p.is_mastered],
        "all_prerequisites_met": all_met,
        "attempts_used": topic_attempts_used, # Use attempts for the topic itself
        "mastery_percentage": topic_mastery_percentage, # Use mastery % for the topic itself
        "review_recommended": topic_review_recommended # Use review status for the topic itself
    }

def get_topic_title(study_guide_id: str, topic_id: str) -> str:
    """
    Gets the title of a topic from the study guide.
    
    Args:
        study_guide_id: The study guide ID
        topic_id: The topic/section ID
        
    Returns:
        str: Topic title or the topic_id if not found
    """
    # Try to find the study guide in both collections
    study_guide = db.study_guides.find_one({"_id": ObjectId(study_guide_id)})
    guide_type = "standard"
    
    if not study_guide:
        study_guide = db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)})
        guide_type = "slides"
        
    if not study_guide:
        logger.error(f"Study guide {study_guide_id} not found in any collection")
        return topic_id  # Return the ID as fallback
        
    if guide_type == "standard":
        # Navigate chapters -> sections to find the topic
        for chapter in study_guide.get("chapters", []):
            for section in chapter.get("sections", []):
                if section.get("title") == topic_id:
                    return section.get("title", topic_id)
    elif guide_type == "slides":
        # Navigate topics to find the topic
        for topic in study_guide.get("topics", []):
            if topic.get("title") == topic_id:
                return topic.get("title", topic_id)
                
    return topic_id  # Return the ID as fallback

def get_test_prerequisites(study_guide_id: str, topic_id: str, test_id: str) -> List[str]:
    """
    Gets the prerequisites for a specific test within a topic.
    
    Args:
        study_guide_id: The study guide ID
        topic_id: The topic/section ID
        test_id: The test ID or question text
        
    Returns:
        List[str]: List of prerequisite test IDs
    """
    # Try to find the study guide in both collections
    study_guide = db.study_guides.find_one({"_id": ObjectId(study_guide_id)})
    guide_type = "standard"
    
    if not study_guide:
        study_guide = db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)})
        guide_type = "slides"
        
    if not study_guide:
        logger.error(f"Study guide {study_guide_id} not found in any collection")
        return []
    
    prerequisites = []
    
    if guide_type == "standard":
        # Navigate chapters -> sections -> quizzes/questions to find the test
        for chapter in study_guide.get("chapters", []):
            for section in chapter.get("sections", []):
                if section.get("title") == topic_id:
                    # Look through quizzes
                    quizzes_data = section.get("quizzes", [])
                    if isinstance(quizzes_data, list):
                        for quiz_item in quizzes_data:
                            if isinstance(quiz_item, dict) and "quizzes" in quiz_item:
                                quiz_content = quiz_item.get("quizzes", {})
                                # Check multiple choice questions
                                for mc_q in quiz_content.get("multiple_choice", []):
                                    if mc_q.get("question") == test_id:
                                        return mc_q.get("test_prerequisites", [])
                                # Check short answer questions
                                for sa_q in quiz_content.get("short_answer", []):
                                    if sa_q.get("question") == test_id:
                                        return sa_q.get("test_prerequisites", [])
    elif guide_type == "slides":
        # Navigate topics -> quizzes/questions to find the test
        for topic in study_guide.get("topics", []):
            if topic.get("title") == topic_id:
                # Look through quizzes
                quizzes_data = topic.get("quizzes", [])
                if isinstance(quizzes_data, list):
                    for quiz_item in quizzes_data:
                        if isinstance(quiz_item, dict) and "quizzes" in quiz_item:
                            quiz_content = quiz_item.get("quizzes", {})
                            # Check multiple choice questions
                            for mc_q in quiz_content.get("multiple_choice", []):
                                if mc_q.get("question") == test_id:
                                    return mc_q.get("test_prerequisites", [])
                            # Check short answer questions
                            for sa_q in quiz_content.get("short_answer", []):
                                if sa_q.get("question") == test_id:
                                    return sa_q.get("test_prerequisites", [])
    
    return prerequisites

def is_test_unlocked(user_id: str, study_guide_id: str, topic_id: str, test_id: str) -> Dict[str, Any]:
    """
    Checks if a specific test within a topic is unlocked.
    A test is unlocked if:
    1. The topic itself is unlocked.
    2. All prerequisite tests (if any) within the same topic are mastered.
    
    Returns:
        Dict: {"is_unlocked": bool, "prerequisites": List[str], "prerequisites_met": List[str], "prerequisites_missing": List[str]}
    """
    # --- Using DEV FLAG instead of environment variable --- 
    if DEV_UNLOCK_ALL_TESTS_FLAG:
        logger.warning(f"DEV MODE (FLAG): Forcing test '{test_id}' in topic '{topic_id}' to be unlocked for user {user_id}")
        return {
            "is_unlocked": True,
            "prerequisites": [],
            "prerequisites_met": [],
            "prerequisites_missing": [],
            "all_prerequisites_met": True
        }
    # --- END DEV FLAG CHECK ---
    
    # First check if the topic itself is unlocked
    topic_status = is_topic_unlocked(user_id, study_guide_id, topic_id)
    if not topic_status["is_unlocked"]:
        return {
            "is_unlocked": False,
            "prerequisites": topic_status["prerequisites"],
            "prerequisites_met": topic_status["prerequisites_met"],
            "prerequisites_missing": topic_status["prerequisites_missing"],
            "all_prerequisites_met": False
        }
    
    # Get test-specific prerequisites
    test_prereq_ids = get_test_prerequisites(study_guide_id, topic_id, test_id)
    
    # For slides-based guides, each topic may have prerequisites
    # Fetch the topic's prerequisites from the study guide
    topic_prereqs = []
    try:
        study_guide = db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)})
        if study_guide:
            for topic in study_guide.get("topics", []):
                if topic.get("title") == topic_id:
                    topic_prereqs = topic.get("topic_prerequisites", [])
                    break
    except Exception as e:
        logger.error(f"Error fetching topic prerequisites: {str(e)}")
    
    # If no prerequisites found, the test is unlocked
    if not test_prereq_ids and not topic_prereqs:
        return {
            "is_unlocked": True,
            "prerequisites": [],
            "prerequisites_met": [],
            "prerequisites_missing": [],
            "all_prerequisites_met": True
        }
    
    # Check each prerequisite topic
    prerequisite_statuses = []
    all_met = True
    
    # Import has_attempted_all function from mastery_service
    from app.services.mastery_service import has_attempted_all
    
    # First check topic prerequisites (these must be mastered or satisfy the conditions)
    for prereq_topic in topic_prereqs:
        # Check if mastered
        prereq_mastered = is_topic_mastered(user_id, study_guide_id, prereq_topic)
        
        # Fetch submission to check attempts and remediation status
        prereq_submission = db.test_submissions.find_one({
            "user_id": user_id, 
            "study_guide_id": study_guide_id,
            "section_title": prereq_topic
        })
        
        # Get attempts info
        attempt_number = prereq_submission.get("attempt_number", 1) if prereq_submission else 1
        max_attempts = MASTERY_THRESHOLD.max_attempts_before_remediation
        
        # Check if all attempts used, remediation viewed, and mastery achieved afterward
        prereq_attempted_all = has_attempted_all(user_id, study_guide_id, prereq_topic)
        
        # Consider prerequisite met ONLY if either:
        # 1. Mastered (≥80% accuracy), OR
        # 2. If 3+ attempts, then remediation viewed AND mastery achieved (checked by has_attempted_all)
        prereq_met = prereq_mastered or prereq_attempted_all
        
        # Calculate mastery level
        mastery_level = calculate_topic_cumulative_mastery(user_id, study_guide_id, prereq_topic)
        
        if not prereq_met:
            all_met = False
            
        # Get completion date if met
        completed_on = None
        if prereq_met:
            latest_submission = get_topic_latest_submission(user_id, study_guide_id, prereq_topic)
            if latest_submission:
                completed_on = latest_submission.get("last_interaction")
        
        # Add to prerequisites list
        prereq_status = PrerequisiteStatus(
            id=prereq_topic,
            title=prereq_topic,
            is_mastered=prereq_mastered,
            mastery_level=mastery_level,
            completed_on=completed_on
        )
        prerequisite_statuses.append(prereq_status)
    
    # Now check test-specific prerequisites if any
    for prereq_id in test_prereq_ids:
        # Check if this prerequisite test has been completed successfully
        prereq_mastered = False
        mastery_level = 0.0
        
        # Look for the prerequisite test in the user's submissions
        latest_submission = get_topic_latest_submission(user_id, study_guide_id, topic_id)
        if latest_submission:
            # Check this submission's questions
            for question in latest_submission.get("questions", []):
                question_text = None
                if isinstance(question.get("question"), str):
                    question_text = question.get("question")
                elif isinstance(question.get("question"), dict):
                    question_text = question.get("question", {}).get("question")
                
                if question_text == prereq_id:
                    # Found the prerequisite question
                    prereq_mastered = question.get("is_correct", False)
                    mastery_level = 100.0 if prereq_mastered else 0.0
                    break
        
        # For test-specific prerequisites, we still require mastery
        # This is because test-specific prerequisites are usually per-question
        # and don't have the concept of "attempts"
        if not prereq_mastered:
            all_met = False
            
        # Get completion date if mastered
        completed_on = None
        if prereq_mastered and latest_submission:
            completed_on = latest_submission.get("last_interaction")
            
        # Add to prerequisites list
        prereq_status = PrerequisiteStatus(
            id=prereq_id,
            title=prereq_id,  # Use ID as title for test prerequisites
            is_mastered=prereq_mastered,
            mastery_level=mastery_level,
            completed_on=completed_on
        )
        prerequisite_statuses.append(prereq_status)
    
    return {
        "is_unlocked": all_met,
        "prerequisites": [str(p.id) for p in prerequisite_statuses if p.is_mastered],
        "prerequisites_met": [str(p.id) for p in prerequisite_statuses if p.is_mastered],
        "prerequisites_missing": [str(p.id) for p in prerequisite_statuses if not p.is_mastered],
        "all_prerequisites_met": all_met
    }

def get_user_progress(user_id: str, study_guide_id: Optional[str] = None) -> UserProgressResponse:
    """
    Gets a comprehensive view of a user's progress across all study guides or a specific guide.
    
    Args:
        user_id: The user ID
        study_guide_id: Optional study guide ID to filter by
        
    Returns:
        UserProgressResponse: User's progress and access statuses
    """
    # Find all study guides (or the specific one if provided)
    study_guides = []
    
    if study_guide_id:
        # Try to find the specific guide in both collections
        standard_guide = db.study_guides.find_one({"_id": ObjectId(study_guide_id)})
        if standard_guide:
            study_guides.append({"guide": standard_guide, "type": "standard"})
        else:
            slides_guide = db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)})
            if slides_guide:
                study_guides.append({"guide": slides_guide, "type": "slides"})
    else:
        # Get all guides from both collections
        standard_guides = db.study_guides.find({})
        slides_guides = db.study_guides_slides.find({})
        
        for guide in standard_guides:
            study_guides.append({"guide": guide, "type": "standard"})
        for guide in slides_guides:
            study_guides.append({"guide": guide, "type": "slides"})
    
    # Create the response structure
    guide_statuses = []
    
    for guide_info in study_guides:
        guide = guide_info["guide"]
        guide_type = guide_info["type"]
        guide_id = str(guide.get("_id"))
        guide_title = guide.get("title", "Unknown Guide")
        
        # Process based on guide type
        if guide_type == "standard":
            # Process chapters -> sections
            chapter_statuses = []
            
            for chapter in guide.get("chapters", []):
                chapter_title = chapter.get("title", "Unknown Chapter")
                
                # Check chapter prerequisites
                chapter_prereqs = chapter.get("prerequisites", [])
                chapter_prereq_statuses = []
                all_chapter_prereqs_met = True
                
                for prereq_id in chapter_prereqs:
                    # Get status of this prerequisite chapter
                    is_prereq_mastered = is_topic_mastered(user_id, guide_id, prereq_id)
                    mastery_level = calculate_topic_cumulative_mastery(user_id, guide_id, prereq_id)
                    
                    if not is_prereq_mastered:
                        all_chapter_prereqs_met = False
                        
                    prereq_status = PrerequisiteStatus(
                        id=prereq_id,
                        title=get_topic_title(guide_id, prereq_id),
                        is_mastered=is_prereq_mastered,
                        mastery_level=mastery_level,
                        completed_on=None # Could retrieve from latest submission
                    )
                    
                    chapter_prereq_statuses.append(prereq_status)
                
                # Process sections within this chapter
                section_statuses = []
                section_mastery_scores = []
                
                for section in chapter.get("sections", []):
                    section_title = section.get("title", "Unknown Section")
                    
                    # Check section prerequisites
                    section_status = is_topic_unlocked(user_id, guide_id, section_title)
                    is_unlocked = section_status["is_unlocked"] and all_chapter_prereqs_met
                    
                    # Calculate section mastery
                    section_mastery = calculate_topic_cumulative_mastery(user_id, guide_id, section_title)
                    is_mastered = section_mastery >= MASTERY_THRESHOLD.accuracy_threshold
                    
                    if is_mastered:
                        section_mastery_scores.append(section_mastery)
                    
                    # Get tests in this section
                    section_tests = []
                    # This is a simplification - we would need to extract actual tests
                    # from the quizzes structure
                    
                    section_statuses.append(SectionAccessStatus(
                        section_title=section_title,
                        chapter_title=chapter_title,
                        is_unlocked=is_unlocked,
                        is_mastered=is_mastered,
                        cumulative_mastery=section_mastery,
                        tests=section_tests,
                        prerequisites=section_status["prerequisites"],
                        all_prerequisites_met=section_status["all_prerequisites_met"]
                    ))
                
                # Calculate chapter mastery - average of mastered sections
                chapter_mastery = sum(section_mastery_scores) / len(section_mastery_scores) if section_mastery_scores else 0.0
                is_chapter_mastered = chapter_mastery >= MASTERY_THRESHOLD.accuracy_threshold
                
                chapter_statuses.append(ChapterAccessStatus(
                    chapter_title=chapter_title,
                    is_unlocked=all_chapter_prereqs_met,
                    is_mastered=is_chapter_mastered,
                    cumulative_mastery=chapter_mastery,
                    sections=section_statuses,
                    prerequisites=chapter_prereq_statuses,
                    all_prerequisites_met=all_chapter_prereqs_met
                ))
            
            # Calculate guide mastery
            guide_mastery_scores = [ch.cumulative_mastery for ch in chapter_statuses if ch.is_mastered]
            guide_mastery = sum(guide_mastery_scores) / len(guide_mastery_scores) if guide_mastery_scores else 0.0
            is_guide_mastered = guide_mastery >= MASTERY_THRESHOLD.accuracy_threshold
            
            guide_statuses.append(StudyGuideAccessStatus(
                study_guide_id=guide_id,
                study_guide_title=guide_title,
                guide_type=guide_type,
                is_mastered=is_guide_mastered,
                cumulative_mastery=guide_mastery,
                chapters=chapter_statuses,
                topics=[] # Empty for standard guides
            ))
            
        elif guide_type == "slides":
            # Process topics directly
            topic_statuses = []
            topic_mastery_scores = []
            
            for topic in guide.get("topics", []):
                topic_title = topic.get("title", "Unknown Topic")
                
                # Check topic prerequisites
                topic_status = is_topic_unlocked(user_id, guide_id, topic_title)
                
                # Calculate topic mastery
                topic_mastery = calculate_topic_cumulative_mastery(user_id, guide_id, topic_title)
                is_mastered = topic_mastery >= MASTERY_THRESHOLD.accuracy_threshold
                
                if is_mastered:
                    topic_mastery_scores.append(topic_mastery)
                
                # Get tests for this topic (simplified)
                topic_tests = []
                
                topic_statuses.append(SectionAccessStatus(
                    section_title=topic_title,
                    chapter_title=None, # No chapters in slides
                    is_unlocked=topic_status["is_unlocked"],
                    is_mastered=is_mastered,
                    cumulative_mastery=topic_mastery,
                    tests=topic_tests,
                    prerequisites=topic_status["prerequisites"],
                    all_prerequisites_met=topic_status["all_prerequisites_met"]
                ))
            
            # Calculate guide mastery
            guide_mastery = sum(topic_mastery_scores) / len(topic_mastery_scores) if topic_mastery_scores else 0.0
            is_guide_mastered = guide_mastery >= MASTERY_THRESHOLD.accuracy_threshold
            
            guide_statuses.append(StudyGuideAccessStatus(
                study_guide_id=guide_id,
                study_guide_title=guide_title,
                guide_type=guide_type,
                is_mastered=is_guide_mastered,
                cumulative_mastery=guide_mastery,
                chapters=[], # Empty for slides
                topics=topic_statuses
            ))
    
    return UserProgressResponse(
        user_id=user_id,
        message=f"Retrieved progress for user {user_id}",
        study_guides=guide_statuses
    )

def update_submission_with_mastery_status(
    user_id: str, 
    study_guide_id: str, 
    topic_id: str, 
    submission_id: str, 
    threshold: MasteryThreshold = MASTERY_THRESHOLD
) -> bool:
    """
    Updates a submission with mastery status information.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        topic_id: The topic/section ID
        submission_id: The submission ID
        threshold: Mastery threshold settings
        
    Returns:
        bool: True if update was successful, False otherwise
    """
    try:
        # Determine the guide type
        guide_type = "standard"
        if db.study_guides_slides.find_one({"_id": ObjectId(study_guide_id)}):
            guide_type = "slides"
        
        # Find the submission
        filter_query = {
            "study_guides.study_guide_id": study_guide_id
        }
        
        # Get the submission based on guide type
        submission_path = None
        
        if guide_type == "standard":
            submission_path = {
                "study_guides.$[sg].chapters.$[ch].sections.$[sc].submissions.$[sub]": {
                    "mastered": False, # Will be updated
                    "attempt_number": 1 # Will be calculated
                }
            }
            array_filters = [
                {"sg.study_guide_id": study_guide_id},
                {"ch.sections": {"$elemMatch": {"section_title": topic_id}}},
                {"sc.section_title": topic_id},
                {"sub.submission_id": submission_id}
            ]
        else:  # slides
            submission_path = {
                "study_guides.$[sg].topics.$[tp].submissions.$[sub]": {
                    "mastered": False, # Will be updated
                    "attempt_number": 1 # Will be calculated
                }
            }
            array_filters = [
                {"sg.study_guide_id": study_guide_id},
                {"tp.topic_title": topic_id},
                {"sub.submission_id": submission_id}
            ]
        
        # Get the submission to check accuracy rate
        mastery_data = db.topic_mastery_data.find_one(filter_query)
        if not mastery_data:
            logger.error(f"No mastery data found for guide {study_guide_id}")
            return False
        
        # Find the submission and determine mastery status
        submission = None
        attempt_count = 0
        
        for guide in mastery_data.get("study_guides", []):
            if guide.get("study_guide_id") != study_guide_id:
                continue
                
            if guide_type == "standard":
                for chapter in guide.get("chapters", []):
                    for section in chapter.get("sections", []):
                        if section.get("section_title") == topic_id:
                            # Count attempts before this submission
                            attempt_count = sum(1 for sub in section.get("submissions", []) 
                                               if sub.get("user_id") == user_id)
                            # Find this specific submission
                            submission = next((sub for sub in section.get("submissions", []) 
                                              if sub.get("submission_id") == submission_id), None)
            else:  # slides
                for topic in guide.get("topics", []):
                    if topic.get("topic_title") == topic_id:
                        # Count attempts before this submission
                        attempt_count = sum(1 for sub in topic.get("submissions", []) 
                                           if sub.get("user_id") == user_id)
                        # Find this specific submission
                        submission = next((sub for sub in topic.get("submissions", []) 
                                          if sub.get("submission_id") == submission_id), None)
        
        if not submission:
            logger.error(f"Submission {submission_id} not found for topic {topic_id}")
            return False
        
        # Calculate mastery
        accuracy_rate = submission.get("accuracy_rate", 0)
        is_mastered = accuracy_rate >= threshold.accuracy_threshold
        
        # Update the submission with mastery status
        update_query = {
            "$set": submission_path
        }
        
        # Set the actual values
        if guide_type == "standard":
            update_query["$set"]["study_guides.$[sg].chapters.$[ch].sections.$[sc].submissions.$[sub].mastered"] = is_mastered
            update_query["$set"]["study_guides.$[sg].chapters.$[ch].sections.$[sc].submissions.$[sub].attempt_number"] = attempt_count + 1
        else:  # slides
            update_query["$set"]["study_guides.$[sg].topics.$[tp].submissions.$[sub].mastered"] = is_mastered
            update_query["$set"]["study_guides.$[sg].topics.$[tp].submissions.$[sub].attempt_number"] = attempt_count + 1
        
        # Update the submission
        result = db.topic_mastery_data.update_one(
            filter_query,
            update_query,
            array_filters=array_filters
        )
        
        # Update the section mastery status
        update_section_mastery_status(user_id, study_guide_id, topic_id, guide_type, threshold)
        
        return result.modified_count > 0
        
    except Exception as e:
        logger.error(f"Error updating submission with mastery status: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

def update_section_mastery_status(
    user_id: str,
    study_guide_id: str,
    topic_id: str,
    guide_type: str,
    threshold: MasteryThreshold = MASTERY_THRESHOLD
) -> bool:
    """
    Updates the mastery status of a section/topic based on cumulative mastery.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        topic_id: The topic/section ID
        guide_type: The guide type ("standard" or "slides")
        threshold: Mastery threshold settings
        
    Returns:
        bool: True if update was successful, False otherwise
    """
    try:
        # Calculate cumulative mastery for this topic
        cumulative_mastery = calculate_topic_cumulative_mastery(user_id, study_guide_id, topic_id)
        is_mastered = cumulative_mastery >= threshold.accuracy_threshold
        
        # Check prerequisites status
        prereq_status = is_topic_unlocked(user_id, study_guide_id, topic_id)
        is_locked = not prereq_status["is_unlocked"]
        
        # Update path and filters based on guide type
        filter_query = {
            "study_guides.study_guide_id": study_guide_id
        }
        
        update_query = None
        array_filters = None
        
        if guide_type == "standard":
            update_query = {
                "$set": {
                    "study_guides.$[sg].chapters.$[ch].sections.$[sc].mastered": is_mastered,
                    "study_guides.$[sg].chapters.$[ch].sections.$[sc].cumulative_mastery": cumulative_mastery,
                    "study_guides.$[sg].chapters.$[ch].sections.$[sc].is_locked": is_locked
                }
            }
            array_filters = [
                {"sg.study_guide_id": study_guide_id},
                {"ch.sections": {"$elemMatch": {"section_title": topic_id}}},
                {"sc.section_title": topic_id}
            ]
        else:  # slides
            update_query = {
                "$set": {
                    "study_guides.$[sg].topics.$[tp].mastered": is_mastered,
                    "study_guides.$[sg].topics.$[tp].cumulative_mastery": cumulative_mastery,
                    "study_guides.$[sg].topics.$[tp].is_locked": is_locked
                }
            }
            array_filters = [
                {"sg.study_guide_id": study_guide_id},
                {"tp.topic_title": topic_id}
            ]
        
        # Update the section/topic
        result = db.topic_mastery_data.update_one(
            filter_query,
            update_query,
            array_filters=array_filters
        )
        
        return result.modified_count > 0
        
    except Exception as e:
        logger.error(f"Error updating section mastery status: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False 