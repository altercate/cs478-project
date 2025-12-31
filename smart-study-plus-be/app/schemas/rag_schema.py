from pydantic import BaseModel
from typing import Optional, List, Dict, Any

class HintRequest(BaseModel):
    user_id: str
    test_id: str
    question_id: str
    question_text: str
    study_guide_id: Optional[str] = None

class AnswerChatRequest(BaseModel):
    user_id: str
    test_id: str
    question_id: str
    user_message: str
    study_guide_id: Optional[str] = None
    max_tokens: Optional[int] = 300  # Default to 300 tokens
    original_question: Optional[str] = None  # Original test question
    student_answer: Optional[str] = None  # Student's answer (A, B, C, D)
    is_correct: Optional[bool] = None  # Whether student's answer was correct

class ChatHistoryRequest(BaseModel):
    user_id: str
    test_id: str
    question_id: str 

class FetchHintRequest(BaseModel):
    user_id: str
    test_id: str
    question_id: str

class StudyGuideContext(BaseModel):
    """
    Context from a study guide for a specific topic or question.
    Includes metadata and content text.
    """
    topic: str
    key_points: Optional[List[str]] = None
    source_page: Optional[int] = None
    document_name: Optional[str] = None
    collection_name: Optional[str] = "ML"  # Default collection
    
    # Content fields - can be provided in different formats
    full_text: Optional[str] = None  # Complete consolidated text
    source_text: Optional[str] = None  # Original text from source
    explanation: Optional[str] = None  # Explanation text
    context: Optional[List[str]] = None  # List of context texts
    
    class Config:
        arbitrary_types_allowed = True
