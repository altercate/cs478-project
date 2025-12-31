from fastapi import APIRouter, HTTPException
from app.services.study_guide_service import (
    # generate_quiz_only, 
    save_study_guide_to_db, 
    get_latest_study_guide,
    get_slides_study_guide,
    save_slides_study_guide,
    generate_single_practice_test
)
# Import the mastery service
from app.services.mastery_service import (
    update_topic_mastery_data, 
    check_topic_eligibility, 
    generate_adaptive_test,
    get_knowledge_gaps,
    generate_remediation_content,
    process_test_attempt,
    sync_mastery_status
)
from app.schemas.study_guide_schemas import (
    StudyGuideRequest, 
    GeneratePracticeTestRequest,
    TestSubmissionRequest,
    SlidesGuideRequest,
    GenerateSinglePracticeTestRequest
)
# Remove unused mastery schemas
# from app.schemas.topic_mastery_schemas import (
#     TopicMasteryRequest,
#     UpdateTopicMasteryRequest,
#     TopicMasteryResponse,
#     TopicSubmission,
#     MasteryQuestion,
# )

from app.database.connection import db
import uuid
from fastapi.encoders import jsonable_encoder
from bson import ObjectId
from datetime import datetime, timezone, timedelta
from urllib.parse import unquote
from app.utils.messages import NO_STUDY_GUIDE_RESULTS, NO_TEST_RESULTS
import logging
from pydantic import BaseModel
from app.utils.autograding import evaluate_student_answer
from typing import List, Dict, Optional
import time
import math
import traceback

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

router = APIRouter()

class SlidesGuideRequest(BaseModel):
    guide_id: str
    include_short_answer: bool = True  # Default to including short answer questions

# @router.post("/generate")
# async def generate_study_guide(request: StudyGuideRequest):
#     """Generate and store a study guide from a source file."""
#     study_guide = generate_quiz_only(request.file_name, request.collection_name)

#     if not study_guide:
#         raise HTTPException(status_code=500, detail="Failed to generate study guide")

#     save_study_guide_to_db(study_guide)
#     return study_guide

@router.get("/latest")
async def get_study_guide():
    """Retrieve the latest generated study guide."""
    study_guide = get_latest_study_guide()
    
    if not study_guide:
        raise HTTPException(status_code=404, detail="No study guide found")
    
    return study_guide

@router.get("/all")
async def get_all_study_guides():
    """Retrieve all study guides, returning their titles and IDs."""
    try:
        study_guides = list(db.study_guides.find({}, {"title": 1, "_id": 1}))

        if not study_guides:
            raise HTTPException(status_code=404, detail="No study guides found")

        # Convert ObjectId to string for JSON response
        formatted_study_guides = [
            {"study_guide_id": str(guide["_id"]), "title": guide["title"]}
            for guide in study_guides
        ]

        return {"study_guides": formatted_study_guides}

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving study guides: {str(e)}")

@router.get("/slides")
async def get_all_slides_study_guides():
    """
    Retrieve all slides-based study guides.
    
    Returns a list of all study guides from the slides collection.
    """
    try:
        study_guides = get_slides_study_guide()
        
        if not study_guides:
            return {"study_guides": [], "message": "No slides study guides found"}
            
        return {"study_guides": study_guides}
    except Exception as e:
        logger.error(f"Error retrieving slides study guides: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error retrieving slides study guides: {str(e)}")

@router.get("/slides/{guide_id}")
async def get_slides_study_guide_by_id(guide_id: str):
    """
    Retrieve a specific slides-based study guide by ID.
    
    Args:
        guide_id: The ID of the study guide to retrieve
        
    Returns the study guide if found, otherwise a 404 error.
    """
    try:
        study_guide = get_slides_study_guide(guide_id)
        
        if not study_guide:
            raise HTTPException(status_code=404, detail=f"Slides study guide with ID '{guide_id}' not found")
            
        return study_guide
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error retrieving slides study guide: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error retrieving slides study guide: {str(e)}")
    
@router.get("/{title}")
async def get_study_guide_by_title(title: str):
    """Retrieve a specific study guide by its title, including its ID."""
    try:
        # Double decode to handle potential double encoding in URLs
        decoded_title = unquote(unquote(title))
        logger.info(f"Looking for study guide with title: '{decoded_title}'")
        
        # Try case-sensitive exact match first
        study_guide = db.study_guides.find_one({"title": decoded_title}, {"_id": 1, "title": 1, "chapters": 1})
        
        # If not found, try case-insensitive search
        if not study_guide:
            logger.info(f"Exact match not found, trying case-insensitive search")
            # Use regex with 'i' option for case-insensitive match
            study_guide = db.study_guides.find_one(
                {"title": {"$regex": f"^{decoded_title}$", "$options": "i"}}, 
                {"_id": 1, "title": 1, "chapters": 1}
            )
        
        # If still not found, check slides collection
        if not study_guide:
            logger.info(f"Not found in standard guides, checking slides collection")
            # Try exact match in slides collection
            study_guide = db.study_guides_slides.find_one({"title": decoded_title}, {"_id": 1, "title": 1, "topics": 1})
            
            # Try case-insensitive search in slides collection
            if not study_guide:
                study_guide = db.study_guides_slides.find_one(
                    {"title": {"$regex": f"^{decoded_title}$", "$options": "i"}}, 
                    {"_id": 1, "title": 1, "topics": 1}
                )
                if study_guide:
                    logger.info(f"Found in slides collection with case-insensitive search: '{study_guide['title']}'")

        if not study_guide:
            logger.warning(f"Study guide with title '{decoded_title}' not found after all search attempts")
            raise HTTPException(status_code=404, detail=f"Study guide with title '{decoded_title}' not found")

        # Convert `_id` to a string and structure response
        study_guide["study_guide_id"] = str(study_guide["_id"])
        del study_guide["_id"]
        
        logger.info(f"Successfully found study guide: '{study_guide['title']}'")
        return study_guide

    except Exception as e:
        logger.error(f"Error retrieving study guide: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error retrieving study guide: {str(e)}")
    
@router.post("/generate-practices")
async def generate_practice_tests(request: GeneratePracticeTestRequest):
    """
    Generate practice tests for a study guide.
    """
    # Retrieve the study guide from MongoDB
    study_guide = db.study_guides.find_one({"title": request.study_guide_title})

    if not study_guide:
        raise HTTPException(status_code=404, detail="Study guide not found")

    # Store practice tests for each section
    practice_tests = []

    for chapter in study_guide.get("chapters", []):
        for section in chapter.get("sections", []):
            # For multiple choice questions
            multiple_choice = []
            # For short answer questions
            short_answer = []
            
            # New structure: quizzes are directly under section.quizzes as an array
            section_quizzes = section.get("quizzes", [])
            logger.info(f"Processing section: {section['title']}, found {len(section_quizzes)} quiz items")
            
            # Check if it's a list of quiz items
            if isinstance(section_quizzes, list):
                for quiz_item in section_quizzes:
                    # Each quiz_item has a nested quizzes object
                    if isinstance(quiz_item, dict) and "quizzes" in quiz_item:
                        quiz_content = quiz_item.get("quizzes", {})
                        # Extract multiple_choice questions
                        if isinstance(quiz_content, dict) and "multiple_choice" in quiz_content:
                            mc_questions = quiz_content.get("multiple_choice", [])
                            multiple_choice.extend(mc_questions)
                            logger.info(f"Found {len(mc_questions)} multiple choice questions")
                        
                        # Extract short_answer questions
                        if isinstance(quiz_content, dict) and "short_answer" in quiz_content:
                            sa_questions = quiz_content.get("short_answer", [])
                            short_answer.extend(sa_questions)
                            logger.info(f"Found {len(sa_questions)} short answer questions")
            
            # If no quizzes found with new structure, try the old structure as fallback
            if not multiple_choice:
                logger.info(f"No multiple choice questions found with new structure, trying old structure")
                for concept in section.get("concepts", []):
                    # Ensure quizzes is a dictionary, then extract "multiple_choice" questions
                    concept_quizzes = concept.get("quizzes", {})
                    if isinstance(concept_quizzes, dict):  # Make sure it's a dictionary
                        mc_questions = concept_quizzes.get("multiple_choice", [])
                        multiple_choice.extend(mc_questions)  # Extract questions
                        logger.info(f"Found {len(mc_questions)} multiple choice questions in old structure")

            # Always create a practice test if we have any questions of either type
            if multiple_choice or short_answer:
                practice_test = {
                    "practice_test_id": str(uuid.uuid4()),  # Unique identifier
                    "study_guide_title": request.study_guide_title,
                    "section_title": section["title"],
                    "questions": multiple_choice,  # Store multiple choice questions
                    "short_answer": short_answer or [],  # Ensure short_answer is always an array even if empty
                }

                # Add source information if available
                if "source_texts" in section or "source_text" in section:
                    practice_test["source_texts"] = section.get("source_texts", []) or [section.get("source_text")] if section.get("source_text") else []

                if "source_pages" in section or "source_page" in section:
                    practice_test["source_pages"] = section.get("source_pages", []) or [section.get("source_page")] if section.get("source_page") else []
                
                logger.info(f"Created practice test with {len(multiple_choice)} multiple choice and {len(short_answer)} short answer questions")
                logger.info(f"Source texts: {len(practice_test.get('source_texts', []))} texts, Source pages: {len(practice_test.get('source_pages', []))} pages")
                
                # Save to MongoDB
                db.practice_tests.insert_one(jsonable_encoder(practice_test))
                practice_tests.append(practice_test)

    if not practice_tests:
        raise HTTPException(status_code=404, detail="No quizzes found in the study guide")

    return {"message": "Practice tests generated successfully", "practice_tests": practice_tests}
      
@router.get("/practice/guide/{study_guide_title}")
async def get_practice_tests(study_guide_title: str):
    """
    Retrieve all practice tests for a study guide.
    """
    decoded_title = unquote(study_guide_title)  # Decode title before querying
    practice_tests = list(db.practice_tests.find({"study_guide_title": decoded_title}, {"_id": 0}))

    return jsonable_encoder({"study_guide_title": decoded_title, "practice_tests": practice_tests})

@router.get("/practice/guide/slides/{guide_id}")
async def get_slides_practice_tests(guide_id: str):
    """
    Retrieve all practice tests for a slides-based study guide.
    
    Args:
        guide_id: The ID of the slides study guide
        
    Returns:
        All practice tests associated with the specified guide ID
    """
    try:
        # Use a single query with $or to match either format of the ID
        practice_tests = list(db.practice_tests.find(
            {"study_guide_id": guide_id, "guide_type": "slides"}, 
            {"_id": 0}
        ))
            
        return jsonable_encoder({
            "study_guide_id": guide_id,
            "practice_tests": practice_tests
        })
    except Exception as e:
        logger.error(f"Error retrieving slides practice tests: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error retrieving practice tests: {str(e)}")
        
