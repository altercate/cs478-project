from fastapi import APIRouter, HTTPException
from app.schemas.rag_schema import (
    HintRequest,
    AnswerChatRequest,
    ChatHistoryRequest,
    FetchHintRequest,
    StudyGuideContext
)

from app.services.rag_service import (
    generate_hint, 
    generate_answer_with_history, 
    get_chat_history, 
    save_chat_history,
    get_hint,
    get_study_guide_context,
    get_context_from_study_guide,
    count_tokens
)
from app.database.connection import db
import traceback
import langdetect
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, timezone

router = APIRouter()

# Constants for limiting
MAX_TOKEN_LENGTH = 300
MAX_QUESTIONS_PER_SESSION = 3

class LanguageDetectionRequest(BaseModel):
    text: str
    force_language: Optional[str] = None

# Update the AnswerChatRequest schema to include max_tokens
class AnswerChatRequest(BaseModel):
    user_id: str
    test_id: str
    question_id: str
    user_message: str
    study_guide_id: Optional[str] = None
    max_tokens: Optional[int] = MAX_TOKEN_LENGTH  # Default to 300 tokens
    original_question: Optional[str] = None  # Original test question
    student_answer: Optional[str] = None  # Student's answer (A, B, C, D)
    is_correct: Optional[bool] = None  # Whether student's answer was correct

@router.post("/detect-language")
async def detect_language(request: LanguageDetectionRequest):
    """Test endpoint to verify language detection functionality"""
    try:
        if not request.text:
            return {"error": "Text is required", "detected_language": None}
        
        text = request.text.strip()
        
        # If text is too short, return an error
        if len(text) < 10:
            return {"error": "Text is too short for reliable detection", "detected_language": None}
            
        # Use the forced language if provided (useful for testing)
        if request.force_language:
            print(f"✅ Using forced language: {request.force_language}")
            return {
                "detected_language": request.force_language,
                "text": text,
                "forced": True
            }
            
        # Detect language
        try:
            detected_language = langdetect.detect(text)
            print(f"✅ Detected language: {detected_language}")
            return {
                "detected_language": detected_language,
                "text": text,
                "forced": False
            }
        except Exception as e:
            print(f"❌ Language detection failed: {e}")
            return {"error": f"Language detection failed: {str(e)}", "detected_language": None}
            
    except Exception as e:
        print(f"❌ Error in detect_language: {e}")
        traceback.print_exc()
        return {"error": str(e), "detected_language": None}

