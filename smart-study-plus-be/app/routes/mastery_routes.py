from fastapi import APIRouter, HTTPException
from typing import Optional, List, Dict
from bson import ObjectId
from app.database.connection import db
from app.schemas.topic_mastery_schemas import (
    TopicMasteryResponse,
    UpdateTopicMasteryRequest,
    GenerateAdaptiveTestRequest,
    AdaptiveTestResponse,
    ListAdaptiveTestsResponse,
    ExistingAdaptiveTestInfo,
    AdaptiveTestSubmissionRequest,
    AdaptiveTestSubmissionResponse,
    AdaptiveTestSubmissionData,
    ListAdaptiveTestSubmissionsResponse,
    UserProgressResponse,
    TestAccessStatus,
    MasteryThreshold,
    RetryTestRequest,
    RemediationRequest,
    RemediationResponse,
    RemediationContent,
    RemediationStatusUpdate, 
    RemediationStatusUpdateResponse
)
from app.schemas.tests_schema import (
    RetryTestResponse,
    TestAttemptData,
    RemédiationStatusUpdate
)
from app.services.mastery_service import (
    update_topic_mastery_data, 
    check_topic_eligibility, 
    generate_adaptive_test,
    get_knowledge_gaps,
    generate_remediation_content,
    sync_mastery_status
)
from app.services.bloom_mastery_service import (
    calculate_test_mastery,
    is_topic_mastered,
    is_topic_unlocked,
    is_test_unlocked,
    get_user_progress,
    update_submission_with_mastery_status,
    update_section_mastery_status,
    count_topic_attempts,
    MASTERY_THRESHOLD,
    calculate_topic_mastery
)
import logging
from datetime import datetime, timezone
from fastapi.encoders import jsonable_encoder
import uuid

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

router = APIRouter()

# Get mastery threshold for remediation
MASTERY_THRESHOLD = MasteryThreshold()

@router.get("/mastery/{user_id}", response_model=TopicMasteryResponse)
def get_user_topic_mastery(user_id: str, study_guide_id: Optional[str] = None):
    try:
        # Base query to fetch the mastery document
        query = {"user_id": user_id}
        mastery_doc = db.topic_mastery_data.find_one(query)
        logger.info(f"Mastery document found for query {query}: {mastery_doc is not None}")

        if not mastery_doc or not mastery_doc.get("study_guides"):
            logger.info(f"No mastery document or study guides found for user {user_id}")
            return TopicMasteryResponse(message="No topic mastery data found for the user", mastery_data=None)

        # Filter study guides based on optional study_guide_id parameter
        target_study_guides_raw = mastery_doc.get("study_guides", [])
        if study_guide_id:
            target_study_guides_raw = [sg for sg in target_study_guides_raw if sg.get("study_guide_id") == study_guide_id]
            logger.info(f"Filtered to {len(target_study_guides_raw)} study guides based on ID: {study_guide_id}")

        # Process target guides to filter/transform for the specific user and response structure
        filtered_response_guides = []
        for guide in target_study_guides_raw:
            guide_type = guide.get("guide_type", "standard") # Default to standard if type not stored
            logger.debug(f"Processing guide '{guide.get('study_guide_title')}' with type: {guide_type}")
            
            response_chapters = [] # Chapters structure for the final response

            if guide_type == 'standard':
                # Process standard structure: chapters -> sections
                for chapter in guide.get("chapters", []):
                    filtered_sections = []
                    for section in chapter.get("sections", []):
                        user_submissions = [
                            sub for sub in section.get("submissions", [])
                            if sub.get("user_id") == user_id
                        ]
                        if user_submissions:
                            logger.debug(f"Standard: Found {len(user_submissions)} submissions for user {user_id} in section '{section.get('section_title')}'")
                            # Convert ObjectIds to strings
                            for sub in user_submissions:
                                if isinstance(sub.get("_id"), ObjectId):
                                    sub["_id"] = str(sub["_id"])
                                if "questions" in sub and isinstance(sub["questions"], list):
                                    for q_sub in sub["questions"]:
                                        if isinstance(q_sub.get("_id"), ObjectId):
                                            q_sub["_id"] = str(q_sub["_id"])
                            
                            filtered_sections.append({
                                "section_title": section.get("section_title", ""),
                                "submissions": user_submissions
                            })
                    
                    if filtered_sections: # Only include chapter if it has sections with user data
                        logger.debug(f"Standard: Adding chapter '{chapter.get('chapter_title')}' with {len(filtered_sections)} sections for user {user_id}")
                        response_chapters.append({
                            "chapter_title": chapter.get("chapter_title", ""),
                            "sections": filtered_sections
                        })

            elif guide_type == 'slides':
                # Process slides structure: topics -> submissions
                # Transform into a single chapter ("All Topics") with sections for each topic
                slides_sections = []
                for topic in guide.get("topics", []):
                     user_submissions = [
                         sub for sub in topic.get("submissions", [])
                         if sub.get("user_id") == user_id
                     ]
                     if user_submissions:
                         logger.debug(f"Slides: Found {len(user_submissions)} submissions for user {user_id} in topic '{topic.get('topic_title')}'")
                         # Convert ObjectIds to strings
                         for sub in user_submissions:
                             if isinstance(sub.get("_id"), ObjectId):
                                 sub["_id"] = str(sub["_id"])
                             if "questions" in sub and isinstance(sub["questions"], list):
                                 for q_sub in sub["questions"]:
                                     if isinstance(q_sub.get("_id"), ObjectId):
                                         q_sub["_id"] = str(q_sub["_id"])

                         slides_sections.append({
                             "section_title": topic.get("topic_title", ""), # Use topic_title as section_title
                             "submissions": user_submissions
                         })
                
                if slides_sections: # Only add the "All Topics" chapter if there are sections with user data
                    logger.debug(f"Slides: Creating 'All Topics' chapter with {len(slides_sections)} sections (topics) for user {user_id}")
                    response_chapters.append({
                        "chapter_title": "All Topics", # Standardized chapter name for slides in response
                        "sections": slides_sections
                    })
            
            # Only include the study guide in the response if it contains chapters/topics with user data
            if response_chapters:
                 logger.debug(f"Adding study guide '{guide.get('study_guide_title')}' with {len(response_chapters)} chapters (transformed) for user {user_id}")
                 filtered_response_guides.append({
                    "study_guide_title": guide.get("study_guide_title", ""),
                    "study_guide_id": guide.get("study_guide_id", ""),
                    # "guide_type": guide_type, # Optionally include guide_type in response if needed by frontend
                    "chapters": response_chapters # Use the processed chapters/transformed topics
                })

        if not filtered_response_guides:
             logger.info(f"After filtering/transforming, no study guides with relevant data found for user {user_id}")
             return TopicMasteryResponse(
                 message="No topic mastery data found for the user for the specified criteria",
                 mastery_data=None
             )

        logger.info(f"Successfully filtered/transformed mastery data for user {user_id}. Returning {len(filtered_response_guides)} study guides.")
        return TopicMasteryResponse(
            message="Topic mastery data retrieved successfully",
            mastery_data={"study_guides": filtered_response_guides}
        )
        
    except Exception as e:
        logger.error(f"Error retrieving topic mastery data for user {user_id}: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error retrieving topic mastery data: {str(e)}")