@router.get("/practice/{practice_test_id}")
async def get_practice_test_by_id(practice_test_id: str):
    """
    Retrieve a specific practice test by its ID.
    Checks both `practice_tests` and `adaptive_tests` collections.
    """
    logger.info(f"Searching for test with ID: {practice_test_id}")

    # 1. Check the standard practice_tests collection
    practice_test = db.practice_tests.find_one({"practice_test_id": practice_test_id}, {"_id": 0})

    # 2. If not found, check the adaptive_tests collection
    if not practice_test:
        logger.info(f"Test {practice_test_id} not found in practice_tests. Checking adaptive_tests.")
        practice_test = db.adaptive_tests.find_one({"practice_test_id": practice_test_id}, {"_id": 0})

    # 3. If not found in either, raise 404
    if not practice_test:
        logger.error(f"Test {practice_test_id} not found in either collection.")
        raise HTTPException(status_code=404, detail="Practice test not found")
    
    logger.info(f"Found test {practice_test_id} (Type: {practice_test.get('test_type', 'standard')})")
    return jsonable_encoder(practice_test)

@router.post("/practice/submit")
async def submit_test(request: TestSubmissionRequest):
    """
    Submit a completed practice test.
    """
    try:
        # Check if user has already submitted this test
        existing_submission = db.test_submissions.find_one(
            {"user_id": request.user_id, "test_id": request.test_id}
        )
        
        # Check if this is a retry submission
        is_retry = getattr(request, "is_retry", False)
        previous_attempt_id = getattr(request, "previous_attempt_id", None)
        
        # If there's an existing submission but NOT a retry, return the existing submission
        # If it IS a retry, we'll continue with the retry logic
        if existing_submission and not is_retry:
            logger.info(f"Found existing submission for user {request.user_id} and test {request.test_id} - not a retry")
            # Convert MongoDB ObjectId to string for the response
            existing_submission["_id"] = str(existing_submission["_id"])
            return {
                "submission_id": existing_submission["_id"],
                "user_id": existing_submission["user_id"],
                "test_id": existing_submission["test_id"],
                "study_guide_id": existing_submission["study_guide_id"],
                "study_guide_title": existing_submission.get("study_guide_title", "Unknown Study Guide"),
                "score": existing_submission.get("score", 0),
                "accuracy": existing_submission.get("accuracy", 0),
                "total_questions": existing_submission.get("total_questions", 0),
                "time_taken": existing_submission.get("time_taken", 0),
                "status": existing_submission.get("status", "completed"),
                "questions": existing_submission.get("questions", []),
                "multiple_choice_count": existing_submission.get("multiple_choice_count", 0),
                "short_answer_count": existing_submission.get("short_answer_count", 0),
                "short_answer_correct": existing_submission.get("short_answer_correct", 0),
                "is_existing_submission": True  # Flag to indicate this is an existing submission
            }

        if is_retry:
            logger.info(f"Processing retry submission for user {request.user_id}, test {request.test_id}, previous attempt: {previous_attempt_id}")

        # Continue with normal test submission logic whether this is a new submission or a retry
        # This endpoint should ONLY handle standard practice tests.
        # Adaptive tests have their own submission endpoint.
        test = db.practice_tests.find_one({"practice_test_id": request.test_id})
        
        # If not found in practice_tests, it's either an invalid ID or an adaptive test
        if not test:
            # Log the attempt but return 404. Frontend should route adaptive tests elsewhere.
            logger.error(f"Standard practice test ID {request.test_id} not found in 'practice_tests' collection. If this is an adaptive test, it was sent to the wrong endpoint.")
            raise HTTPException(status_code=404, detail="Practice test not found")

        # If found, proceed with processing the standard test submission...
        # Handle ObjectId or string representation of study guide ID
        study_guide_query = request.study_guide_id
        try:
            if len(request.study_guide_id) == 24:
                study_guide_query = ObjectId(request.study_guide_id)
        except (ValueError, TypeError):
            pass

        # Try both string and ObjectId formats for lookup
        study_guide = None
        if isinstance(study_guide_query, ObjectId):
            study_guide = db.study_guides.find_one({"_id": study_guide_query})
        
        if not study_guide:
            study_guide = db.study_guides.find_one({"_id": request.study_guide_id})
        
        # If not found in the regular study guides, check the slides collection
        if not study_guide:
            logger.info(f"Study guide not found in regular collection, checking slides collection for ID: {request.study_guide_id}")
            try:
                # Try with ObjectId
                if isinstance(study_guide_query, ObjectId):
                    study_guide = db.study_guides_slides.find_one({"_id": study_guide_query})
                
                # Try with string
                if not study_guide:
                    study_guide = db.study_guides_slides.find_one({"_id": request.study_guide_id})
            except Exception as e:
                logger.error(f"Error checking slides study guides: {str(e)}")
        
        if not study_guide:
            logger.warning(f"Study guide not found in either collection with ID: {request.study_guide_id}")
            raise HTTPException(status_code=404, detail="Study guide not found")

        # Get the study guide title
        study_guide_title = study_guide.get("title", test.get("study_guide_title", "Unknown Study Guide"))
        # Get guide_type and chapter/section titles from the test document
        guide_type = test.get("guide_type", "standard") # Default to standard if missing
        section_title_from_test = test.get("section_title") # For slides, this is the topic title
        chapter_title_from_test = test.get("chapter_title") # May be null/missing for slides
        logger.info(f"Processing submission for test type: {guide_type}, section: {section_title_from_test}, chapter: {chapter_title_from_test}")

        # Create mapping for multiple choice questions
        question_mapping = {str(i): q for i, q in enumerate(test.get("questions", []))} # Use .get for safety

        # Create mapping for short answer questions if they exist
        short_answer_mapping = {}
        if "short_answer" in test and test["short_answer"]:
            short_answer_mapping = {f"sa_{i}": q for i, q in enumerate(test["short_answer"])}
        
        total_questions = len(test["questions"]) + len(short_answer_mapping)
        correct_count = 0
        # --- CHANGE: Rename and initialize score sum ---
        short_answer_score_sum = 0.0 
        total_short_answers = len(short_answer_mapping)
        evaluated_questions = []
        
        # Track topic-level performance for mastery updates
        topic_results = {}
        confidence_levels = {}

        # Track wrong questions for analytics
        wrong_questions = []  

        for answer in request.answers:
            # Get the question type to determine how to evaluate
            question_type = getattr(answer, "question_type", "multiple_choice")
            
            # --- Get topic info: Prioritize from answer payload, fallback to section_title_from_test ---
            answer_topic_id = getattr(answer, "topic_id", None)
            answer_topic_name = getattr(answer, "topic_name", None)
            
            # CORRECTED Fallback Logic:
            # Use section_title_from_test (which holds topic title for slides) as the primary fallback.
            # Only use "unknown" if section_title_from_test is also missing.
            final_topic_id = answer_topic_id or section_title_from_test or "unknown"
            final_topic_name = answer_topic_name or section_title_from_test or "Unknown Topic"
            logger.debug(f"Determined topic for question {answer.question_id}: ID='{final_topic_id}', Name='{final_topic_name}' (Answer Payload: ID={answer_topic_id}, Name={answer_topic_name} / Test Section Title: {section_title_from_test})")
            # --- End topic info fetching ---
            
            if question_type == "multiple_choice":
                # Handle multiple choice questions
                question = question_mapping.get(answer.question_id)
                if not question:
                    logger.warning(f"Multiple choice question with ID {answer.question_id} not found")
                    continue  # Skip invalid/missing question IDs

                # Get answer for multiple choice questions - first try method, then attributes
                if hasattr(answer, "get_answer") and callable(getattr(answer, "get_answer")):
                    user_choice = answer.get_answer()
                else:
                    # Fallback to direct attribute access if method not available
                    user_choice = answer.get("user_answer")
                    if question_type == "short_answer":
                        user_choice = answer.get("user_answer_text")
                    # Then try user_choice as fallback
                    elif hasattr(answer, "user_choice") and answer.user_choice:
                        user_choice = answer.user_choice
                    # Finally try answer as another fallback
                    elif hasattr(answer, "answer") and answer.answer:
                        user_choice = answer.answer
                
                # Log the user's choice for debugging
                logger.info(f"Processing multiple choice question {answer.question_id} with user choice: {user_choice}")
                
                if not user_choice:
                    logger.warning(f"No valid answer provided for question {answer.question_id}")
                    continue  # Skip if no answer provided
                
                is_correct = user_choice == question["correct"]
                if is_correct:
                    correct_count += 1
                else:
                    # Make sure user_choice is valid before adding to wrong_questions
                    if user_choice:
                        # Get the text content of both answers from choices
                        user_answer_text = question["choices"].get(user_choice, "Unknown Answer")
                        correct_answer_text = question["choices"].get(question["correct"], "Unknown Answer")
                        
                        wrong_questions.append({
                            "question_id": answer.question_id,
                            "question": question["question"],
                            "user_choice": user_choice,
                            "correct_answer": question["correct"],
                            "user_answer_text": user_answer_text,
                            "correct_answer_text": correct_answer_text,
                            "wrong_count": 1  # Always start fresh
                        })
                    else:
                        logger.warning(f"Missing user_choice for incorrect answer on question {answer.question_id}")
                
                # Extract confidence level if provided
                confidence_level = getattr(answer, "confidence_level", 0.5)
                
                # Track for mastery updates - group by topic
                # topic_id = question.get("topic_id", "unknown") # OLD
                # topic_name = question.get("topic_name", "Unknown Topic") # OLD
                
                if final_topic_id not in topic_results:
                    topic_results[final_topic_id] = {
                        "topic_name": final_topic_name,
                        "correct": 0,
                        "total": 0,
                        "question_ids": []
                    }
                
                topic_results[final_topic_id]["total"] += 1
                topic_results[final_topic_id]["question_ids"].append(answer.question_id)
                confidence_levels[answer.question_id] = confidence_level
                
                if is_correct:
                    topic_results[final_topic_id]["correct"] += 1

                evaluated_questions.append({
                    "question_id": answer.question_id,
                    "question": question["question"],
                    "user_answer": user_choice,  # Store under consistent field name
                    "correct_answer": question["correct"],
                    "user_answer_text": question["choices"].get(user_choice, "Unknown Answer"),
                    "correct_answer_text": question["choices"].get(question["correct"], "Unknown Answer"),
                    "is_correct": is_correct,
                    "explanation": question["explanation"],
                    "notes": getattr(answer, "notes", ""),
                    "choices": question["choices"],
                    "question_type": "multiple_choice",
                    "topic_id": final_topic_id, # Use the final topic_id
                    "topic_name": final_topic_name, # Use the final topic_name
                    "confidence_level": confidence_level
                })
            
            elif question_type == "short_answer":
                # Handle short answer questions
                question = short_answer_mapping.get(answer.question_id)
                if not question:
                    logger.warning(f"Short answer question with ID {answer.question_id} not found")
                    continue  # Skip invalid/missing question IDs
                
                # Get user's text answer
                user_answer_text = answer.get_answer_text()
                # Get base64 image data if present
                image_data = getattr(answer, "image_data", None)
                
                # Auto-grade the short answer using the new autograding utility
                # Use 'ideal_answer' from the question data
                # --- CHANGE: Receive score instead of judgment ---
                score_value, comment, reference_part, student_part = evaluate_student_answer(
                    question=question["question"],
                    reference_answer=question["ideal_answer"], # Changed from answer
                    student_answer=user_answer_text,
                    image_data_uri=image_data # Pass the base64 image data
                )
                
                # --- CHANGE: Use score_value for calculations ---
                is_correct = (score_value == 1.0) # Consider 1.0 as fully correct for binary flags if needed later
                
                # Log evaluation result
                logger.info(f"Short answer evaluation for question {answer.question_id}: Score={score_value}")

                # --- CHANGE: Add score_value to sum ---
                short_answer_score_sum += score_value
                
                if not is_correct: # Still track wrong questions based on not being fully correct
                    # Add to wrong questions list
                    wrong_questions.append({
                        "question_id": answer.question_id,
                        "question": question["question"],
                        "user_choice": None, # No choice for SA
                        "correct_answer": question["ideal_answer"], # Changed from answer
                        "user_answer_text": user_answer_text,
                        "correct_answer_text": question["ideal_answer"], # Changed from answer
                        "wrong_count": 1 # Always start fresh
                    })
                
                # Extract confidence level if provided
                confidence_level = getattr(answer, "confidence_level", 0.5)
                
                # Track for mastery updates - group by topic
                # topic_id = question.get("topic_id", "unknown") # OLD
                # topic_name = question.get("topic_name", "Unknown Topic") # OLD
                
                if final_topic_id not in topic_results:
                    topic_results[final_topic_id] = {
                        "topic_name": final_topic_name,
                        "correct": 0.0, # Store score sum here too
                        "total": 0,
                        "question_ids": []
                    }
                
                topic_results[final_topic_id]["total"] += 1
                topic_results[final_topic_id]["question_ids"].append(answer.question_id)
                # --- CHANGE: Add score_value to topic results ---
                topic_results[final_topic_id]["correct"] += score_value 
                confidence_levels[answer.question_id] = confidence_level
                
                # --- CHANGE: Store score_value instead of judgment/is_correct where applicable ---
                evaluated_questions.append({
                    "question_id": answer.question_id,
                    "question": question["question"],
                    "user_answer": user_answer_text, # Store under consistent field name
                    "image_data": image_data, # Store the image data as well
                    "correct_answer": question["ideal_answer"], # Changed from answer
                    "score": score_value, # STORE THE SCORE
                    "is_correct": is_correct, # Keep binary flag for compatibility if needed elsewhere
                    "explanation": question.get("explanation", ""),
                    "feedback": comment, # Store auto-grading feedback
                    "reference_part": reference_part, # Store reference part from feedback
                    "student_part": student_part, # Store student part from feedback
                    # "judgment": judgment, # REMOVED
                    "notes": getattr(answer, "notes", ""),
                    "question_type": "short_answer",
                    "topic_id": final_topic_id, # Use the final topic_id
                    "topic_name": final_topic_name, # Use the final topic_name
                    "confidence_level": confidence_level
                })
            else:
                logger.warning(f"Unknown question type '{question_type}' for question ID {answer.question_id}")

        # Calculate scores including auto-graded short answers
        multiple_choice_count = len(test["questions"])
        # --- CHANGE: Count graded short answers based on score >= 0 --- 
        graded_short_answers = sum(1 for q in evaluated_questions 
                                  if q["question_type"] == "short_answer" and q.get("score", -1.0) >= 0)
        
        # Updated total short answers count if we have any short answer submissions
        if graded_short_answers > 0:
            total_short_answers = len(short_answer_mapping)
        
        # --- CHANGE: Use graded_short_answers in total graded ---
        total_graded_questions = multiple_choice_count + graded_short_answers
        
        # --- CHANGE: Calculate total score sum ---
        total_score_sum = correct_count + short_answer_score_sum
        
        # Calculate accuracy based on total possible score (total_graded_questions)
        accuracy = (total_score_sum / total_graded_questions) * 100 if total_graded_questions > 0 else 0

        # Get current time
        submitted_at = datetime.now(timezone.utc)

        # Parse `started_at` from frontend
        started_at = request.started_at if hasattr(request, "started_at") else None
        if started_at:
            try:
                started_at = datetime.fromisoformat(started_at.replace("Z", "+00:00")).astimezone(timezone.utc)
            except ValueError:
                try:
                    started_at = datetime.utcfromtimestamp(float(started_at)).replace(tzinfo=timezone.utc)
                except ValueError:
                    started_at = submitted_at  
        else:
            started_at = submitted_at

        # Compute `time_taken`
        time_taken = round((submitted_at - started_at).total_seconds(), 2)
        time_taken = max(time_taken, 1)

        # Store study_guide_id as a string to ensure consistency
        study_guide_id_str = str(request.study_guide_id)

        # Use the new process_test_attempt function to handle the submission
        # with proper retry support using the attempts array
        # --- CHANGE: Pass total_score_sum as score ---
        attempt_result = process_test_attempt(
            user_id=request.user_id,
            test_id=request.test_id,
            study_guide_id=study_guide_id_str,
            questions=evaluated_questions,
            score=total_score_sum, # Use the calculated score sum
            accuracy=accuracy,
            time_taken=time_taken,
            is_retry=is_retry,
            previous_attempt_id=previous_attempt_id,
            attempt_number=getattr(request, "attempt_number", None),
            section_title=section_title_from_test, 
            chapter_title=request.chapter_title # Use chapter_title from the request payload
        )
        
        if "error" in attempt_result:
            raise HTTPException(status_code=500, detail=attempt_result["message"])

        # Update overall user test analytics
        update_user_test_analytics(request.user_id)
        
        # Update study guide-specific analytics
        update_study_guide_analytics(request.user_id, study_guide_id_str)
        
        # Update topic mastery data using the service (synchronous call)
        mastery_updated = update_topic_mastery_data(
            request.user_id,
            request.test_id,
            study_guide_id_str,
            attempt_result["submission_id"],
            evaluated_questions,
            section_title=section_title_from_test, 
            chapter_title=request.chapter_title, # Use chapter_title from the request payload
            guide_type=guide_type 
        )

        # Add explicit call to sync mastery status to ensure prerequisites are always updated correctly
        # This ensures that even if update_topic_mastery_data fails or has issues, we still sync the mastery status
        if section_title_from_test or request.chapter_title:
            topic_id = section_title_from_test if section_title_from_test else request.chapter_title
            logger.info(f"Explicitly synchronizing mastery status for topic: {topic_id}")
            sync_mastery_status(
                user_id=request.user_id,
                study_guide_id=study_guide_id_str,
                topic_id=topic_id,
                mastered=attempt_result["mastered"],
                accuracy=accuracy
            )

        # --- CHANGE: Update response structure to reflect score sum ---
        return {
            "submission_id": attempt_result["submission_id"],
            "user_id": request.user_id,
            "test_id": request.test_id,
            "study_guide_id": study_guide_id_str,
            "study_guide_title": study_guide_title,
            "score": total_score_sum, # Reflect the total score sum
            "accuracy": accuracy,
            "total_questions": total_questions,
            "time_taken": time_taken,
            "status": "completed",
            "questions": evaluated_questions,
            "multiple_choice_count": multiple_choice_count,
            "short_answer_count": total_short_answers,
            "short_answer_score_sum": short_answer_score_sum, # Return the sum of SA scores
            "mastered": attempt_result["mastered"],
            "needs_remediation": attempt_result["needs_remediation"],
            "attempt_number": attempt_result["attempt_number"],
            "attempts_remaining": attempt_result["attempts_remaining"],
            "can_retry": attempt_result["can_retry"],
            "is_existing_submission": not attempt_result["is_new_submission"]
        }
    except KeyError as ke:
        logger.error(f"KeyError in submit_test: {str(ke)}")
        # Get traceback for detailed debugging
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error processing test data: KeyError with key '{str(ke)}'")
    except Exception as e:
        logger.error(f"Error in submit_test: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error processing test: {str(e)}")

