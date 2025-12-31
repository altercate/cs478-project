from pydantic import BaseModel, Field
from typing import Optional, List, Union, Dict, Any
from datetime import datetime

class StudyGuideRequest(BaseModel):
    file_name: str
    collection_name: str = "study_guides"

class GeneratePracticeTestRequest(BaseModel):
    study_guide_title: str

# --- Add back SlidesGuideRequest --- 
class SlidesGuideRequest(BaseModel):
    guide_id: str
    include_short_answer: bool = True  # Default to including short answer questions

class Answer(BaseModel):
    question_id: str
    question_type: str = "multiple_choice"
    user_answer: Optional[Any] = None
    user_answer_text: Optional[str] = None
    user_choice: Optional[str] = None
    image_data: Optional[str] = None
    notes: Optional[str] = None
    confidence_level: Optional[float] = 0.5
    topic_id: Optional[str] = None
    topic_name: Optional[str] = None

    def get_answer(self) -> Optional[Any]:
        if self.question_type == "multiple_choice":
            return self.user_choice or self.user_answer
        elif self.question_type == "short_answer":
            return self.user_answer_text or self.user_answer
        return self.user_answer

    def get_answer_text(self) -> Optional[str]:
        return self.user_answer_text or self.user_answer

    def __init__(self, **data):
        super().__init__(**data)
        if not self.user_answer and not self.user_choice:
            pass

class ShortAnswer(BaseModel):
    question_id: str
    user_answer_text: Optional[str] = None
    user_answer: Optional[str] = None
    notes: Optional[str] = ""
    question_type: str = "short_answer"
    confidence_level: float = 0.5

    def get_answer_text(self) -> Optional[str]:
        return self.user_answer_text or self.user_answer

    def __init__(self, **data):
        super().__init__(**data)
        if not self.user_answer_text and not self.user_answer:
            pass

class TestSubmissionRequest(BaseModel):
    user_id: str
    test_id: str
    study_guide_id: str
    answers: List[Answer]
    started_at: Optional[str] = None
    confidence_levels: Optional[Dict[str, float]] = None
    section_title: Optional[str] = None
    chapter_title: Optional[str] = None
    is_retry: Optional[bool] = False
    previous_attempt_id: Optional[str] = None
    attempt_number: Optional[int] = None

# --- New Schema for Single Test Generation ---
class GenerateSinglePracticeTestRequest(BaseModel):
    study_guide_id: str # Use ID for better lookup
    chapter_title: str
    section_title: str