@router.get("/mastery/{user_id}/{study_guide_id}/{topic_id}", response_model=TopicMasteryResponse)
def get_user_topic_specific_mastery(user_id: str, study_guide_id: str, topic_id: str):
    try:
        filter_query = {
            "study_guides.study_guide_id": study_guide_id,
            # Adjust filter for nested structure if needed, but this endpoint might be less relevant now
            "study_guides.chapters.sections.section_title": topic_id 
        }
        
        # This query might need significant adjustment for the new structure
        # It's simpler to fetch the guide/chapter and filter in Python like the main endpoint
        mastery_doc = db.topic_mastery_data.find_one({"study_guides.study_guide_id": study_guide_id})
        
        if not mastery_doc:
            return TopicMasteryResponse(
                message="No topic mastery data found for the specified study guide",
                mastery_data=None
            )

        # Python-based filtering for specific topic (section)
        found_topic_data = None
        for guide in mastery_doc.get("study_guides", []):
            if guide.get("study_guide_id") == study_guide_id:
                for chapter in guide.get("chapters", []):
                    for section in chapter.get("sections", []):
                        if section.get("section_title") == topic_id:
                            user_submissions = [
                                sub for sub in section.get("submissions", [])
                                if sub.get("user_id") == user_id
                            ]
                            if user_submissions:
                                # Format submission IDs
                                for sub in user_submissions:
                                     if isinstance(sub.get("_id"), ObjectId):
                                         sub["_id"] = str(sub["_id"])
                                # Construct the response structure for this specific topic
                                found_topic_data = {
                                    "study_guides": [{
                                        "study_guide_title": guide.get("study_guide_title"),
                                        "study_guide_id": guide.get("study_guide_id"),
                                        "chapters": [{
                                            "chapter_title": chapter.get("chapter_title"),
                                            "sections": [{
                                                "section_title": section.get("section_title"),
                                                "submissions": user_submissions
                                            }]
                                        }]
                                    }]
                                }
                                break # Topic found
                    if found_topic_data: break # Chapter processed
            if found_topic_data: break # Guide processed

        if not found_topic_data:
             return TopicMasteryResponse(
                 message="No mastery data found for the user on this specific topic",
                 mastery_data=None
             )
        
        return TopicMasteryResponse(
            message="Topic mastery data retrieved successfully",
            mastery_data=found_topic_data
        )

    except Exception as e:
        logger.error(f"Error retrieving specific topic mastery data: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error retrieving specific topic mastery data: {str(e)}")

@router.post("/mastery/update", response_model=TopicMasteryResponse)
def update_mastery_data_endpoint(request: UpdateTopicMasteryRequest):
    try:
        # Get the test submission
        submission = db.test_submissions.find_one({"_id": ObjectId(request.test_submission_id)})
        
        if not submission:
            return TopicMasteryResponse(
                message="Test submission not found",
                mastery_data=None
            )
        
        # --- Determine Guide Type ---
        guide_type = 'standard' # Default
        if db.study_guides_slides.find_one({"_id": ObjectId(request.study_guide_id)}, {"_id": 1}):
            guide_type = 'slides'
            logger.info(f"Determined guide type as 'slides' for guide ID: {request.study_guide_id}")
        elif db.study_guides.find_one({"_id": ObjectId(request.study_guide_id)}, {"_id": 1}):
            guide_type = 'standard'
            logger.info(f"Determined guide type as 'standard' for guide ID: {request.study_guide_id}")
        else:
            logger.warning(f"Could not determine guide type for ID: {request.study_guide_id}. Submission associated guide not found in 'study_guides' or 'study_guides_slides'. Defaulting to 'standard'.")
            
        # Extract questions from the submission
        questions = submission.get("questions", [])
        
        # Update topic mastery data using the service function (synchronous call)
        success = update_topic_mastery_data(
            user_id=request.user_id,
            test_id=request.test_id,
            study_guide_id=request.study_guide_id,
            submission_id=request.test_submission_id,
            questions=questions,
            section_title=submission.get("section_title"),
            chapter_title=submission.get("chapter_title"),
            guide_type=guide_type
        )
        
        if success:
            # BLOOM ENHANCEMENT: Update mastery status for the submission and section
            section_title = submission.get("section_title", "Unknown Section")
            # We need to extract the correct submission ID from the updated data - it might differ from request.test_submission_id
            # Let's search for the latest submission in the topic's submissions
            mastery_data = db.topic_mastery_data.find_one({
                "study_guides.study_guide_id": request.study_guide_id
            })
            
            if mastery_data:
                for guide in mastery_data.get("study_guides", []):
                    if guide.get("study_guide_id") != request.study_guide_id:
                        continue
                    
                    if guide_type == 'standard':
                        for chapter in guide.get("chapters", []):
                            for section in chapter.get("sections", []):
                                if section.get("section_title") == section_title:
                                    # Found the section - update mastery status for all submissions by this user
                                    for sub in section.get("submissions", []):
                                        if sub.get("user_id") == request.user_id:
                                            sub_id = str(sub.get("_id", sub.get("submission_id", "")))
                                            update_submission_with_mastery_status(
                                                request.user_id, 
                                                request.study_guide_id, 
                                                section_title, 
                                                sub_id
                                            )
                    elif guide_type == 'slides':
                        for topic in guide.get("topics", []):
                            if topic.get("topic_title") == section_title:
                                # Found the topic - update mastery status for all submissions by this user
                                for sub in topic.get("submissions", []):
                                    if sub.get("user_id") == request.user_id:
                                        sub_id = str(sub.get("_id", sub.get("submission_id", "")))
                                        update_submission_with_mastery_status(
                                            request.user_id, 
                                            request.study_guide_id, 
                                            section_title, 
                                            sub_id
                                        )
            
            # Update section mastery status
            update_section_mastery_status(
                request.user_id,
                request.study_guide_id,
                section_title,
                guide_type
            )
            
            return TopicMasteryResponse(
                message="Topic mastery data updated successfully",
                mastery_data=None
            )
        else:
            return TopicMasteryResponse(
                message="Failed to update topic mastery data",
                mastery_data=None
            )
    except Exception as e:
        logger.error(f"Error updating topic mastery data via endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error updating topic mastery data: {str(e)}")