def update_user_test_analytics(user_id: str):
    """
    Fully recalculate test analytics based on all existing `test_submissions`.
    Ensures accurate stats even when tests are added or deleted.
    Updates both test_analytics and user_learning_profiles collections.
    """
    try:
        test_submissions = list(db.test_submissions.find({"user_id": user_id}))

        if not test_submissions:
            # Update test_analytics
            db.test_analytics.update_one(
                {"user_id": user_id},
                {"$set": {
                    "total_tests": 0,
                    "average_score": 0,
                    "average_accuracy": 0,
                    "recent_wrong_questions": [],
                    "weekly_progress": []
                }},
                upsert=True
            )
            
            # Update user_learning_profiles
            db.user_learning_profiles.update_one(
                {"user_id": user_id},
                {"$set": {
                    "performance_summary": {
                        "total_tests": 0,
                        "average_score": 0,
                        "average_accuracy": 0,
                        "most_recent_test_date": None
                    },
                    "weak_areas": [],
                    "weekly_progress": []
                }},
                upsert=True
            )
            return

        total_tests = len(test_submissions)
        total_score = sum(sub["score"] for sub in test_submissions)
        total_accuracy = sum(sub["accuracy"] for sub in test_submissions)

        new_avg_score = round(total_score / total_tests, 2)
        new_avg_accuracy = round(total_accuracy / total_tests, 2)

        latest_test = max(test_submissions, key=lambda x: x["submitted_at"])  # Get the latest test by submission time
        most_recent_test_date = latest_test["submitted_at"].isoformat()
        
            # Get questions from the latest attempt in the attempts array if it exists,
            # otherwise fallback to questions at the root level (for backward compatibility)
        questions_to_process = []
        if "attempts" in latest_test and latest_test["attempts"] and len(latest_test["attempts"]) > 0:
            # Get the latest attempt from the attempts array
            latest_attempt = latest_test["attempts"][-1]
            questions_to_process = latest_attempt.get("questions", [])
        else:
            # Fallback to questions at the root level (old structure)
            questions_to_process = latest_test.get("questions", [])
            if not questions_to_process:
                questions_to_process = []
                logger.warning(f"No questions found in latest test for user {user_id}")
            
        # Process wrong questions for recent test analytics
        recent_wrong_questions = []
        for q in questions_to_process:
            if q.get("is_correct", True) is False:  # Use get() with default True to avoid KeyError
                # Determine question type (defaults to multiple_choice if not specified)
                question_type = q.get("question_type", "multiple_choice")
                
                # Get user answer and correct answer with fallbacks
                user_answer = q.get("user_answer", q.get("user_choice", "Unknown Answer"))
                correct_answer = q.get("correct_answer", "Unknown Answer")
                user_answer_text = q.get("user_answer_text", "Unknown Answer")
                correct_answer_text = q.get("correct_answer_text", "Unknown Answer")
                
                # Special handling for short answer questions
                if question_type == "short_answer":
                    # For short answers, we don't have option keys, so use placeholder or empty values
                    user_answer = ""  # No choice key for short answers
                    correct_answer = ""  # No choice key for short answers
                    
                    # Use the actual text answers directly
                    user_answer_text = q.get("user_answer_text", q.get("user_answer", "Unknown Answer"))
                    correct_answer_text = q.get("ideal_answer", q.get("correct_answer_text", "Unknown Answer"))
                else:
                    # Fallback: Fetch from practice_tests if missing (for multiple choice)
                    if user_answer_text == "Unknown Answer" or correct_answer_text == "Unknown Answer":
                        practice_test = db.practice_tests.find_one({"practice_test_id": latest_test["test_id"]})
                        if practice_test:
                            question_mapping = {qt.get("question", ""): qt.get("choices", {}) for qt in practice_test.get("questions", [])}
                            if q.get("question", "") in question_mapping:
                                choices = question_mapping[q.get("question", "")]
                                user_answer_text = choices.get(user_answer, "Unknown Answer")
                                correct_answer_text = choices.get(correct_answer, "Unknown Answer")

                wrong_question = {
                    "question_id": q.get("question_id", "unknown"),
                    "question": q.get("question", "Unknown Question"),
                    "user_choice": user_answer,
                    "correct_answer": correct_answer,
                    "user_answer_text": user_answer_text,
                    "correct_answer_text": correct_answer_text,
                    "wrong_count": 1,
                    "question_type": question_type  # Include question type for frontend differentiation
                }
                recent_wrong_questions.append(wrong_question)
        
        # Collect all wrong questions across all submissions for user_learning_profiles
        # This gives us a more comprehensive view of the user's weak areas
        all_wrong_questions = {}
        for submission in test_submissions:
                # Get questions from the attempts array if it exists,
                # otherwise fallback to questions at the root level
                submission_questions = []
                if "attempts" in submission and submission["attempts"] and len(submission["attempts"]) > 0:
                    # Get the latest attempt from the attempts array
                    latest_attempt = submission["attempts"][-1]
                    submission_questions = latest_attempt.get("questions", [])
                else:
                    # Fallback to questions at the root level (old structure)
                    submission_questions = submission.get("questions", [])
                    if not submission_questions:
                        submission_questions = []
                    
                for q in submission_questions:
                    question_key = None # Initialize question_key
                    if q.get("is_correct", True) is False:
                        question_key = q.get("question", "Unknown Question")  # Assign only if incorrect
                        
                        # Indent the following block to be INSIDE the 'if incorrect' check
                        if question_key in all_wrong_questions:
                            all_wrong_questions[question_key]["wrong_count"] += 1
                        else:
                            # Get question type (default to multiple_choice if not specified)
                            question_type = q.get("question_type", "multiple_choice")
                            
                            # Special handling for short answer questions
                            if question_type == "short_answer":
                                # For short answers, use text answers directly
                                user_answer = ""  # No choice key
                                correct_answer = ""  # No choice key
                                user_answer_text = q.get("user_answer_text", q.get("user_answer", "Unknown Answer"))
                                correct_answer_text = q.get("ideal_answer", q.get("correct_answer_text", "Unknown Answer"))
                            else:
                                # For multiple choice questions
                                user_answer = q.get("user_answer", q.get("user_choice", ""))
                                correct_answer = q.get("correct_answer", "")
                                user_answer_text = q.get("user_answer_text", "Unknown Answer")
                                correct_answer_text = q.get("correct_answer_text", "Unknown Answer")
                                
                                # Get full text from choices if available
                                if q.get("choices") and user_answer in q.get("choices", {}):
                                        user_answer_text = q.get("choices", {}).get(user_answer, "Unknown Answer")
                                if q.get("choices") and correct_answer in q.get("choices", {}):
                                        correct_answer_text = q.get("choices", {}).get(correct_answer, "Unknown Answer")
                            
                            all_wrong_questions[question_key] = {
                                "question_id": q.get("question_id", "unknown"),
                                "question": question_key,
                                "user_choice": user_answer,
                                "correct_answer": correct_answer,
                                "user_answer_text": user_answer_text,
                                "correct_answer_text": correct_answer_text,
                                "wrong_count": 1,
                                "question_type": question_type  # Include question type for frontend differentiation
                            }
        
        # Sort by wrong count (descending) to get the most problematic questions
        sorted_weak_areas = sorted(
            all_wrong_questions.values(), 
            key=lambda x: x["wrong_count"], 
            reverse=True
        )[:5]  # Get top 5 weak areas

        # Calculate weekly progress
        current_week = datetime.now(timezone.utc) - timedelta(days=datetime.now(timezone.utc).weekday())
        weekly_progress = [
            {"week_start": current_week.isoformat(), "average_accuracy": new_avg_accuracy}
        ]

        # Update `test_analytics`
        db.test_analytics.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "total_tests": total_tests,
                    "average_score": new_avg_score,
                    "average_accuracy": new_avg_accuracy,
                    "recent_wrong_questions": recent_wrong_questions[:5],
                    "weekly_progress": weekly_progress,
                    "latest_test": latest_test
                }
            },
            upsert=True
        )
        
        # Get existing user learning profile to preserve AI chat interactions
        user_profile = db.user_learning_profiles.find_one({"user_id": user_id})
        ai_chat_interactions = []
        
        if user_profile:
            ai_chat_interactions = user_profile.get("ai_chat_interactions", [])
        
        # Update user_learning_profiles
        db.user_learning_profiles.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "performance_summary": {
                        "total_tests": total_tests,
                        "average_score": new_avg_score,
                        "average_accuracy": new_avg_accuracy,
                        "most_recent_test_date": most_recent_test_date
                    },
                    "weak_areas": sorted_weak_areas,  # Store most problematic questions across all tests
                    "weekly_progress": weekly_progress,
                    "ai_chat_interactions": ai_chat_interactions  # Preserve existing AI chat interactions
                }
            },
            upsert=True
        )
    except Exception as e:
        logger.error(f"Error in update_user_test_analytics: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")