@router.post("/fetch-hint")
async def api_fetch_hint(request: FetchHintRequest):
    try:
        hint_record = db.hints.find_one({
            "test_id": request.test_id,
            "question_id": request.question_id
        })
        
        if hint_record:
            # Initialize variables with defaults
            study_guide_page = None
            colivara_source_page = None
            
            # Include source context if available
            source_context = hint_record.get("source_context", {})
            if source_context:
                colivara_source_page = source_context.get("colivara_source_page")
                study_guide_page = source_context.get("source_page")
                
                # If we need to rewrite the hint to use the study guide page instead of Colivara page
                hint_text = hint_record["hint"]
                
                # Enforce token limit on hint
                if count_tokens(hint_text) > MAX_TOKEN_LENGTH:
                    hint_text = truncate_to_token_limit(hint_text, MAX_TOKEN_LENGTH)
                
                if colivara_source_page and study_guide_page and hint_text.startswith(f"Based on page {colivara_source_page}"):
                    # Replace the Colivara page with the study guide page in the hint text
                    hint_text = hint_text.replace(f"Based on page {colivara_source_page}", f"Based on page {study_guide_page}")
                    print(f"✅ Adjusted hint to use study guide page {study_guide_page} instead of Colivara page {colivara_source_page}")
                
                return {
                    "hint": hint_text, 
                    "status": "success", 
                    "found": True,
                    "source_context": source_context,
                    "colivara_source_page": colivara_source_page,
                    "study_guide_page": study_guide_page
                }
            else:
                # No source context
                hint_text = hint_record["hint"]
                
                # Enforce token limit
                if count_tokens(hint_text) > MAX_TOKEN_LENGTH:
                    hint_text = truncate_to_token_limit(hint_text, MAX_TOKEN_LENGTH)
                
                return {
                    "hint": hint_text, 
                    "status": "success", 
                    "found": True
                }
        else:
            # Return a successful response but indicate no hint was found
            # This is more graceful than throwing a 404 error
            return {
                "status": "success", 
                "found": False, 
                "message": "No hint found yet, but we'll create one for you!"
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Helper function to truncate text to token limit
def truncate_to_token_limit(text, max_tokens):
    """Truncate text to be within token limit, trying to preserve meaning."""
    if count_tokens(text) <= max_tokens:
        return text
        
    # Simple truncation - this could be improved with a smarter algorithm
    # that preserves sentence boundaries
    token_ratio = max_tokens / count_tokens(text)
    char_limit = int(len(text) * token_ratio) - 20  # Leave some margin
    
    truncated = text[:char_limit].rsplit('.', 1)[0] + "..."
    print(f"Truncated response from {count_tokens(text)} to {count_tokens(truncated)} tokens")
    return truncated

# Generate one-time hint
@router.post("/generate-hint")
async def api_generate_hint(request: HintRequest):
    try:
        # First, check if a hint was already generated but the response failed to reach the client
        hint_record = db.hints.find_one({
            "test_id": request.test_id,
            "question_id": request.question_id
        })
        
        if hint_record:
            print(f"✅ Found previously generated hint, returning it instead of regenerating")
            # Initialize variables with defaults
            study_guide_page = None
            colivara_source_page = None
            
            # Include source context if available
            source_context = hint_record.get("source_context", {})
            
            # Check if we have source pages
            if source_context:
                colivara_source_page = source_context.get("colivara_source_page")
                study_guide_page = source_context.get("source_page")
                
                # If we need to rewrite the hint to use the study guide page instead of Colivara page
                hint_text = hint_record["hint"]
                
                # Enforce token limit
                if count_tokens(hint_text) > MAX_TOKEN_LENGTH:
                    hint_text = truncate_to_token_limit(hint_text, MAX_TOKEN_LENGTH)
                
                if colivara_source_page and study_guide_page and hint_text.startswith(f"Based on page {colivara_source_page}"):
                    # Replace the Colivara page with the study guide page in the hint text
                    hint_text = hint_text.replace(f"Based on page {colivara_source_page}", f"Based on page {study_guide_page}")
                    print(f"✅ Adjusted hint to use study guide page {study_guide_page} instead of Colivara page {colivara_source_page}")
                
                # Make sure the citation is in English
                if study_guide_page and "Dựa trên trang" in hint_text:
                    hint_text = hint_text.replace(f"Dựa trên trang {study_guide_page}", f"Based on page {study_guide_page}")
                    print(f"✅ Converted Vietnamese citation to English for consistency")
                
                return {
                    "hint": hint_text, 
                    "status": "success", 
                    "from_cache": True,
                    "source_context": source_context,
                    "colivara_source_page": colivara_source_page,
                    "study_guide_page": study_guide_page
                }
            else:
                # No source context
                hint_text = hint_record["hint"]
                
                # Enforce token limit
                if count_tokens(hint_text) > MAX_TOKEN_LENGTH:
                    hint_text = truncate_to_token_limit(hint_text, MAX_TOKEN_LENGTH)
                    
                return {
                    "hint": hint_text, 
                    "status": "success", 
                    "from_cache": True
                }
            
        # If no existing hint, generate a new one
        print(f"Generating hint for test: {request.test_id}, question: {request.question_id}, text: {request.question_text}")
        
        # Retrieve the practice test to get more info about the question
        test = db.practice_tests.find_one({"practice_test_id": request.test_id})
        if test:
            print(f"✅ Found test with ID {request.test_id}, study guide ID: {test.get('study_guide_id')}")
            
            # Try to get the full question if not provided
            if not request.question_text and test.get("questions"):
                # If question_id is a string index, use it directly
                try:
                    idx = int(request.question_id)
                    if idx < len(test["questions"]):
                        print(f"✅ Found question at index {idx}")
                        question = test["questions"][idx]
                        request.question_text = question.get("question")
                        print(f"✅ Using question text: {request.question_text}")
                except ValueError:
                    # Not a numeric index, check if it's a string format like "sa_0"
                    if request.question_id.startswith("sa_"):
                        try:
                            idx = int(request.question_id.split("_")[1])
                            if test.get("short_answer") and idx < len(test["short_answer"]):
                                question = test["short_answer"][idx]
                                request.question_text = question.get("question")
                                print(f"✅ Using short answer question text: {request.question_text}")
                        except (ValueError, IndexError):
                            pass
        
        # Get study guide context first
        study_guide_context = get_study_guide_context(request.test_id, request.question_id, request.question_text)
        
        if study_guide_context:
            print(f"✅ Found study guide context with source page: {study_guide_context.source_page}")
        else:
            print(f"❌ No study guide context found for question {request.question_id}")
        
        # Generate hint using context with token limit
        hint = generate_hint(
            request.user_id, 
            request.test_id, 
            request.question_id, 
            request.question_text,
            request.study_guide_id,
            max_tokens=MAX_TOKEN_LENGTH
        )
        
        # Retrieve the newly created hint to get the source context information
        new_hint_record = db.hints.find_one({
            "test_id": request.test_id,
            "question_id": request.question_id
        })
        
        # Initialize variables
        source_context = new_hint_record.get("source_context", {}) if new_hint_record else {}
        colivara_source_page = None
        study_guide_page = None
        
        if source_context:
            colivara_source_page = source_context.get("colivara_source_page")
            study_guide_page = source_context.get("source_page")
            print(f"✅ Source context found - study guide page: {study_guide_page}, colivara page: {colivara_source_page}")
        
        # Build response with source context
        response = {
            "hint": hint, 
            "status": "success", 
            "from_cache": False
        }
        
        # Add source context information if available
        if source_context:
            response["source_context"] = source_context
            
        # Add page information directly if available
        if colivara_source_page:
            response["colivara_source_page"] = colivara_source_page
        
        if study_guide_page:
            response["study_guide_page"] = study_guide_page
            
        return response
    except Exception as e:
        print(f"❌ Full exception in generate-hint: {e}")
        traceback.print_exc()
        # Check if hint was generated and saved despite the error
        try:
            hint_record = db.hints.find_one({
                "test_id": request.test_id,
                "question_id": request.question_id
            })
            
            if hint_record:
                print("✅ Found hint despite error, returning it")
                # Include source context if available
                source_context = hint_record.get("source_context", {})
                colivara_source_page = None
                study_guide_page = None
                
                if source_context:
                    colivara_source_page = source_context.get("colivara_source_page")
                    study_guide_page = source_context.get("source_page")
                
                hint_text = hint_record["hint"]
                
                # Enforce token limit
                if count_tokens(hint_text) > MAX_TOKEN_LENGTH:
                    hint_text = truncate_to_token_limit(hint_text, MAX_TOKEN_LENGTH)
                
                # Make sure the citation is in English
                if source_context and study_guide_page and "Dựa trên trang" in hint_text:
                    hint_text = hint_text.replace(f"Dựa trên trang {study_guide_page}", f"Based on page {study_guide_page}")
                    print(f"✅ Converted Vietnamese citation to English for consistency (error recovery)")
                
                return {
                    "hint": hint_text, 
                    "status": "recovered", 
                    "from_cache": True,
                    "source_context": source_context,
                    "colivara_source_page": colivara_source_page,
                    "study_guide_page": study_guide_page
                }
        except Exception:
            pass  # If this also fails, continue to the error response
            
        raise HTTPException(status_code=500, detail=str(e))

# Chat with AI for answer support (after submission)
@router.post("/answer-chat")
async def api_answer_chat(request: AnswerChatRequest):
    try:
        # DETAILED DEBUG: Detailed logging of all request parameters
        print(f"================================")
        print(f"[API DETAILED] Received /answer-chat request with parameters:")
        print(f"[API DETAILED] user_id: {request.user_id}")
        print(f"[API DETAILED] test_id: {request.test_id}")
        print(f"[API DETAILED] question_id: {request.question_id}")
        print(f"[API DETAILED] user_message: '{request.user_message}'")
        print(f"[API DETAILED] original_question type: {type(request.original_question).__name__}")
        print(f"[API DETAILED] original_question value: '{request.original_question}'")
        print(f"[API DETAILED] student_answer type: {type(request.student_answer).__name__}")
        print(f"[API DETAILED] student_answer value: '{request.student_answer}'")
        print(f"[API DETAILED] is_correct type: {type(request.is_correct).__name__}")
        print(f"[API DETAILED] is_correct value: {request.is_correct}")
        print(f"================================")
        
        # DEBUG: Log the actual values being received
        print(f"[API DEBUG] Received request parameters:")
        print(f"[API DEBUG] user_message: {request.user_message[:50]}...")
        print(f"[API DEBUG] original_question: {request.original_question[:50] if request.original_question else None}...")
        print(f"[API DEBUG] student_answer: {request.student_answer}")
        print(f"[API DEBUG] is_correct: {request.is_correct}")
        
        # Get chat history first
        history = get_chat_history(request.user_id, request.test_id, request.question_id)
        
        # Special case for test question - Broader pattern matching
        if (request.user_message and 
            request.student_answer and 
            request.is_correct is not None):
            
            lower_message = request.user_message.lower()
            
            # Check for test-related questions
            test_patterns = [
                ("what was", "answer"),
                ("what was", "incorrect"),
                ("which answer", ""),
                ("my answer", ""),
                ("answer i gave", ""),
                ("answer i choose", ""),
                ("answer i chose", ""),
                ("my incorrect", ""),
                ("my wrong", "")
            ]
            
            is_test_question = False
            for prefix, suffix in test_patterns:
                if prefix in lower_message and (not suffix or suffix in lower_message):
                    is_test_question = True
                    print(f"[API DEBUG] Matched test pattern: {prefix}, {suffix}")
                    break
                    
            if "what was the incorrect answer that i gave" in lower_message:
                is_test_question = True
                print(f"[API DEBUG] Matched exact test case")
            
            # Use the enhanced AI processing for all questions, but note that it's a test question
            if is_test_question:
                print(f"[API DEBUG] Detected test question - using enhanced AI context")
                # The enhanced system prompt and context in generate_answer_with_history will handle this properly
                # We'll just flag it so we can identify it in the response
                is_direct_test_question = True
            else:
                is_direct_test_question = False
        
        # Check user's question count for this session
        user_questions = [msg for msg in history if msg["role"] == "user"]
        
        # Count existing user questions
        if len(user_questions) >= MAX_QUESTIONS_PER_SESSION:
            return {
                "error": "Question limit reached",
                "answer": "You've reached the maximum number of questions for this session.",
                "chat_history": history
            }
            
        # Check if user message exceeds token limit
        if count_tokens(request.user_message) > MAX_TOKEN_LENGTH:
            return {
                "error": "Message too long",
                "answer": f"Your message exceeds the {MAX_TOKEN_LENGTH} token limit. Please send a shorter message.",
                "chat_history": history
            }
        
        # Get existing chat history to check for duplicates
        is_duplicate_request = False
        if history and len(history) >= 2:
            # Find the last user message and timestamp
            last_user_idx = -1
            for i in range(len(history) - 1, -1, -1):
                if history[i]["role"] == "user":
                    last_user_idx = i
                    break
                    
            if last_user_idx != -1:
                # Check if identical message content
                last_message = history[last_user_idx]["content"]
                if last_message.lower().strip() == request.user_message.lower().strip():
                    # Get updated_at timestamp from collection to check for recency
                    chat_record = db.question_chat_histories.find_one({
                        "user_id": request.user_id,
                        "test_id": request.test_id,
                        "question_id": request.question_id
                    })
                    
                    if chat_record and "updated_at" in chat_record:
                        updated_at = chat_record["updated_at"]
                        if isinstance(updated_at, str):
                            try:
                                # Parse ISO format timestamp
                                from datetime import datetime, timezone, timedelta
                                updated_time = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
                                now = datetime.now(timezone.utc)
                                time_diff = (now - updated_time).total_seconds()
                                
                                # If last identical request was within 3 seconds, treat as duplicate
                                if time_diff < 3:
                                    is_duplicate_request = True
                                    print(f"⚠️ Detected duplicate API request within {time_diff:.2f} seconds: '{request.user_message}'")
                            except Exception as e:
                                print(f"❌ Error parsing timestamp: {e}")
        
        # Rate limiting - check when the last message was sent
        if not is_duplicate_request and len(user_questions) > 0:
            chat_record = db.question_chat_histories.find_one({
                "user_id": request.user_id,
                "test_id": request.test_id,
                "question_id": request.question_id
            })
            
            if chat_record and "updated_at" in chat_record:
                updated_at = chat_record["updated_at"]
                if isinstance(updated_at, str):
                    try:
                        updated_time = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
                        now = datetime.now(timezone.utc)
                        time_diff = (now - updated_time).total_seconds()
                        
                        # If less than 3 seconds since last message, enforce cooldown
                        if time_diff < 3:
                            return {
                                "error": "Cooldown active",
                                "answer": f"Please wait {3 - int(time_diff)} seconds before sending another message.",
                                "chat_history": history,
                                "cooldown": True,
                                "cooldown_remaining": 3 - int(time_diff)
                            }
                    except Exception as e:
                        print(f"❌ Error checking cooldown: {e}")
        
        # If this is a duplicate request, just return the existing response
        if is_duplicate_request:
            # Get the most recent assistant response
            last_assistant_message = None
            for msg in reversed(history):
                if msg["role"] == "assistant":
                    last_assistant_message = msg["content"]
                    break
                    
            if last_assistant_message:
                # Get study guide context first
                study_guide_context = get_study_guide_context(request.test_id, request.question_id, request.user_message)
                
                # Enforce token limit on response
                if count_tokens(last_assistant_message) > request.max_tokens:
                    last_assistant_message = truncate_to_token_limit(last_assistant_message, request.max_tokens)
                
                # Build response with existing data
                response = {
                    "answer": last_assistant_message, 
                    "chat_history": history,
                    "from_cache": True,
                    "duplicate_request": True
                }
                
                # Add original question details if available
                if request.original_question:
                    response["original_question"] = request.original_question
                if request.student_answer:
                    response["student_answer"] = request.student_answer
                if request.is_correct is not None:
                    response["is_correct"] = request.is_correct
                
                # Add source context if available
                if study_guide_context:
                    study_guide_page = study_guide_context.source_page
                    response["source_context"] = {
                        "topic": study_guide_context.topic,
                        "key_points": study_guide_context.key_points,
                        "source_page": study_guide_page
                    }
                    response["study_guide_page"] = study_guide_page
                
                return response
        
        # Get study guide context for a fresh request
        study_guide_context = get_study_guide_context(request.test_id, request.question_id, request.user_message)
        
        # Generate answer with history and respect token limit
        answer, colivara_source_page = generate_answer_with_history(
            request.user_id, 
            request.test_id, 
            request.question_id, 
            request.user_message,
            request.study_guide_id,
            max_tokens=request.max_tokens,
            original_question=request.original_question,
            student_answer=request.student_answer,
            is_correct=request.is_correct
        )
        
        # Get updated history after processing
        updated_history = get_chat_history(request.user_id, request.test_id, request.question_id)
        
        # Build response
        response = {"answer": answer, "chat_history": updated_history}
        
        # Add the original question, student answer, and correctness if available
        if request.original_question:
            response["original_question"] = request.original_question
        if request.student_answer:
            response["student_answer"] = request.student_answer
        if request.is_correct is not None:
            response["is_correct"] = request.is_correct
        
        # Add the direct test question flag if it was set
        if 'is_direct_test_question' in locals() and is_direct_test_question:
            response["direct_test_question"] = True
        
        # Add source context information if available
        study_guide_page = None
        
        if study_guide_context:
            # Get the study guide page directly from the context
            study_guide_page = study_guide_context.source_page
            
            response["source_context"] = {
                "topic": study_guide_context.topic,
                "key_points": study_guide_context.key_points,
                "source_page": study_guide_page,
                "colivara_source_page": colivara_source_page
            }
        elif colivara_source_page:
            # If we only have a Colivara page, use that for the source page
            study_guide_page = colivara_source_page
            response["source_context"] = {
                "source_page": study_guide_page,
                "colivara_source_page": colivara_source_page
            }
            
        # Add page information directly to the response for easier access
        if study_guide_page:
            response["study_guide_page"] = study_guide_page
        if colivara_source_page:
            response["colivara_source_page"] = colivara_source_page
            
        return response
    except Exception as e:
        print(f"❌ Error in answer_chat: {str(e)}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/chat-history")
async def api_chat_history(request: ChatHistoryRequest):
    try:
        history = get_chat_history(request.user_id, request.test_id, request.question_id)
        
        # Get count of user questions
        user_questions = [msg for msg in history if msg["role"] == "user"]
        remaining_questions = MAX_QUESTIONS_PER_SESSION - len(user_questions)
        
        return {
            "chat_history": history,
            "remaining_questions": max(0, remaining_questions),
            "total_questions": MAX_QUESTIONS_PER_SESSION
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/study-guide-context/{test_id}/{question_id}")
async def api_study_guide_context(test_id: str, question_id: str, question_text: str = None):
    """Get study guide context for a specific question"""
    try:
        context = get_study_guide_context(test_id, question_id, question_text)
        if context:
            # Get actual page content if available
            if context.document_name and context.source_page:
                colivara_context = get_context_from_study_guide(context)
                has_page_content = any(ctx.get('base64') for ctx in colivara_context)
            else:
                has_page_content = False
                
            return {
                "context": context.dict(),
                "found": True,
                "status": "success",
                "has_page_content": has_page_content
            }
        else:
            return {
                "context": None,
                "found": False,
                "status": "success",
                "message": "No study guide context found for this question"
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))