@router.post("/mastery/generate-adaptive-test", response_model=AdaptiveTestResponse)
def generate_adaptive_test_endpoint(request: GenerateAdaptiveTestRequest):
    """Endpoint to generate an adaptive test for a specific chapter."""
    try:
        # NOTE: Eligibility check is now handled *within* generate_adaptive_test
        # is_eligible = check_topic_eligibility(
        #     user_id=request.user_id,
        #     study_guide_id=request.study_guide_id,
        #     chapter_title=request.chapter_title
        # )
        # 
        # if not is_eligible:
        #     logger.info(f"User {request.user_id} not eligible for adaptive test on chapter '{request.chapter_title}'. Prerequisite tests not completed.")
        #     # Return a specific message indicating ineligibility
        #     return AdaptiveTestResponse(message="Not eligible for adaptive test yet. Please complete all standard practice tests for this chapter first.", practice_test=None)
            
        # logger.info(f"User {request.user_id} IS eligible for adaptive test on chapter '{request.chapter_title}'. Proceeding with generation.")

        # Generate the adaptive test using the service function (with chapter_title)
        # Capture the tuple return value: (test_data, reason)
        adaptive_test_data, reason = generate_adaptive_test(
            user_id=request.user_id,
            study_guide_id=request.study_guide_id,
            chapter_title=request.chapter_title
        )

        # Check the reason if data is None
        if not adaptive_test_data:
            # Use the specific reason returned by the service in the message
            message = reason or "Failed to generate adaptive test. Please try again later."
            logger.warning(f"Adaptive test generation failed for chapter '{request.chapter_title}'. Reason: {message}")
            # Return the specific message from the service
            return AdaptiveTestResponse(message=message, practice_test=None)

        # If successful, return the test data
        return AdaptiveTestResponse(message="Adaptive test generated successfully for the chapter.", practice_test=adaptive_test_data)
        
    except Exception as e:
        logger.error(f"Error in generate_adaptive_test_endpoint: {str(e)}")
        # Ensure generic errors are also caught and logged
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Failed to generate adaptive test: {str(e)}")