@router.get("/practice/results/{user_id}")
async def get_all_test_results(user_id: str):
    """
    Retrieve all test results for a specific user.
    """
    try:
        results = list(db.test_submissions.find({"user_id": user_id}))

        if not results:
            return {
                "user_id": user_id,
                "message": NO_TEST_RESULTS,
                "test_results": []
            }

        # Format response
        formatted_results = []
        for result in results:
            # Get questions and attempt info from the attempts array if it exists
            attempt_number = 1
            attempts_array = result.get("attempts", [])
            total_questions = result.get("total_questions", 0)
            
            if attempts_array and len(attempts_array) > 0:
                # Get the latest attempt from the attempts array
                latest_attempt = attempts_array[-1]
                questions = latest_attempt.get("questions", [])
                attempt_number = latest_attempt.get("attempt_number", len(attempts_array))
                
                # Calculate total_questions if not already set
                if total_questions == 0:
                    total_questions = len(questions)
            else:
                # Fallback to questions at the root level (old structure)
                questions = result.get("questions", [])
                attempt_number = result.get("attempt_number", 1)
                
                # Calculate total_questions if not already set
                if total_questions == 0:
                    total_questions = len(questions)
            
            formatted_results.append({
                "submission_id": str(result["_id"]),
                "user_id": result["user_id"],
                "test_id": result["test_id"],
                "study_guide_id": result["study_guide_id"],  # Ensure it's returned as a string
                "score": result["score"],
                "accuracy": result["accuracy"],
                "total_questions": total_questions,
                "attempt_number": attempt_number,
                "time_taken": result.get("time_taken", latest_attempt.get("time_taken", 0) if attempts_array else 0),
                "submitted_at": result["submitted_at"].isoformat(),
                "status": result.get("status", "completed"),
                "mastered": result.get("mastered", False),
                "needs_remediation": result.get("needs_remediation", False),
                "attempts_remaining": result.get("attempts_remaining", 0),
                "can_retry": result.get("can_retry", False)
            })

        return {
            "user_id": user_id,
            "test_results": formatted_results
        }

    except Exception as e:
        logger.error(f"Error retrieving test results: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error retrieving test results: {str(e)}")

