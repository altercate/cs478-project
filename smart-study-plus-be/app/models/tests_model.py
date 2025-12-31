from pydantic import BaseModel
from typing import List, Dict, Optional, Any
from bson import ObjectId
from datetime import datetime

class AnswerModel(BaseModel):
    question_id: str # does not need Optional[str] because it is a reference to a question in the database
    user_answer: str
    is_correct: bool

class AttemptModel(BaseModel):
    attempt_id: str
    attempt_number: int
    score: float
    accuracy: float
    submitted_at: datetime
    questions: List[AnswerModel]
    mastered: bool = False
    remediation_provided: bool = False

class RemediationModel(BaseModel):
    remediation_id: str
    created_at: datetime
    concepts: List[str]
    content: str
    viewed: bool = False
    helpful: Optional[bool] = None

class TestModel(BaseModel):
    test_id: Optional[str]
    user_id: str
    test_type: str # "diagnostic", "mock", "custom"
    answers: List[AnswerModel]
    score: float
    start_time: str
    end_time: str
    feedback_requested: bool = False
    # Fields for attempts tracking
    attempt_number: int = 1
    total_attempts: int = 1
    attempts: List[AttemptModel] = []
    mastered: bool = False
    needs_remediation: bool = False
    remediation_content: List[RemediationModel] = []
    can_retry: bool = True

    class Config:
        from_attributes = True
        json_encoders = {ObjectId: str}