@router.get("/adaptive-tests/{user_id}", response_model=ListAdaptiveTestsResponse)
def list_user_adaptive_tests(user_id: str, study_guide_id: Optional[str] = None):
    """Retrieve a list of adaptive tests generated for a user, optionally filtered by study guide."""
    try:
        query = {
            # Optional: Add filter if adaptive tests store user info directly
            # "generated_for_user": user_id 
            # Filter by test_type to be explicit, though it's a dedicated collection
            "test_type": "adaptive" 
        }
        if study_guide_id:
            query["study_guide_id"] = study_guide_id
            logger.info(f"Listing adaptive tests for user {user_id}, filtered by guide {study_guide_id}")
        else:
             logger.info(f"Listing all adaptive tests for user {user_id}") # Modify log if user filter is added
        
        # Query the dedicated adaptive_tests collection
        tests_cursor = db.adaptive_tests.find(query, {
            "_id": 0, # Exclude MongoDB ObjectId
            "practice_test_id": 1,
            "study_guide_id": 1,
            "study_guide_title": 1,
            "chapter_title": 1,
            "created_at": 1,
            "test_type": 1
        })
        
        # Convert cursor to list and validate with Pydantic model
        existing_tests = [
            ExistingAdaptiveTestInfo(**test_data) for test_data in tests_cursor
        ]

        logger.info(f"Found {len(existing_tests)} existing adaptive tests for the criteria.")
        
        return ListAdaptiveTestsResponse(
            message=f"Found {len(existing_tests)} adaptive tests.",
            adaptive_tests=existing_tests
        )

    except Exception as e:
        logger.error(f"Error listing adaptive tests for user {user_id}: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        # Return an empty list on error, or raise HTTPException
        # raise HTTPException(status_code=500, detail=f"Error listing adaptive tests: {str(e)}")
        return ListAdaptiveTestsResponse(
            message=f"Error listing adaptive tests: {str(e)}",
            adaptive_tests=[]
        )

# --- Adaptive Test Submission Endpoint ---

@router.post("/adaptive-tests/submit", response_model=AdaptiveTestSubmissionResponse)
def submit_adaptive_test(request: AdaptiveTestSubmissionRequest):
    """Receives the results of a completed adaptive test and saves it to a dedicated collection."""
    try:
        logger.info(f"Received adaptive test submission for user {request.user_id}, test {request.practice_test_id}")

        # Determine if this is a retry and get the attempt number
        attempt_number = 1
        needs_remediation = False
        can_retry = True
        attempts_remaining = MASTERY_THRESHOLD.max_attempts_before_remediation
        
        if request.is_retry and request.previous_attempt_id:
            # Find the previous submission to get the attempt number
            previous_submission = db.adaptive_tests_submissions.find_one({"submission_id": request.previous_attempt_id})
            if previous_submission:
                attempt_number = previous_submission.get("attempt_number", 0) + 1
                logger.info(f"This is attempt #{attempt_number} for test {request.practice_test_id}")
        
        # Check if mastery was achieved in this attempt
        mastered = request.accuracy >= MASTERY_THRESHOLD.accuracy_threshold
        
        # Check if remediation is needed
        if not mastered and attempt_number >= MASTERY_THRESHOLD.max_attempts_before_remediation:
            needs_remediation = True
            can_retry = False  # Can't retry until remediation is done
            attempts_remaining = 0
        else:
            attempts_remaining = max(0, MASTERY_THRESHOLD.max_attempts_before_remediation - attempt_number)

        # Create the data object to store, including server-side fields
        submission_data = AdaptiveTestSubmissionData(
            **request.model_dump(),
            # submission_id is generated by default_factory in schema
            # submitted_at is generated by default_factory in schema
            attempt_number=attempt_number,
            mastered=mastered,
            needs_remediation=needs_remediation,
            remediation_provided=False
        )

        # Use jsonable_encoder to ensure proper BSON types (like datetime)
        submission_dict = jsonable_encoder(submission_data)

        # Save to the dedicated 'adaptive_tests_submissions' collection
        insert_result = db.adaptive_tests_submissions.insert_one(submission_dict)

        if not insert_result.inserted_id:
            logger.error(f"Failed to insert adaptive test submission for test {request.practice_test_id}")
            raise HTTPException(status_code=500, detail="Failed to save adaptive test submission.")

        # We get the submission_id from the data object *before* encoding
        submission_id_str = submission_data.submission_id
        logger.info(f"Successfully saved adaptive test submission with ID: {submission_id_str}")

        # If this is a retry, update the previous submission to link to this one
        if request.is_retry and request.previous_attempt_id:
            db.adaptive_tests_submissions.update_one(
                {"submission_id": request.previous_attempt_id},
                {"$set": {"next_attempt_id": submission_id_str}}
            )

        return AdaptiveTestSubmissionResponse(
            message="Adaptive test submission received successfully.",
            submission_id=submission_id_str,
            mastered=mastered,
            needs_remediation=needs_remediation,
            attempt_number=attempt_number,
            attempts_remaining=attempts_remaining,
            can_retry=can_retry
        )

    except Exception as e:
        logger.error(f"Error submitting adaptive test for user {request.user_id}, test {request.practice_test_id}: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error submitting adaptive test: {str(e)}")


# --- Endpoint to List Adaptive Test Submissions ---

@router.get("/adaptive-tests/submissions/{user_id}", response_model=ListAdaptiveTestSubmissionsResponse)
def list_adaptive_test_submissions(user_id: str, practice_test_id: Optional[str] = None):
    """Retrieves adaptive test submissions for a user, optionally filtered by test ID."""
    try:
        query = {"user_id": user_id}
        if practice_test_id:
            query["practice_test_id"] = practice_test_id
            logger.info(f"Listing adaptive test submissions for user {user_id}, test {practice_test_id}")
        else:
            logger.info(f"Listing all adaptive test submissions for user {user_id}")

        # Query the adaptive_tests_submissions collection
        submissions_cursor = db.adaptive_tests_submissions.find(query)

        # Convert cursor to list and validate with Pydantic model
        # Need to handle potential ObjectId in _id if it exists, although our schema maps to submission_id
        submissions_list = []
        for sub_data in submissions_cursor:
            # Map _id from DB to submission_id if necessary, though schema default handles creation
            if '_id' in sub_data and 'submission_id' not in sub_data:
                 sub_data['submission_id'] = str(sub_data['_id'])
            
            # Convert datetime if needed (though jsonable_encoder on save helps)
            if isinstance(sub_data.get('submitted_at'), datetime):
                 sub_data['submitted_at'] = sub_data['submitted_at'].isoformat()

            try:
                # Validate each submission against the Pydantic model
                validated_sub = AdaptiveTestSubmissionData(**sub_data)
                submissions_list.append(validated_sub)
            except Exception as pydantic_error: # Catch validation errors
                logger.warning(f"Skipping submission due to validation error: {pydantic_error}. Data: {sub_data}")


        logger.info(f"Found {len(submissions_list)} adaptive test submissions for the criteria.")

        return ListAdaptiveTestSubmissionsResponse(
            message=f"Found {len(submissions_list)} adaptive test submissions.",
            submissions=submissions_list
        )

    except Exception as e:
        logger.error(f"Error listing adaptive test submissions for user {user_id}: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        # Return an empty list on error
        return ListAdaptiveTestSubmissionsResponse(
            message=f"Error listing adaptive test submissions: {str(e)}",
            submissions=[]
        )

# --- New endpoints for Bloom's Mastery Learning Model ---

@router.get("/mastery/user-progress/{user_id}", response_model=UserProgressResponse)
def get_user_mastery_progress(user_id: str, study_guide_id: Optional[str] = None):
    """
    Get a comprehensive view of a user's progress across all study guides or a specific guide.
    Includes mastery status, locked/unlocked status, prerequisites, etc.
    """
    try:
        # Get user progress using the Bloom's Mastery Model service
        progress = get_user_progress(user_id, study_guide_id)
        return progress
    except Exception as e:
        logger.error(f"Error retrieving user progress for user {user_id}: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error retrieving user progress: {str(e)}")

@router.get("/mastery/topic-status/{user_id}/{study_guide_id}/{topic_id}")
def check_topic_status(user_id: str, study_guide_id: str, topic_id: str):
    """
    Check if a topic is unlocked and mastered for a user.
    """
    try:
        # Check if the topic is unlocked
        unlock_status = is_topic_unlocked(user_id, study_guide_id, topic_id)
        
        # Check if the topic is mastered
        is_mastered = is_topic_mastered(user_id, study_guide_id, topic_id)
        
        # Convert prerequisites (list of Pydantic models) to list of dictionaries
        prerequisites_list = unlock_status.get("prerequisites", [])
        prerequisites_dict_list = [
            {"id": p.id, "title": p.title} for p in prerequisites_list
        ]
        
        # Return the status with prerequisites as dicts
        return {
            "user_id": user_id,
            "study_guide_id": study_guide_id,
            "topic_id": topic_id,
            "is_unlocked": unlock_status["is_unlocked"],
            "is_mastered": is_mastered,
            "prerequisites": prerequisites_dict_list, # Use the list of dicts
            "all_prerequisites_met": unlock_status["all_prerequisites_met"]
        }
    except Exception as e:
        logger.error(f"Error checking topic status for user {user_id}, topic {topic_id}: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error checking topic status: {str(e)}")

@router.get("/mastery/test-status/{user_id}/{study_guide_id}/{topic_id}/{test_id}")
def check_test_status(user_id: str, study_guide_id: str, topic_id: str, test_id: str):
    """
    Check if a test is unlocked for a user.
    Returns detailed information about prerequisites and their mastery status.
    """
    try:
        # Check if the test is unlocked
        unlock_status = is_test_unlocked(user_id, study_guide_id, topic_id, test_id)
        
        # Get detailed prerequisite information with mastery status
        prerequisites_with_status = []
        for prereq in unlock_status.get("prerequisites", []):
            # Handle PrerequisiteStatus objects correctly by accessing attributes directly
            # PrerequisiteStatus is a Pydantic model, not a dictionary
            prereq_id = prereq.id if hasattr(prereq, 'id') else ""
            prereq_title = prereq.title if hasattr(prereq, 'title') else ""
            
            # Get mastery info for the prerequisite using the new calculation
            is_mastered = is_topic_mastered(user_id, study_guide_id, prereq_id)
            mastery_level = calculate_topic_mastery(user_id, study_guide_id, prereq_id)
            
            prerequisites_with_status.append({
                "id": prereq_id,
                "title": prereq_title,
                "is_mastered": is_mastered,
                "mastery_level": mastery_level,
                "required_mastery": MASTERY_THRESHOLD.accuracy_threshold  # Use global threshold
            })
        
        # Return the enhanced status
        return {
            "user_id": user_id,
            "study_guide_id": study_guide_id,
            "topic_id": topic_id,
            "test_id": test_id,
            "is_unlocked": unlock_status["is_unlocked"],
            "prerequisites": prerequisites_with_status,
            "all_prerequisites_met": unlock_status["all_prerequisites_met"],
            "mastery_threshold": MASTERY_THRESHOLD.accuracy_threshold
        }
    except Exception as e:
        logger.error(f"Error checking test status for user {user_id}, test {test_id}: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error checking test status: {str(e)}")

@router.post("/mastery/update-mastery-status/{user_id}/{study_guide_id}/{topic_id}/{submission_id}")
def update_mastery_status(user_id: str, study_guide_id: str, topic_id: str, submission_id: str):
    """
    Update the mastery status of a submission and its corresponding section/topic.
    """
    try:
        # Update the submission with mastery status
        success = update_submission_with_mastery_status(user_id, study_guide_id, topic_id, submission_id)
        
        if not success:
            return {"success": False, "message": "Failed to update mastery status"}
        
        return {"success": True, "message": "Mastery status updated successfully"}
    except Exception as e:
        logger.error(f"Error updating mastery status for submission {submission_id}: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error updating mastery status: {str(e)}")

@router.get("/mastery/thresholds")
def get_mastery_thresholds():
    """
    Get the current mastery thresholds.
    """
    try:
        return {
            "accuracy_threshold": MASTERY_THRESHOLD.accuracy_threshold,
            "minimum_mastery_score": MASTERY_THRESHOLD.minimum_mastery_score,
            "max_attempts_before_remediation": MASTERY_THRESHOLD.max_attempts_before_remediation
        }
    except Exception as e:
        logger.error(f"Error retrieving mastery thresholds: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error retrieving mastery thresholds: {str(e)}")

# --- New routes for test retries and remediation ---

@router.post("/mastery/retry-test", response_model=RetryTestResponse)
def retry_test(request: RetryTestRequest):
    """
    Request to retry a test that wasn't mastered in previous attempts.
    - Checks if the user is eligible to retry
    - Determines if remediation is needed before next attempt
    - Returns the original test with a new attempt context
    """
    try:
        logger.info(f"Processing retry request for test {request.test_id} by user {request.user_id}")
        
        # 1. Find the original test and previous attempts
        original_test = db.test_submissions.find_one({
            "test_id": request.test_id,
            "user_id": request.user_id,
            "study_guide_id": request.study_guide_id
        })
        
        if not original_test:
            raise HTTPException(status_code=404, detail=f"Test with ID {request.test_id} not found for this user and study guide")
        
        # 2. Get study guide and topic from the original test
        study_guide_id = original_test.get("study_guide_id")
        topic_id = original_test.get("section_title")  # For slides or standard
        
        if not study_guide_id or not topic_id:
            logger.error(f"Missing study_guide_id or topic_id in test {request.test_id}")
            raise HTTPException(status_code=400, detail="Invalid test data: missing study guide or topic information")
        
        # 3. Count attempts using the attempts array
        attempts_array = original_test.get("attempts", [])
        attempt_count = len(attempts_array) if attempts_array else original_test.get("total_attempts", 1)
        
        # Check if the attempts array is empty but has attempt_number > 1
        # This would mean we're transitioning to the new system
        if not attempts_array and original_test.get("attempt_number", 1) > 1:
            # Create the attempts array with a single entry representing the first attempt
            first_attempt = {
                "attempt_id": str(uuid.uuid4()),
                "attempt_number": 1,
                "score": original_test.get("score", 0),
                "accuracy": original_test.get("accuracy", 0),
                "submitted_at": original_test.get("submitted_at", datetime.now(timezone.utc)),
                "questions": original_test.get("questions", []),
                "mastered": original_test.get("mastered", False),
                "remediation_provided": original_test.get("remediation_provided", False)
            }
            db.test_submissions.update_one(
                {"_id": ObjectId(original_test["_id"])},
                {"$set": {"attempts": [first_attempt]}}
            )
            logger.info(f"Created attempts array for test {request.test_id} during transition to new system")
        
        # Set attempt variables
        can_retry = True
        needs_remediation = False
        next_attempt_number = attempt_count + 1
        attempts_remaining = max(0, MASTERY_THRESHOLD.max_attempts_before_remediation - attempt_count)
        
        # 4. Check if user has already mastered this test/topic
        is_mastered = original_test.get("mastered", False)
        if is_mastered:
            return RetryTestResponse(
                test_id=request.test_id,
                can_retry=False,
                attempts_remaining=0,
                needs_remediation=False,
                message="This test has already been mastered."
            )
        
        # 5. Check if remediation is needed based on attempt count
        if attempt_count >= MASTERY_THRESHOLD.max_attempts_before_remediation:
            # Check if remediation has been viewed
            if original_test.get("remediation_viewed", False):
                # If remediation has been viewed, allow one more attempt
                can_retry = True
                needs_remediation = False
                message = f"You can retry this test after viewing the remediation material. This will be attempt {next_attempt_number}."
            else:
                needs_remediation = True
                can_retry = False
                message = f"Maximum attempts ({MASTERY_THRESHOLD.max_attempts_before_remediation}) reached. Remediation required before retrying."
        else:
            message = f"You can retry this test. Attempt {next_attempt_number} of {MASTERY_THRESHOLD.max_attempts_before_remediation}."
        
        # 6. Return the status
        return RetryTestResponse(
            test_id=request.test_id,
            can_retry=can_retry,
            attempts_remaining=attempts_remaining,
            needs_remediation=needs_remediation,
            message=message,
            attempt_number=next_attempt_number
        )
        
    except Exception as e:
        logger.error(f"Error processing retry request: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error processing retry request: {str(e)}")

@router.post("/mastery/get-remediation", response_model=RemediationResponse)
def get_remediation(request: RemediationRequest):
    """
    Generate and return remediation content for a test that wasn't mastered,
    or return the most recent existing content if available.
    Remediation is based on missed questions and knowledge gaps identified from the latest attempt.
    """
    try:
        logger.info(f"Generating remediation for test {request.test_id} for user {request.user_id}")
        
        submission = None
        submission_id_to_use = None

        # Prioritize finding by previous_attempt_id if provided
        if request.previous_attempt_id:
            try:
                submission = db.test_submissions.find_one({"_id": ObjectId(request.previous_attempt_id)})
                if submission:
                    submission_id_to_use = request.previous_attempt_id
                    logger.info(f"Found submission using previous_attempt_id: {request.previous_attempt_id}")
                else:
                    logger.warning(f"Submission not found using previous_attempt_id: {request.previous_attempt_id}. Falling back to test_id and user_id.")
            except Exception as e:
                logger.error(f"Error finding submission by ID {request.previous_attempt_id}: {str(e)}. Falling back.")
        
        # Fallback: Find the most recent submission for the test if not found by previous_attempt_id
        if not submission:
            submission = db.test_submissions.find_one(
                {
                    "test_id": request.test_id,
                    "user_id": request.user_id
                },
                sort=[("submitted_at", -1)] # Get the most recent one
            )
            if submission:
                submission_id_to_use = str(submission["_id"])
                logger.info(f"Found latest submission {submission_id_to_use} using test_id: {request.test_id} and user_id: {request.user_id}")
            else:
                 raise HTTPException(status_code=404, detail=f"No submission found for test {request.test_id}")

        # --- Extract necessary info ---
        study_guide_id = request.study_guide_id or submission.get("study_guide_id")
        # Use section_title as the primary identifier for the topic/section
        topic_id = request.topic_id or submission.get("section_title") 

        if not study_guide_id or not topic_id:
            logger.error(f"Unable to determine study guide ID ({study_guide_id}) or topic ID ({topic_id}) for submission {submission_id_to_use}")
            raise HTTPException(status_code=400, detail="Unable to determine study guide or topic information")
        
        logger.info(f"Processing remediation for submission: {submission_id_to_use}, guide: {study_guide_id}, topic: {topic_id}")

        # --- CHECK FOR EXISTING REMEDIATION FIRST --- 
        existing_remediations = submission.get("remediation_content", [])
        if existing_remediations: 
            logger.info(f"Found {len(existing_remediations)} existing remediation entries for submission {submission_id_to_use}. Returning the most recent one.")
            
            # Sort by created_at descending (make sure it's parsed correctly if stored as string)
            def get_datetime(remediation_entry):
                created_at = remediation_entry.get("created_at")
                if isinstance(created_at, datetime):
                    return created_at
                elif isinstance(created_at, str):
                    try:
                        # Handle potential timezone info (like 'Z' or +HH:MM)
                        return datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                    except ValueError:
                        logger.warning(f"Could not parse datetime string: {created_at}")
                        return datetime.min.replace(tzinfo=timezone.utc) # Fallback for sorting
                return datetime.min.replace(tzinfo=timezone.utc) # Default fallback

            existing_remediations.sort(key=get_datetime, reverse=True)
            
            latest_remediation_data = existing_remediations[0]
            
            # Ensure data conforms to RemediationContent Pydantic model
            # Handle potential field name differences or missing fields if necessary
            # Assuming the stored data largely matches the schema
            try:
                # Add mastery_required if it wasn't stored before
                if "mastery_required" not in latest_remediation_data:
                     latest_remediation_data["mastery_required"] = MASTERY_THRESHOLD.accuracy_threshold
                
                # Convert datetime object back to string if necessary for Pydantic validation
                if isinstance(latest_remediation_data.get("created_at"), datetime):
                     latest_remediation_data["created_at"] = latest_remediation_data["created_at"].isoformat()
                
                latest_remediation_obj = RemediationContent(**latest_remediation_data)
            except Exception as pydantic_error:
                logger.error(f"Error validating existing remediation data against Pydantic model: {pydantic_error}. Data: {latest_remediation_data}")
                raise HTTPException(status_code=500, detail="Error processing existing remediation data.")
            
            # Determine can_retry based on whether remediation has been viewed
            # This endpoint returns existing content; viewing happens separately.
            # Therefore, can_retry should reflect the state *before* viewing this fetched content.
            can_retry_now = submission.get("remediation_viewed", False) and submission.get("can_retry", False)
            
            # Recalculate attempts remaining based on current submission state
            current_attempt_number = submission.get("attempt_number", 1)
            attempts_remaining = max(0, MASTERY_THRESHOLD.max_attempts_before_remediation - current_attempt_number)
            # Adjust attempts_remaining if remediation viewed allows one more try
            if submission.get("remediation_viewed", False) and not submission.get("mastered", False) and attempts_remaining == 0:
                 attempts_remaining = 1 # Allow one retry after viewing
            elif submission.get("mastered", False):
                 attempts_remaining = 0 # No attempts remaining if mastered
            
            return RemediationResponse(
                message="Existing remediation content retrieved successfully",
                remediation_content=latest_remediation_obj,
                can_retry=can_retry_now, 
                attempts_remaining=attempts_remaining
            )

        # --- If no existing remediation, proceed with generation --- 
        logger.info(f"No existing remediation found for submission {submission_id_to_use}. Generating new content.")

        # --- Extract questions from the LATEST attempt ---
        attempts_array = submission.get("attempts", [])
        latest_attempt_questions = []
        current_attempt_number = submission.get("attempt_number", 1) # Default to 1 if not found
        
        if attempts_array:
            # Sort attempts by attempt_number descending to get the latest
            attempts_array.sort(key=lambda x: x.get("attempt_number", 0), reverse=True)
            latest_attempt = attempts_array[0]
            latest_attempt_questions = latest_attempt.get("questions", [])
            current_attempt_number = latest_attempt.get("attempt_number", current_attempt_number) # Update attempt number from latest
            logger.info(f"Extracted {len(latest_attempt_questions)} questions from latest attempt #{current_attempt_number}")
        else:
            # Fallback if no attempts array (should ideally not happen for retries)
            latest_attempt_questions = submission.get("questions", [])
            logger.warning(f"No 'attempts' array found in submission {submission_id_to_use}. Using submission-level questions.")

        # Filter for incorrect questions from the latest attempt
        incorrect_questions_latest_attempt = [
            q for q in latest_attempt_questions if not q.get("is_correct", True)
        ]
        logger.info(f"Found {len(incorrect_questions_latest_attempt)} incorrect questions in the latest attempt.")

        # --- Check if remediation is needed (should typically be true if this endpoint is hit) ---
        attempts_remaining = max(0, MASTERY_THRESHOLD.max_attempts_before_remediation - current_attempt_number)
        mastered = submission.get("mastered", False)
        
        if mastered:
             logger.info(f"Submission {submission_id_to_use} is already mastered. Remediation not strictly needed.")
             # We can still generate it if requested explicitly, but good to log
             # return RemediationResponse(
             #     message="Remediation not needed - this test has been mastered",
             #     can_retry=False,
             #     attempts_remaining=0
             # )

        # Determine if more attempts are allowed *after* viewing remediation
        can_retry_after_view = True # Bloom: Always allow retry after viewing remediation

        # --- Identify knowledge gaps using ONLY the latest incorrect questions ---
        if not request.knowledge_gaps: # Only generate if not provided in request
             knowledge_gaps = get_knowledge_gaps(
                 user_id=request.user_id, # Keep user_id for potential future use?
                 study_guide_id=study_guide_id, # Keep for context
                 topic_id=topic_id, # Keep for context
                 incorrect_questions=incorrect_questions_latest_attempt # Pass the filtered list
             )
        else:
            knowledge_gaps = request.knowledge_gaps
        
        logger.info(f"Identified knowledge gaps: {knowledge_gaps}")

        # --- Generate remediation content ---
        content = generate_remediation_content(
            request.user_id,
            submission.get("test_id", ""), # Get test_id from submission
            study_guide_id,
            topic_id,
            knowledge_gaps
        )
        
        # --- Create the remediation object ---
        remediation_id = str(uuid.uuid4())
        remediation_content_obj = RemediationContent(
            remediation_id=remediation_id,
            content=content,
            created_at=datetime.now(timezone.utc),
            # Store the gaps identified from the latest attempt
            target_concepts=knowledge_gaps,
            # Store incorrect questions from the latest attempt for display
            incorrect_questions=[
                {
                    "question": q.get("question", ""),
                    "user_answer": q.get("user_answer", ""),
                    "correct_answer": q.get("correct_answer", ""),
                    # Optionally add other fields if needed by frontend display
                }
                for q in incorrect_questions_latest_attempt
            ],
            test_id=submission.get("test_id", ""),
            viewed=False, # Initially not viewed
            helpful=None,
            attempt_number=current_attempt_number, # Attempt number that triggered remediation
            mastery_required=MASTERY_THRESHOLD.accuracy_threshold
        )
        
        # --- Store the remediation in the submission ---
        remediation_provided = True
        update_result = db.test_submissions.update_one(
            {"_id": ObjectId(submission_id_to_use)},
            {
                # Add to array, ensure array exists, mark submission flags
                "$push": {"remediation_content": jsonable_encoder(remediation_content_obj)},
                "$set": {
                    "remediation_provided": remediation_provided, 
                    "needs_remediation": True, # Mark that remediation is needed
                    # Ensure can_retry is False until remediation is viewed
                    "can_retry": False 
                 }
            }
        )
        logger.info(f"Update result for storing remediation in submission {submission_id_to_use}: matched={update_result.matched_count}, modified={update_result.modified_count}")

        # If using attempts array, update the latest attempt to mark remediation provided
        if attempts_array:
            latest_attempt_index = current_attempt_number - 1 # Assuming 1-based index
            # Ensure index is valid
            if 0 <= latest_attempt_index < len(submission.get("attempts", [])):
                update_attempt_result = db.test_submissions.update_one(
                    {"_id": ObjectId(submission_id_to_use)},
                    {"$set": {f"attempts.{latest_attempt_index}.remediation_provided": True}}
                )
                logger.info(f"Marked remediation provided in attempt #{current_attempt_number} (index {latest_attempt_index}): modified={update_attempt_result.modified_count}")
            else:
                 logger.warning(f"Attempt index {latest_attempt_index} out of bounds for submission {submission_id_to_use}")

        # --- Return the remediation response ---
        return RemediationResponse(
            message="Remediation content generated successfully",
            remediation_content=remediation_content_obj,
            # User can retry ONLY after viewing, so return False here initially
            can_retry=False, 
            attempts_remaining=attempts_remaining
        )
    
    except HTTPException as http_exc:
         raise http_exc # Re-raise validation errors
    except Exception as e:
        logger.error(f"Error generating remediation: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating remediation: {str(e)}")

@router.post("/mastery/mark-remediation-viewed/{remediation_id}")
def mark_remediation_viewed(remediation_id: str, user_id: str, helpful: Optional[bool] = None):
    """
    Mark a remediation as viewed by the user, and optionally rate its helpfulness.
    This allows the user to retry the test, but they must still achieve mastery to proceed
    to the next test, according to Bloom's Mastery Theory.
    """
    try:
        logger.info(f"Marking remediation {remediation_id} as viewed for user {user_id}")
        
        # Find the submission containing this remediation
        submission = db.test_submissions.find_one({
            "remediation_content.remediation_id": remediation_id,
            "user_id": user_id
        })
        
        if not submission:
            raise HTTPException(status_code=404, detail=f"Remediation {remediation_id} not found")
        
        # Update the remediation as viewed
        update_data = {"remediation_content.$[rem].viewed": True}
        if helpful is not None:
            update_data["remediation_content.$[rem].helpful"] = helpful
        
        # Mark the remediation as viewed
        db.test_submissions.update_one(
            {"_id": ObjectId(submission["_id"])},
            {"$set": update_data},
            array_filters=[{"rem.remediation_id": remediation_id}]
        )
        
        # Also mark the submission as having viewed remediation
        # This will allow the user to retry the test but not to proceed
        # until they achieve mastery on the retry attempt
        db.test_submissions.update_one(
            {"_id": ObjectId(submission["_id"])},
            {"$set": {
                "remediation_viewed": True, 
                "can_retry": True,
                # Don't set can_proceed to true here - mastery must be achieved first
            }}
        )
        
        return {
            "message": "Remediation marked as viewed successfully. You must retry the test and achieve mastery to proceed.",
            "can_retry": True,
            "can_proceed": False,
            "needs_mastery": True
        }
    
    except Exception as e:
        logger.error(f"Error marking remediation as viewed: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error marking remediation as viewed: {str(e)}")

@router.post("/mastery/update-remediation-status", response_model=RemediationStatusUpdateResponse)
async def update_remediation_status(request: RemediationStatusUpdate):
    try:
        # Find the test submission
        submission = db.test_submissions.find_one({"_id": ObjectId(request.submission_id)})
        
        if not submission:
            return RemediationStatusUpdateResponse(
                success=False,
                message="Test submission not found",
                submission_id=request.submission_id
            )
            
        # Update remediation_viewed flag
        remediation_viewed = request.remediation_viewed if request.remediation_viewed is not None else True
        
        # Check if this update includes an accuracy increase (meaning the user completed remediation 
        # exercises and achieved mastery)
        mastery_achieved = False
        if remediation_viewed and request.remediation_accuracy is not None and request.remediation_accuracy >= MASTERY_THRESHOLD.accuracy_threshold:
            mastery_achieved = True
            
        # Update the submission
        update_data = {
            "remediation_viewed": remediation_viewed
        }
        
        # Also update mastery status if achieved through remediation
        if mastery_achieved:
            update_data["mastered"] = True
            # If there's a mastery status update, make sure to also update attempts array if it exists
            if "attempts" in submission and submission["attempts"]:
                # Update the latest attempt's mastered flag as well
                db.test_submissions.update_one(
                    {
                        "_id": ObjectId(request.submission_id),
                        "attempts": {"$exists": True, "$ne": []}
                    },
                    {
                        "$set": {
                            "attempts.$[lastAttempt].mastered": True
                        }
                    },
                    array_filters=[{"lastAttempt.attempt_number": submission.get("attempt_number", 1)}]
                )
        
        # Apply main update
        result = db.test_submissions.update_one(
            {"_id": ObjectId(request.submission_id)},
            {"$set": update_data}
        )
        
        # If mastery was achieved, sync the mastery status to ensure prerequisites are updated
        if mastery_achieved:
            # Get the topic ID (section or chapter title)
            topic_id = submission.get("section_title") or submission.get("chapter_title")
            if topic_id:
                # Get user ID and study guide ID from the submission
                user_id = submission.get("user_id")
                study_guide_id = submission.get("study_guide_id")
                accuracy = submission.get("accuracy", 0)
                
                if user_id and study_guide_id:
                    logger.info(f"Mastery achieved through remediation for topic {topic_id}. Syncing mastery status.")
                    sync_mastery_status(
                        user_id=user_id,
                        study_guide_id=study_guide_id,
                        topic_id=topic_id,
                        mastered=True,
                        accuracy=accuracy
                    )
        
        if result.modified_count > 0:
            return RemediationStatusUpdateResponse(
                success=True,
                message="Remediation status updated successfully",
                submission_id=request.submission_id,
                mastery_achieved=mastery_achieved
            )
        else:
            return RemediationStatusUpdateResponse(
                success=False,
                message="No changes made to remediation status",
                submission_id=request.submission_id
            )
    except Exception as e:
        logger.error(f"Error updating remediation status: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error updating remediation status: {str(e)}")

@router.post("/mastery/sync-status/{user_id}/{study_guide_id}/{topic_id}")
async def sync_topic_mastery_status(
    user_id: str, 
    study_guide_id: str, 
    topic_id: str
):
    """
    Manually synchronize the mastery status from test submissions to topic mastery data.
    This is useful when the automatic synchronization fails or when migrating data.
    
    Args:
        user_id: The user ID
        study_guide_id: The study guide ID
        topic_id: The topic or section ID
        
    Returns:
        A status message indicating success or failure
    """
    try:
        logger.info(f"Manually syncing mastery status for user {user_id}, guide {study_guide_id}, topic {topic_id}")
        
        # 1. Find the most recent submission for this user, guide, and topic
        submission = db.test_submissions.find_one(
            {
                "user_id": user_id, 
                "study_guide_id": study_guide_id,
                "section_title": topic_id
            }, 
            sort=[("submitted_at", -1)]  # Sort by submitted_at descending to get the most recent
        )
        
        if not submission:
            logger.warning(f"No submissions found for user {user_id}, guide {study_guide_id}, topic {topic_id}")
            return {
                "success": False,
                "message": "No submissions found for the specified user, guide, and topic"
            }
        
        # 2. Check if the submission is mastered
        mastered = submission.get("mastered", False)
        accuracy = submission.get("accuracy", 0.0)
        
        # 3. Synchronize mastery status
        sync_success = sync_mastery_status(user_id, study_guide_id, topic_id, mastered, accuracy)
        
        if sync_success:
            return {
                "success": True,
                "message": f"Mastery status successfully synchronized. Mastered: {mastered}, Accuracy: {accuracy}%"
            }
        else:
            return {
                "success": False,
                "message": "Failed to synchronize mastery status. Check logs for details."
            }
            
    except Exception as e:
        logger.error(f"Error synchronizing mastery status: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error synchronizing mastery status: {str(e)}")

@router.get("/mastery/review-materials/{user_id}/{study_guide_id}/{topic_id}/{submission_id}")
async def get_review_materials(user_id: str, study_guide_id: str, topic_id: str, submission_id: str):
    """
    Get review materials for a user who needs remediations but doesn't qualify for full remediation generation.
    This is used specifically for the "Review Recommended" status in Bloom's Mastery Theory implementation.
    
    Args:
        user_id: The user's ID
        study_guide_id: The study guide ID
        topic_id: The topic or section ID
        submission_id: The submission ID for the test
        
    Returns:
        A JSON object containing the review materials and metadata
    """
    try:
        logger.info(f"Generating review materials for user {user_id}, topic {topic_id}, submission {submission_id}")
        
        # Find the test submission
        submission = db.test_submissions.find_one({"_id": ObjectId(submission_id)})
        
        if not submission:
            logger.warning(f"Submission {submission_id} not found")
            raise HTTPException(status_code=404, detail="Test submission not found")
        
        # Check if the submission has review_recommended status
        review_recommended = submission.get("review_recommended", False)
        
        # Extract knowledge gaps from missed questions
        knowledge_gaps = []
        
        # Get attempts array or fall back to main submission questions
        attempts = submission.get("attempts", [])
        questions = []
        
        if attempts:
            # Use the latest attempt
            latest_attempt = attempts[-1]
            questions = latest_attempt.get("questions", [])
        else:
            # Fallback to submission questions
            questions = submission.get("questions", [])
        
        # Extract topics from missed questions
        for question in questions:
            if not question.get("is_correct", True):
                # Add topics from missed questions
                topic = question.get("topic_name") or question.get("concept")
                if topic and topic not in knowledge_gaps:
                    knowledge_gaps.append(topic)
        
        # If no specific knowledge gaps identified, use a general approach
        if not knowledge_gaps:
            knowledge_gaps = ["General topic review"]
        
        # Generate review content using the existing remediation function
        review_content = generate_remediation_content(
            user_id,
            submission.get("test_id", ""),
            study_guide_id,
            topic_id,
            knowledge_gaps
        )
        
        # Get incorrect questions for highlighting
        incorrect_questions = [
            {
                "question": q.get("question", ""),
                "user_answer": q.get("user_answer", ""),
                "correct_answer": q.get("correct_answer", "")
            }
            for q in questions
            if not q.get("is_correct", True)
        ]
        
        # Create response object
        response = {
            "review_id": str(uuid.uuid4()),
            "user_id": user_id,
            "study_guide_id": study_guide_id,
            "topic_id": topic_id,
            "submission_id": submission_id,
            "review_recommended": review_recommended,
            "knowledge_gaps": knowledge_gaps,
            "content": review_content,
            "incorrect_questions": incorrect_questions,
            "generated_at": datetime.now(timezone.utc).isoformat()
        }
        
        return response
        
    except Exception as e:
        logger.error(f"Error generating review materials: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating review materials: {str(e)}")

@router.post("/mastery/mark-review-viewed/{user_id}/{study_guide_id}/{topic_id}/{submission_id}")
async def mark_review_viewed(user_id: str, study_guide_id: str, topic_id: str, submission_id: str):
    """
    Mark review materials as viewed by the user.
    After viewing the review materials, the user will need to retry the test and achieve mastery
    to proceed to the next test, as required by Bloom's Mastery Theory.
    
    Args:
        user_id: The user's ID
        study_guide_id: The study guide ID
        topic_id: The topic or section ID
        submission_id: The submission ID for the test
        
    Returns:
        A status message indicating success or failure
    """
    try:
        logger.info(f"Marking review materials as viewed for user {user_id}, submission {submission_id}")
        
        # Find the test submission
        submission = db.test_submissions.find_one({"_id": ObjectId(submission_id)})
        
        if not submission:
            logger.warning(f"Submission {submission_id} not found")
            raise HTTPException(status_code=404, detail="Test submission not found")
        
        # Update the submission to mark review/remediation as viewed
        # Note: We don't set can_proceed here as they need to achieve mastery on retry first
        db.test_submissions.update_one(
            {"_id": ObjectId(submission_id)},
            {
                "$set": {
                    "review_viewed": True,
                    "remediation_viewed": True,  # Set both flags for consistency
                }
            }
        )
        
        # Update section mastery status to reflect review completion
        update_section_mastery_status(
            user_id,
            study_guide_id,
            topic_id,
            submission.get("guide_type", "standard")
        )
        
        return {
            "success": True,
            "message": "Review materials marked as viewed. You must now retry the test and achieve mastery to proceed.",
            "submission_id": submission_id,
            "can_proceed": False,  # Cannot proceed until mastery is achieved on retry
            "needs_mastery": True  # Indicates that mastery is still required
        }
        
    except Exception as e:
        logger.error(f"Error marking review materials as viewed: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error marking review materials as viewed: {str(e)}") 