@router.get("/practice/results/{user_id}/{test_id}")
async def get_test_result(user_id: str, test_id: str):
    """
    Retrieve a specific test result for a user, including full answer choices.
    """
    try:
        # Fetch test submission
        result = db.test_submissions.find_one({"user_id": user_id, "test_id": test_id})
        if not result:
            return {
                "message": "Test result not found",
                "error": "The requested test result could not be found in the database."
            }

        # Get questions from the latest attempt in the attempts array if it exists
        questions = []
        attempt_number = 1
        attempts_array = result.get("attempts", [])
        if attempts_array and len(attempts_array) > 0:
            # Get the latest attempt from the attempts array
            latest_attempt = attempts_array[-1]
            questions = latest_attempt.get("questions", [])
            attempt_number = latest_attempt.get("attempt_number", len(attempts_array))
        else:
            # Fallback to questions at the root level (old structure)
            questions = result.get("questions", [])
            attempt_number = result.get("attempt_number", 1)
        
        # Calculate total_questions if not present
        total_questions = result.get("total_questions", len(questions))

        formatted_result = {
            "result_id": str(result["_id"]),
            "user_id": result["user_id"],
            "test_id": result["test_id"],
            "study_guide_id": result["study_guide_id"],
            "study_guide_title": result.get("study_guide_title", "Practice Test"),
            "score": result["score"],
            "accuracy": result["accuracy"],
            "total_questions": total_questions,
            "time_taken": result["time_taken"] if "time_taken" in result else (latest_attempt.get("time_taken", 0) if attempts_array else 0),
            "status": result.get("status", "completed"),
            "submitted_at": result["submitted_at"],
            "questions": questions,
            "attempt_number": attempt_number,
            "remediation_viewed": result.get("remediation_viewed", False),
            "mastered": result.get("mastered", False),
            "needs_remediation": result.get("needs_remediation", False),
            "attempts_remaining": result.get("attempts_remaining", 0),
            "can_retry": result.get("can_retry", False)
        }
        
        return formatted_result

    except Exception as e:
        logger.error(f"Error in get_test_result: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail="Error retrieving test result: " + str(e))

@router.get("/results/guide/{study_guide_id}")
async def get_guide_test_results(study_guide_id: str, user_id: str = None):
    """
    Retrieve all test submissions related to a specific study guide.
    If user_id is provided, filter by both study_guide_id and user_id.
    """
    try:
        # Construct query based on parameters
        query = {"study_guide_id": str(study_guide_id)}
        
        # Add user_id filter if provided
        if user_id:
            query["user_id"] = user_id
            logger.info(f"Filtering guide results by user_id: {user_id} and study_guide_id: {study_guide_id}")
        else:
            logger.info(f"Retrieving ALL results for study_guide_id: {study_guide_id} (no user filter)")
        
        results = list(db.test_submissions.find(query))

        if not results:
            return {
                "study_guide_id": study_guide_id,
                "user_id": user_id,
                "test_results": [],
                "message": NO_STUDY_GUIDE_RESULTS
            }

        formatted_results = []
        for result in results:
            # Get the attempt number from the attempts array if it exists
            attempt_number = 1
            attempts_array = result.get("attempts", [])
            total_questions = result.get("total_questions", 0)
            
            if attempts_array and len(attempts_array) > 0:
                # Get the latest attempt from the attempts array
                latest_attempt = attempts_array[-1]
                questions = latest_attempt.get("questions", [])
                attempt_number = latest_attempt.get("attempt_number", len(attempts_array))
                
                # Calculate total_questions if not already set
                if total_questions == 0:
                    total_questions = len(questions)
            else:
                # Fallback to questions at the root level (old structure)
                questions = result.get("questions", [])
                attempt_number = result.get("attempt_number", 1)
                
                # Calculate total_questions if not already set
                if total_questions == 0:
                    total_questions = len(questions)
                    
            formatted_results.append({
                "submission_id": str(result["_id"]),
                "user_id": result["user_id"],
                "test_id": result["test_id"],
                "study_guide_id": result["study_guide_id"],  # Ensure it's returned as a string
                "score": result["score"],
                "accuracy": result["accuracy"],
                "total_questions": total_questions,
                "attempt_number": attempt_number,
                "time_taken": result.get("time_taken", latest_attempt.get("time_taken", 0) if attempts_array else 0),
                "submitted_at": result["submitted_at"].isoformat(),
                "status": result.get("status", "completed"),
                "mastered": result.get("mastered", False),
                "needs_remediation": result.get("needs_remediation", False),
                "can_retry": result.get("can_retry", False)
            })

        return {
            "study_guide_id": study_guide_id,
            "user_id": user_id,
            "test_results": formatted_results
        }

    except Exception as e:
        logger.error(f"Error retrieving test results: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error retrieving test results: {str(e)}")

@router.post("/slides/generate-practices")
async def generate_slides_practice_tests(request: SlidesGuideRequest):
    """
    Generate practice tests from a slides-based study guide.
    
    Args:
        request: The request containing the guide_id and include_short_answer flag
        
    Returns:
        The generated practice tests
    """
    try:
        guide_id = request.guide_id
        include_short_answer = request.include_short_answer
        
        # Try to convert guide_id to ObjectId
        if len(guide_id) == 24:
            try:
                guide_id_obj = ObjectId(guide_id)
            except:
                guide_id_obj = guide_id
        else:
            guide_id_obj = guide_id
            
        # Retrieve the slides study guide from MongoDB
        study_guide = db.study_guides_slides.find_one({"_id": guide_id_obj})
        
        if not study_guide:
            raise HTTPException(status_code=404, detail="Slides study guide not found")
            
        # Store practice tests for each topic
        practice_tests = []
        
        for topic in study_guide.get("topics", []):
            topic_title = topic.get("title", "Unknown Topic")
            
            multiple_choice = []
            short_answer = []
            
            # Extract questions from the nested structure
            # First, check if topic.quizzes is an array
            topic_quizzes = topic.get("quizzes", [])
            
            if isinstance(topic_quizzes, list):
                # Iterate through each quiz item in the array
                for quiz_item in topic_quizzes:
                    # Check if the quiz_item has a quizzes object with multiple_choice
                    inner_quizzes = quiz_item.get("quizzes", {})
                    if isinstance(inner_quizzes, dict):
                        # Extract multiple choice questions
                        if "multiple_choice" in inner_quizzes:
                            mc_questions = inner_quizzes.get("multiple_choice", [])
                            multiple_choice.extend(mc_questions)
                            logger.info(f"Found {len(mc_questions)} multiple choice questions in topic {topic_title}")
                        
                        # Extract short answer questions if they exist and are requested
                        if include_short_answer and "short_answer" in inner_quizzes:
                            sa_questions = inner_quizzes.get("short_answer", [])
                            short_answer.extend(sa_questions)
                            logger.info(f"Found {len(sa_questions)} short answer questions in topic {topic_title}")
            
            elif isinstance(topic_quizzes, dict):
                # Handle the case where quizzes might be a dict directly
                if "multiple_choice" in topic_quizzes:
                    mc_questions = topic_quizzes.get("multiple_choice", [])
                    multiple_choice.extend(mc_questions)
                    logger.info(f"Found {len(mc_questions)} multiple choice questions in topic {topic_title} (dict format)")
                
                # Extract short answer from dict format
                if include_short_answer and "short_answer" in topic_quizzes:
                    sa_questions = topic_quizzes.get("short_answer", [])
                    short_answer.extend(sa_questions)
                    logger.info(f"Found {len(sa_questions)} short answer questions in topic {topic_title} (dict format)")
            
            # Only create a practice test if we have any questions
            if multiple_choice or (include_short_answer and short_answer):
                practice_test = {
                    "practice_test_id": str(uuid.uuid4()),
                    "study_guide_id": str(study_guide["_id"]),
                    "study_guide_title": study_guide.get("title", "Slides Study Guide"),
                    "section_title": topic_title,
                    "questions": multiple_choice,
                    "guide_type": "slides",  # Mark this as a slides-based test
                    "short_answer": short_answer if include_short_answer else []  # Add short answer questions
                }
                
                logger.info(f"Created practice test for topic {topic_title} with {len(multiple_choice)} multiple choice and {len(short_answer)} short answer questions")
                
                # Save to MongoDB
                db.practice_tests.insert_one(jsonable_encoder(practice_test))
                practice_tests.append(practice_test)
        
        if not practice_tests:
            raise HTTPException(status_code=404, detail="No quizzes found in the slides study guide")
            
        return {
            "message": "Practice tests generated successfully for slides study guide",
            "practice_tests": practice_tests
        }
    except Exception as e:
        logger.error(f"Error generating practice tests for slides: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error generating practice tests: {str(e)}")

def update_study_guide_analytics(user_id: str, study_guide_id: str):
    """
    Update analytics specific to a study guide for a user.
    """
    try:
        logger.info(f"Updating study guide analytics for user {user_id} and study guide {study_guide_id}")
        
        # Try to convert study_guide_id to ObjectId if it's a valid MongoDB ObjectId
        study_guide_id_query = study_guide_id
        try:
            if len(study_guide_id) == 24:  # Check if it could be a valid ObjectId
                study_guide_id_query = ObjectId(study_guide_id)
        except (ValueError, TypeError):
            pass  # If conversion fails, use the original string
        
        # Initialize analytics extra data
        analytics_data_extra = {}
        
        # Fetch all submissions for this user and study guide using both string and ObjectId formats
        # IMPORTANT: Make sure we're filtering by both user_id AND study_guide_id
        query = {
            "user_id": user_id,  # Filter by user_id
            "$or": [
                {"study_guide_id": study_guide_id},
                {"study_guide_id": str(study_guide_id_query)}
            ]
        }
        
        logger.info(f"Finding test submissions with query: {query}")
        study_guide_submissions = list(db.test_submissions.find(query))
        
        logger.info(f"Found {len(study_guide_submissions)} test submissions for user {user_id} and study guide {study_guide_id}")

        if not study_guide_submissions:
            # No submissions found, update with empty values
            db.study_guide_analytics.update_one(
                {"user_id": user_id, "study_guide_id": study_guide_id},
                {
                    "$set": {
                        "user_id": user_id,  # Ensure user_id is always set
                        "study_guide_id": study_guide_id,  # Ensure study_guide_id is always set
                        "total_tests": 0,
                        "average_score": 0,
                        "average_accuracy": 0,
                        "recent_wrong_questions": [],
                        "weekly_progress": [],
                        "latest_test": None,
                        "last_updated": datetime.now(timezone.utc).isoformat(),
                        "message": "No test data available for this study guide."
                    }
                },
                upsert=True
            )
            logger.info(f"No submissions found, updated with empty values for user {user_id}")
            return

        # Find study guide title from the submissions or directly from the study_guides collection
        study_guide_title = None
        
        # Try to get title from submissions first
        if study_guide_submissions and "study_guide_title" in study_guide_submissions[0]:
            study_guide_title = study_guide_submissions[0].get("study_guide_title")
        
        # If not found, try to get from study_guides collection
        if not study_guide_title:
            try:
                # First try regular study guides collection
                study_guide = db.study_guides.find_one({"_id": study_guide_id_query})
                if study_guide and "title" in study_guide:
                    study_guide_title = study_guide["title"]
                
                # If not found, check slides-based study guides
                if not study_guide_title:
                    if isinstance(study_guide_id_query, ObjectId):
                        slides_guide = db.study_guides_slides.find_one({"_id": study_guide_id_query})
                    else:
                        slides_guide = db.study_guides_slides.find_one({"_id": study_guide_id_query})
                    
                    if slides_guide and "title" in slides_guide:
                        study_guide_title = slides_guide["title"]
                        # Add a guide_type field to analytics to distinguish slide guides
                        analytics_data_extra = {"guide_type": "slides"}
                    
                logger.info(f"Found study guide title: {study_guide_title}")
            except Exception as e:
                logger.warning(f"Error fetching study guide: {str(e)}")

        # Compute study guide-specific analytics
        total_tests = len(study_guide_submissions)
        total_score = sum(sub["score"] for sub in study_guide_submissions)
        total_accuracy = sum(sub["accuracy"] for sub in study_guide_submissions)

        avg_score = round(total_score / total_tests, 2)
        avg_accuracy = round(total_accuracy / total_tests, 2)

        # Get latest test submission for this study guide
        latest_test = max(study_guide_submissions, key=lambda x: x["submitted_at"])
        
        # Find persistent weak areas across all submissions for this study guide
        all_wrong_questions = {}
        for submission in study_guide_submissions:
            # Get questions from the attempts array if it exists,
            # otherwise fallback to questions at the root level
            submission_questions = []
            if "attempts" in submission and submission["attempts"] and len(submission["attempts"]) > 0:
                # Get the latest attempt from the attempts array
                latest_attempt = submission["attempts"][-1]
                submission_questions = latest_attempt.get("questions", [])
            else:
                # Fallback to questions at the root level (old structure)
                submission_questions = submission.get("questions", [])
                if not submission_questions:
                    submission_questions = []
                
            for q in submission_questions:
                question_key = None # Initialize question_key
                if q.get("is_correct", True) is False:
                    question_key = q.get("question", "Unknown Question")  # Assign only if incorrect
                    
                    # Indent the following block to be INSIDE the 'if incorrect' check
                    if question_key in all_wrong_questions:
                        all_wrong_questions[question_key]["wrong_count"] += 1
                    else:
                        # Get question type (default to multiple_choice if not specified)
                        question_type = q.get("question_type", "multiple_choice")
                        
                        # Special handling for short answer questions
                        if question_type == "short_answer":
                            # For short answers, use text answers directly
                            user_answer = ""  # No choice key
                            correct_answer = ""  # No choice key
                            user_answer_text = q.get("user_answer_text", q.get("user_answer", "Unknown Answer"))
                            correct_answer_text = q.get("ideal_answer", q.get("correct_answer_text", "Unknown Answer"))
                        else:
                            # For multiple choice questions
                            user_answer = q.get("user_answer", q.get("user_choice", ""))
                            correct_answer = q.get("correct_answer", "")
                            user_answer_text = q.get("user_answer_text", "Unknown Answer")
                            correct_answer_text = q.get("correct_answer_text", "Unknown Answer")
                            
                            # Get full text from choices if available
                            if q.get("choices") and user_answer in q.get("choices", {}):
                                user_answer_text = q.get("choices", {}).get(user_answer, "Unknown Answer")
                            if q.get("choices") and correct_answer in q.get("choices", {}):
                                correct_answer_text = q.get("choices", {}).get(correct_answer, "Unknown Answer")
                        
                        all_wrong_questions[question_key] = {
                            "question_id": q.get("question_id", "unknown"),
                            "question": question_key,
                            "user_choice": user_answer,
                            "correct_answer": correct_answer,
                            "user_answer_text": user_answer_text,
                            "correct_answer_text": correct_answer_text,
                            "wrong_count": 1,
                            "question_type": question_type  # Include question type for frontend differentiation
                        }
        
        # Sort by wrong count (descending) to find the most problematic areas
        sorted_weak_areas = sorted(
            all_wrong_questions.values(), 
            key=lambda x: x["wrong_count"], 
            reverse=True
        )[:5]  # Top 5 weak areas

        # Calculate weekly progress data (simple for now, just the current average)
        current_week = datetime.now(timezone.utc) - timedelta(days=datetime.now(timezone.utc).weekday())
        weekly_progress = [
            {"week_start": current_week.isoformat(), "average_accuracy": avg_accuracy}
        ]

        # Format latest test for response (clean _id and other MongoDB-specific fields)
        latest_test_copy = {}
        if latest_test:
            latest_test_copy = dict(latest_test)
        if "_id" in latest_test_copy:
            latest_test_copy["_id"] = str(latest_test_copy["_id"])
            
            # Ensure all required fields exist
            for field in ["user_id", "test_id", "study_guide_id", "score", "accuracy"]:
                if field not in latest_test_copy:
                    latest_test_copy[field] = ""
                    
            # Check for questions in the attempts array
            if "attempts" in latest_test_copy and latest_test_copy["attempts"] and len(latest_test_copy["attempts"]) > 0:
                # Get questions from the latest attempt
                latest_attempt = latest_test_copy["attempts"][-1]
                latest_test_copy["questions"] = latest_attempt.get("questions", [])
            elif "questions" not in latest_test_copy:
                latest_test_copy["questions"] = []
        
        # Ensure study_guide_id is a string for consistent storage
        study_guide_id_str = str(study_guide_id)
        
        # Update persistent analytics in the database for this user-study guide combination
        analytics_data = {
            "user_id": user_id,  # Ensure user_id is always set
            "study_guide_id": study_guide_id_str,  # Ensure study_guide_id is always set
            "total_tests": total_tests,
            "average_score": avg_score,
            "average_accuracy": avg_accuracy,
            "recent_wrong_questions": sorted_weak_areas,
            "weekly_progress": weekly_progress,
            "latest_test": latest_test_copy,
            "study_guide_title": study_guide_title,
            "last_updated": datetime.now(timezone.utc).isoformat(),
            **analytics_data_extra
        }
        
        db.study_guide_analytics.update_one(
            {"user_id": user_id, "study_guide_id": study_guide_id_str},
            {"$set": analytics_data},
            upsert=True
        )
        logger.info(f"Successfully updated study guide analytics for user {user_id} with {total_tests} tests and {len(sorted_weak_areas)} weak areas")
    except Exception as e:
        logger.error(f"Error updating study guide analytics: {str(e)}")
        import traceback

@router.get("/all-with-tests/{user_id}")
async def get_all_guides_with_tests(user_id: str):
    """
    Retrieve all data needed for the Practice page in one request.
    
    This consolidated endpoint combines:
    1. All regular study guides
    2. All slides guides
    3. Guide analytics data for the user
    4. Practice tests for all guides
    5. User's completed tests
    
    Returns everything in one response, reducing API calls from N+2 to 1.
    
    Args:
        user_id: The ID of the user to get data for
        
    Returns:
        A consolidated response with all required data
    """
    try:
        logger.info(f"Retrieving consolidated data for user {user_id}")
        start_time = time.time()
        
        # 1. Get all regular study guides
        regular_guides = []
        study_guides_cursor = db.study_guides.find({}, {"title": 1, "_id": 1})
        for guide in study_guides_cursor:
            regular_guides.append({
                "study_guide_id": str(guide["_id"]),
                "title": guide["title"]
            })
        
        # 2. Get all slides guides
        slides_guides = get_slides_study_guide()
        
        # 3. Get guide analytics data
        # Leverage existing endpoint logic
        from app.routes.user_routes import get_all_study_guide_analytics
        all_guide_analytics = await get_all_study_guide_analytics(user_id)
        
        # 4. Get practice tests for regular guides
        regular_guide_tests = {}
        for guide in regular_guides:
            title = guide["title"]
            practice_tests = list(db.practice_tests.find({"study_guide_title": title}, {"_id": 0}))
            regular_guide_tests[title] = practice_tests
        
        # 5. Get practice tests for slides guides
        slides_guide_tests = {}
        for guide in slides_guides:
            guide_id = str(guide["_id"])
            practice_tests = list(db.practice_tests.find(
                {"study_guide_id": guide_id, "guide_type": "slides"}, 
                {"_id": 0}
            ))
            slides_guide_tests[guide_id] = practice_tests
        
        # 6. Get user's completed tests
        completed_tests = []
        test_submissions = list(db.test_submissions.find({"user_id": user_id}))
        completed_test_ids = set()
        
        for result in test_submissions:
            test_id = result["test_id"]
            completed_test_ids.add(test_id)
            
            # Also collect minimal information about the submission for progress calculation
            completed_tests.append({
                "test_id": test_id,
                "study_guide_id": result["study_guide_id"],
                "score": result["score"],
                "accuracy": result["accuracy"],
                "submitted_at": result["submitted_at"].isoformat() if isinstance(result["submitted_at"], datetime) else result["submitted_at"]
            })
        
        # Calculate progress for guides
        guide_progress = {}
        
        # For regular guides
        for title, tests in regular_guide_tests.items():
            if not tests:
                guide_progress[title] = 0
                continue
                
            total_tests = len(tests)
            completed = sum(1 for test in tests if test["practice_test_id"] in completed_test_ids)
            progress = (completed / total_tests * 100) if total_tests > 0 else 0
            guide_progress[title] = progress
        
        # For slides guides
        for guide_id, tests in slides_guide_tests.items():
            if not tests:
                guide_progress[guide_id] = 0
                continue
                
            total_tests = len(tests)
            completed = sum(1 for test in tests if test["practice_test_id"] in completed_test_ids)
            progress = (completed / total_tests * 100) if total_tests > 0 else 0
            guide_progress[guide_id] = progress
            
        elapsed_time = time.time() - start_time
        logger.info(f"Consolidated data retrieval completed in {elapsed_time:.2f} seconds")
        
        # Return consolidated response
        return {
            "regular_guides": regular_guides,
            "slides_guides": slides_guides,
            "guide_analytics": all_guide_analytics.get("study_guides", []),
            "regular_guide_tests": regular_guide_tests,
            "slides_guide_tests": slides_guide_tests,
            "completed_tests": completed_tests,
            "guide_progress": guide_progress
        }
        
    except Exception as e:
        logger.error(f"Error retrieving consolidated guide data: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error retrieving consolidated guide data: {str(e)}")

@router.get("/slides-guide-with-data/{guide_id}/{user_id}")
async def get_slides_guide_with_data(guide_id: str, user_id: str):
    """
    Retrieve all data needed for the slides guide page in one request.
    
    This consolidated endpoint combines:
    1. Slides guide data
    2. Practice tests for the guide
    3. User's completed tests for this guide
    4. Topic mastery statuses for topics in this guide
    5. Test prerequisites/lock statuses
    
    Returns everything in one response, reducing multiple API calls to a single call.
    
    Args:
        guide_id: The ID of the slides guide
        user_id: The ID of the user viewing the guide
        
    Returns:
        A consolidated response with all required data
    """
    try:
        logger.info(f"Retrieving consolidated slides guide data for user {user_id}, guide {guide_id}")
        start_time = time.time()
        
        # 1. Get the slides guide data
        guide = get_slides_study_guide(guide_id)
        if not guide:
            raise HTTPException(status_code=404, detail=f"Slides study guide with ID '{guide_id}' not found")
        
        # 2. Get practice tests for this guide
        practice_tests = list(db.practice_tests.find(
            {"study_guide_id": guide_id, "guide_type": "slides"}, 
            {"_id": 0}
        ))
        
        # <<< Add pre-encoding here >>>
        try:
            practice_tests_encoded = jsonable_encoder(practice_tests)
        except Exception as encode_error:
            logger.error(f"Error pre-encoding practice_tests for guide {guide_id}: {encode_error}")
            # Optionally re-raise or handle differently, e.g., return empty tests
            raise HTTPException(status_code=500, detail=f"Error encoding practice tests data: {encode_error}")
        
        # 3. Get user's completed tests for this guide
        completed_tests = []
        completed_test_ids = set()
        
        test_submissions = list(db.test_submissions.find({
            "user_id": user_id,
            "study_guide_id": guide_id
        }))
        
        for result in test_submissions:
            test_id = result["test_id"]
            completed_test_ids.add(test_id)
            
            completed_tests.append({
                "test_id": test_id,
                "score": result.get("score", 0),
                "accuracy": result.get("accuracy", 0),
                "submitted_at": result["submitted_at"].isoformat() if isinstance(result["submitted_at"], datetime) else result["submitted_at"]
            })
        
        # 4. Get topic mastery statuses
        # This requires calling the mastery service for each topic
        topic_statuses = []
        
        if guide.get("topics"):
            # --- CORRECTED: Import existing functions from SERVICE layer --- 
            from app.services.bloom_mastery_service import is_topic_unlocked # Correct function name
            
            for topic in guide["topics"]:
                topic_title = topic.get("title")
                if topic_title:
                    # Check if the topic has prerequisites
                    prerequisites = topic.get("topic_prerequisites", [])
                    
                    # Call the service function
                    try:
                        # --- CORRECTED: Call the correct function --- 
                        status_data = is_topic_unlocked(user_id, guide_id, topic_title)
                        
                        # Ensure the returned status data is serializable (basic dict)
                        # Add prerequisites list (as strings) for frontend context
                        serializable_status = {
                            "topic_title": topic_title,
                            "is_unlocked": status_data.get("is_unlocked", False),
                            "is_mastered": status_data.get("is_mastered", False),
                            "review_recommended": status_data.get("review_recommended", False),
                            "attempts_used": status_data.get("attempts_used", 0),
                            "mastery_percentage": status_data.get("mastery_percentage", 0.0),
                            "prerequisites": prerequisites # Keep the list of IDs 
                        }
                        topic_statuses.append(serializable_status)

                    except Exception as e:
                        logger.error(f"Error getting topic status for {topic_title}: {str(e)}")
                        # Add a default status in case of error
                        topic_statuses.append({
                            "topic_title": topic_title,
                            "is_unlocked": False,
                            "is_mastered": False,
                            "prerequisites": prerequisites,
                            "error": str(e)
                        })
        
        # 5. Get test lock statuses
        test_statuses = []
        
        # Create a map of topic unlock status for quick lookup
        topic_unlock_map = {status["topic_title"]: status["is_unlocked"] for status in topic_statuses}
        
        for test in practice_tests: # Use the original (non-encoded) list here
            test_id = test.get("practice_test_id")
            topic_title = test.get("section_title")
            
            if test_id and topic_title:
                try:
                    # --- CORRECTED: Import existing function from SERVICE layer --- 
                    from app.services.bloom_mastery_service import is_test_unlocked # Correct function name

                    is_topic_unlocked = topic_unlock_map.get(topic_title, False)
                    
                    # --- CORRECTED: Call the correct function --- 
                    status_data = is_test_unlocked(user_id, guide_id, topic_title, test_id)

                    # --- Ensure Prerequisites are Serializable --- 
                    prereqs_list = status_data.get("prerequisites", [])
                    serializable_prereqs = []
                    if isinstance(prereqs_list, list):
                        for prereq in prereqs_list:
                            if hasattr(prereq, 'model_dump'): # Check if it's a Pydantic v2 model
                                serializable_prereqs.append(prereq.model_dump())
                            elif isinstance(prereq, dict):
                                serializable_prereqs.append(prereq) # Already a dict
                            elif isinstance(prereq, str):
                                serializable_prereqs.append({"id": prereq, "title": prereq}) # Handle simple list of IDs
                            # Add .dict() for Pydantic v1 if needed
                    # --------------------------------------------
                    
                    test_statuses.append({
                        "test_id": test_id,
                        "topic_title": topic_title,
                        "is_unlocked": is_topic_unlocked and status_data.get("is_unlocked", False), # Test unlocked only if topic is too
                        "prerequisites": serializable_prereqs, # Use the serializable list
                        "latest_submission_id": status_data.get("latest_submission_id") # Pass this through if service provides it
                    })
                except Exception as e:
                    logger.error(f"Error checking test status for {test_id}: {str(e)}")
                    # Add a default status in case of error
                    test_statuses.append({
                        "test_id": test_id,
                        "topic_title": topic_title,
                        "is_unlocked": False,
                        "error": str(e)
                    })
        
        elapsed_time = time.time() - start_time
        logger.info(f"Consolidated slides guide data retrieval completed in {elapsed_time:.2f} seconds")
        
        # Return consolidated response
        return {
            "guide": guide,
            "practice_tests": practice_tests_encoded,
            "completed_tests": list(completed_test_ids),
            "topic_statuses": topic_statuses,
            "test_statuses": test_statuses
        }
        
    except Exception as e:
        logger.error(f"Error retrieving consolidated slides guide data: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error retrieving consolidated slides guide data: {str(e)}")

# Helper function to determine if a test is the first in its topic
def is_first_test_in_topic(practice_tests, test_id, topic_title):
    """
    Determines if a test is the first test in its topic.
    The first test in each topic should have no prerequisites.
    
    Args:
        practice_tests: List of practice tests
        test_id: The current test ID
        topic_title: The topic title
        
    Returns:
        bool: True if this is the first test in the topic
    """
    # Get all tests for this topic
    topic_tests = [test for test in practice_tests if test.get("section_title") == topic_title]
    
    # Sort by created time if available
    if all("created_at" in test for test in topic_tests):
        topic_tests.sort(key=lambda x: x.get("created_at", ""))
    
    # Check if this is the first test
    return len(topic_tests) > 0 and topic_tests[0].get("practice_test_id") == test_id

@router.get("/guide-with-data/{title}/{user_id}")
async def get_guide_with_data(title: str, user_id: str):
    """
    Retrieve all data needed for a regular study guide page in one request.
    
    This consolidated endpoint combines:
    1. Study guide data
    2. Practice tests for the guide
    3. User's completed tests for this guide
    4. Guide analytics data
    
    Returns everything in one response, reducing multiple API calls to a single call.
    
    Args:
        title: The title of the study guide
        user_id: The ID of the user viewing the guide
        
    Returns:
        A consolidated response with all required data
    """
    try:
        logger.info(f"Retrieving consolidated guide data for user {user_id}, guide title: '{title}'")
        start_time = time.time()
        
        # 1. Get the study guide
        # Use the existing function which supports decoded titles
        decoded_title = unquote(unquote(title))
        logger.info(f"Looking for study guide with title: '{decoded_title}'")
        
        # Try case-sensitive exact match first
        study_guide = db.study_guides.find_one({"title": decoded_title}, {"_id": 1, "title": 1, "chapters": 1})
        
        # If not found, try case-insensitive search
        if not study_guide:
            logger.info(f"Exact match not found, trying case-insensitive search")
            # Use regex with 'i' option for case-insensitive match
            study_guide = db.study_guides.find_one(
                {"title": {"$regex": f"^{decoded_title}$", "$options": "i"}}, 
                {"_id": 1, "title": 1, "chapters": 1}
            )
        
        if not study_guide:
            logger.warning(f"Study guide with title '{decoded_title}' not found after all search attempts")
            raise HTTPException(status_code=404, detail=f"Study guide with title '{decoded_title}' not found")

        # Convert `_id` to a string and structure response
        study_guide_id = str(study_guide["_id"])
        study_guide["study_guide_id"] = study_guide_id
        del study_guide["_id"]
        
        logger.info(f"Successfully found study guide: '{study_guide['title']}'")
        
        # 2. Get practice tests for this guide
        practice_tests = list(db.practice_tests.find(
            {"study_guide_title": study_guide['title']}, 
            {"_id": 0}
        ))
        
        # 3. Get user's completed tests for this guide
        completed_tests = []
        completed_test_ids = set()
        
        test_submissions = list(db.test_submissions.find({
            "user_id": user_id,
            "study_guide_id": study_guide_id
        }))
        
        for result in test_submissions:
            test_id = result["test_id"]
            completed_test_ids.add(test_id)
            
            completed_tests.append({
                "test_id": test_id,
                "score": result.get("score", 0),
                "accuracy": result.get("accuracy", 0),
                "submitted_at": result["submitted_at"].isoformat() if isinstance(result["submitted_at"], datetime) else result["submitted_at"]
            })
            
        # 4. Get guide analytics
        guide_analytics = None
        try:
            # Use existing analytics logic from user_routes
            from app.routes.user_routes import get_test_analytics_by_guide
            guide_analytics = await get_test_analytics_by_guide(user_id, study_guide_id)
        except Exception as e:
            logger.error(f"Error getting guide analytics: {str(e)}")
            # If we can't get guide analytics, provide a simple empty structure
            guide_analytics = {
                "total_tests": 0,
                "average_score": 0,
                "average_accuracy": 0
            }
        
        # 5. Get section mastery statuses
        section_statuses = []
        if study_guide.get("chapters"):
            # Import necessary functions here, inside the try block to avoid circular imports if needed
            from app.routes.mastery_routes import check_topic_status
            
            for chapter in study_guide["chapters"]:
                for section in chapter.get("sections", []):
                    section_title = section.get("title")
                    if section_title:
                        try:
                            # Use check_topic_status, treating section_title as topic_id
                            status = check_topic_status(user_id, study_guide_id, section_title)
                            # Ensure status is a dictionary before accessing keys
                            if isinstance(status, dict):
                                section_statuses.append({
                                    "section_title": section_title,
                                    "is_unlocked": status.get("is_unlocked", False),
                                    "is_mastered": status.get("is_mastered", False),
                                    "review_recommended": status.get("review_recommended", False),
                                    "attempts_used": status.get("attempts_used", 0),
                                    "mastery_percentage": status.get("mastery_percentage", 0.0)
                                })
                            else:
                                logger.error(f"Unexpected status type for section '{section_title}': {type(status)}")
                                # Append default status on unexpected type
                                section_statuses.append({
                                    "section_title": section_title,
                                    "is_unlocked": False, 
                                    "is_mastered": False,
                                    "error": "Invalid status format received"
                                })
                        except Exception as e:
                            logger.error(f"Error checking section status for '{section_title}': {str(e)}")
                            section_statuses.append({
                                "section_title": section_title,
                                "is_unlocked": False, # Default to locked on error
                                "is_mastered": False,
                                "error": str(e)
                            })
                            
        # 6. Get test lock statuses
        test_statuses = []
        if practice_tests:
            # Import necessary function here
            from app.routes.mastery_routes import check_test_status
            
            for test in practice_tests:
                test_id = test.get("practice_test_id")
                # Use section_title from the test as the topic_id for checking status
                section_title = test.get("section_title") 
                
                if test_id and section_title:
                    try:
                        status = check_test_status(user_id, study_guide_id, section_title, test_id)
                        # Ensure status is a dictionary before accessing keys
                        if isinstance(status, dict):
                            test_statuses.append({
                                "test_id": test_id,
                                "topic_title": section_title, # Keep field name consistent with slides
                                "is_unlocked": status.get("is_unlocked", False),
                                "prerequisites": status.get("prerequisites", [])
                            })
                        else:
                            logger.error(f"Unexpected status type for test '{test_id}': {type(status)}")
                            test_statuses.append({
                                "test_id": test_id,
                                "topic_title": section_title,
                                "is_unlocked": False, 
                                "error": "Invalid status format received"
                            })
                    except Exception as e:
                        logger.error(f"Error checking test status for '{test_id}': {str(e)}")
                        test_statuses.append({
                            "test_id": test_id,
                            "topic_title": section_title,
                            "is_unlocked": False, # Default to locked on error
                            "error": str(e)
                        })
        
        # Calculate progress
        progress = 0
        if practice_tests:
            total_tests = len(practice_tests)
            completed_count = len(completed_test_ids)
            progress = (completed_count / total_tests * 100) if total_tests > 0 else 0
        
        elapsed_time = time.time() - start_time
        logger.info(f"Consolidated guide data retrieval completed in {elapsed_time:.2f} seconds")
        
        # Return consolidated response
        return {
            "guide": study_guide,
            "practice_tests": practice_tests,
            "completed_tests": completed_tests,
            "guide_analytics": guide_analytics,
            "progress": progress,
            "section_statuses": section_statuses,  # Add section statuses
            "test_statuses": test_statuses      # Add test statuses
        }
        
    except Exception as e:
        logger.error(f"Error retrieving consolidated guide data: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error retrieving consolidated guide data: {str(e)}")

@router.get("/quiz-with-guide/{test_id}/{guide_id}/{user_id}")
async def get_quiz_with_guide(test_id: str, guide_id: str, user_id: str):
    """
    Retrieve all data needed for the quiz page in one request.
    
    This consolidated endpoint combines:
    1. Quiz/test data
    2. Slides guide data for the relevant guide
    3. Any previous attempt data if applicable
    
    Returns everything in one response, reducing multiple API calls to a single call.
    
    Args:
        test_id: The ID of the practice test/quiz
        guide_id: The ID of the slides guide
        user_id: The ID of the user taking the quiz
        
    Returns:
        A consolidated response with all required data
    """
    try:
        logger.info(f"Retrieving consolidated quiz data for test_id {test_id}, guide_id {guide_id}")
        start_time = time.time()
        
        # 1. Get the practice test data
        practice_test = db.practice_tests.find_one(
            {"practice_test_id": test_id}, 
            {"_id": 0}
        )
        
        # If not found in practice_tests, check adaptive_tests
        if not practice_test:
            logger.info(f"Test {test_id} not found in practice_tests. Checking adaptive_tests.")
            practice_test = db.adaptive_tests.find_one(
                {"practice_test_id": test_id}, 
                {"_id": 0}
            )

        if not practice_test:
            logger.error(f"Test {test_id} not found in either practice_tests or adaptive_tests.")
            raise HTTPException(status_code=404, detail=f"Practice test with ID '{test_id}' not found")
        
        # 2. Get the slides guide data
        guide = get_slides_study_guide(guide_id)
        if not guide:
            raise HTTPException(status_code=404, detail=f"Slides study guide with ID '{guide_id}' not found")
        
        # 3. Get previous attempts if any
        previous_attempts = []
        if user_id:
            test_submissions = list(db.test_submissions.find({
                "user_id": user_id,
                "test_id": test_id
            }).sort("submitted_at", -1))  # Most recent first
            
            previous_attempts = [
                {
                    "submission_id": str(submission.get("_id")),
                    "score": submission.get("score"),
                    "accuracy": submission.get("accuracy"),
                    "attempt_number": submission.get("attempt_number", 1),
                    "submitted_at": submission.get("submitted_at").isoformat() if isinstance(submission.get("submitted_at"), datetime) else submission.get("submitted_at")
                }
                for submission in test_submissions
            ]
        
        elapsed_time = time.time() - start_time
        logger.info(f"Consolidated quiz data retrieval completed in {elapsed_time:.2f} seconds")
        
        # Return consolidated response
        return {
            "quiz": practice_test,
            "guide": guide,
            "previous_attempts": previous_attempts
        }
        
    except Exception as e:
        logger.error(f"Error retrieving consolidated quiz data: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error retrieving consolidated quiz data: {str(e)}")

@router.get("/quiz-results-with-data/{test_id}/{user_id}/{submission_id}")
async def get_quiz_results_with_data(test_id: str, user_id: str, submission_id: str):
    """
    Retrieve all data needed for the quiz results page in one request.
    
    This consolidated endpoint combines:
    1. Test submission results
    2. Mastery thresholds
    3. Retry eligibility data
    4. Topic mastery status
    5. Remediation status
    
    Returns everything in one response, reducing multiple API calls to a single call.
    """
    try:
        logger.info(f"Retrieving consolidated quiz results data for test {test_id}, user {user_id}, submission {submission_id}")
        start_time = time.time()
        
        # 1. Get test results
        submission = db.test_submissions.find_one({
            "test_id": test_id, 
            "_id": ObjectId(submission_id) if ObjectId.is_valid(submission_id) else submission_id
        })
        
        if not submission:
            logger.warning(f"Test submission not found: {submission_id}")
            raise HTTPException(status_code=404, detail="Test submission not found")
            
        # Convert ObjectId to string for JSON serialization
        if "_id" in submission:
            submission["_id"] = str(submission["_id"])
        
        # 2. Get mastery thresholds from existing function
        from app.routes.mastery_routes import get_mastery_thresholds
        thresholds = get_mastery_thresholds()
        
        # 3. Determine retry eligibility
        attempt_number = submission.get("attempt_number", 1)
        mastered = submission.get("mastered", False)
        remediation_viewed = submission.get("remediation_viewed", False)
        
        # Check if this test has an attempts array
        attempts = submission.get("attempts", [])
        if attempts:
            # Use the length of the attempts array as attempt_number if available
            attempt_number = len(attempts)
            # Get mastery from the latest attempt
            if attempt_number > 0:
                mastered = attempts[-1].get("mastered", mastered)
        
        # Determine retry eligibility based on attempts and mastery
        can_retry = True
        needs_remediation = False
        attempts_remaining = max(0, 3 - attempt_number)
        
        if attempt_number >= 3 and not mastered:
            needs_remediation = True
            can_retry = remediation_viewed  # Can only retry after viewing remediation
        elif mastered:
            # Mastery achieved, can still retry if desired
            needs_remediation = False
        
        # 4. Get the test's topic and study guide
        study_guide_id = submission.get("study_guide_id")
        topic_id = submission.get("section_title")
        
        # 5. Get topic mastery status if available
        topic_mastery = None
        if user_id and study_guide_id and topic_id:
            try:
                from app.routes.mastery_routes import check_topic_status
                topic_mastery = check_topic_status(user_id, study_guide_id, topic_id)
            except Exception as e:
                logger.error(f"Error fetching topic mastery: {str(e)}")
        
        # 6. Check for existing remediation content
        remediation_content = None
        if submission.get("remediation_id"):
            try:
                remediation = db.remediations.find_one({"_id": ObjectId(submission.get("remediation_id"))})
                if remediation:
                    remediation["_id"] = str(remediation["_id"])
                    remediation_content = remediation
            except Exception as e:
                logger.error(f"Error fetching remediation content: {str(e)}")
        
        # Build the consolidated response
        consolidated_response = {
            "submission": submission,
            "mastery_threshold": thresholds.get("accuracy_threshold", 80),
            "can_retry": can_retry,
            "needs_remediation": needs_remediation,
            "attempts_remaining": attempts_remaining,
            "topic_mastery": topic_mastery,
            "remediation_viewed": remediation_viewed,
            "remediation_content": remediation_content,
            "attempt_number": attempt_number,
            "mastered": mastered
        }
        
        elapsed_time = time.time() - start_time
        logger.info(f"Consolidated quiz results data retrieval completed in {elapsed_time:.2f} seconds")
        
        return consolidated_response
        
    except Exception as e:
        logger.error(f"Error retrieving quiz results data: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error retrieving quiz results data: {str(e)}")

@router.get("/quiz-with-guide-data/{test_id}/{title}")
async def get_quiz_with_guide_data(test_id: str, title: str):
    """
    Retrieve all data needed for the quiz page in one request.
    
    This consolidated endpoint combines:
    1. Quiz/test data with questions
    2. Study guide data relevant to the quiz
    
    Returns everything in one response, reducing multiple API calls to a single call.
    """
    try:
        logger.info(f"Retrieving consolidated quiz data for test {test_id}, guide {title}")
        start_time = time.time()
        
        # 1. Get the practice test data
        practice_test = db.practice_tests.find_one(
            {"practice_test_id": test_id}, 
            {"_id": 0}
        )
        
        # If not found in practice_tests, check adaptive_tests
        if not practice_test:
            logger.info(f"Test {test_id} not found in practice_tests. Checking adaptive_tests.")
            practice_test = db.adaptive_tests.find_one(
                {"practice_test_id": test_id}, 
                {"_id": 0}
            )

        if not practice_test:
            logger.error(f"Test {test_id} not found in either practice_tests or adaptive_tests.")
            raise HTTPException(status_code=404, detail=f"Practice test with ID '{test_id}' not found")
        
        # 2. Get the study guide data
        # Handle multiple levels of URL encoding by repeatedly decoding until no more changes
        decoded_title = title
        prev_title = ""
        while decoded_title != prev_title:
            prev_title = decoded_title
            decoded_title = unquote(decoded_title.replace('+', ' '))
        
        study_guide_title = decoded_title
        logger.info(f"Looking for study guide with title: '{study_guide_title}'")
        
        # Try exact match first
        study_guide = db.study_guides.find_one({"title": study_guide_title})
        
        # If not found, try case-insensitive search
        if not study_guide:
            logger.info(f"Exact match not found, trying case-insensitive search")
            study_guides = list(db.study_guides.find({"title": {"$regex": f"^{study_guide_title}$", "$options": "i"}}))
            if study_guides:
                study_guide = study_guides[0]
        
        # If still not found, try search by practice test section
        if not study_guide and practice_test and "section_title" in practice_test:
            section_title = practice_test["section_title"]
            logger.info(f"Trying to find study guide by section title: {section_title}")
            
            # Find study guides that contain this section
            study_guides_with_section = list(db.study_guides.find(
                {"chapters.sections.title": section_title}
            ))
            
            if study_guides_with_section:
                study_guide = study_guides_with_section[0]
                logger.info(f"Found study guide by section match: {study_guide.get('title')}")
        
        if not study_guide:
            raise HTTPException(status_code=404, detail=f"Study guide with title '{study_guide_title}' not found")
        
        # Convert ObjectId to string
        study_guide["_id"] = str(study_guide["_id"])
        
        # 3. Extract only the relevant sections from the study guide
        # This reduces the payload size by only including the section for this quiz
        section_title = practice_test.get("section_title", "")
        relevant_chapters = []
        
        for chapter in study_guide.get("chapters", []):
            relevant_sections = []
            for section in chapter.get("sections", []):
                if section.get("title") == section_title:
                    relevant_sections.append(section)
            
            if relevant_sections:
                chapter_copy = chapter.copy()
                chapter_copy["sections"] = relevant_sections
                relevant_chapters.append(chapter_copy)
        
        # Create a lightweight version of the study guide with only relevant data
        lightweight_study_guide = {
            "_id": study_guide["_id"],
            "title": study_guide["title"],
            "study_guide_id": study_guide.get("study_guide_id", study_guide["_id"]),
            "chapters": relevant_chapters
        }
        
        # Build the consolidated response
        consolidated_response = {
            "quiz": practice_test,
            "study_guide": lightweight_study_guide
        }
        
        elapsed_time = time.time() - start_time
        logger.info(f"Consolidated quiz data retrieval completed in {elapsed_time:.2f} seconds")
        
        return consolidated_response
        
    except Exception as e:
        logger.error(f"Error retrieving consolidated quiz data: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error retrieving consolidated quiz data: {str(e)}")

@router.post("/generate-single-practice")
async def generate_single_practice_test_endpoint(request: GenerateSinglePracticeTestRequest):
    """
    Generate a practice test for a specific section of a study guide.
    """
    logger.info(f"Received request to generate single practice test: {request}")
    
    result = generate_single_practice_test(
        study_guide_id=request.study_guide_id,
        chapter_title=request.chapter_title,
        section_title=request.section_title
    )

    if not result:
        logger.error("Service function returned None, indicating an unexpected error.")
        raise HTTPException(status_code=500, detail="Failed to generate practice test due to an internal error.")

    # Check if the service function returned an error message
    if "error" in result:
        error_message = result["error"]
        status_code = 500 # Default to internal server error
        if "not found" in error_message.lower():
            status_code = 404
        elif "invalid study guide id" in error_message.lower():
             status_code = 400 # Bad request
        elif "no quizzes found" in error_message.lower():
            status_code = 404 # Treat as not found
        
        logger.error(f"Error generating single practice test: {error_message}")
        raise HTTPException(status_code=status_code, detail=error_message)

    # Check if the test already existed
    if "message" in result and result["message"] == "Practice test already exists":
        logger.info(f"Practice test already existed for section '{request.section_title}'")
        # Return the existing test data along with the message
        return result # Contains message and existing_test

    # If successful generation
    logger.info(f"Successfully generated single practice test: {result.get('practice_test_id')}")
    return {"message": "Practice test generated successfully", "practice_test": result}