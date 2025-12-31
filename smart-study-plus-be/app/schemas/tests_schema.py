from pydantic import BaseModel, Field
from typing import List, Dict, Optional, Any
from datetime import datetime
import uuid

class PracticeTestResponse(BaseModel):
    test_id: str
    name: str
    questions: List[str]  # List of question IDs
    difficulty: Optional[str] = "medium"
    created_at: datetime

class SubmitAnswer(BaseModel):
    question_id: str
    user_answer: str

class SubmitTest(BaseModel):
    user_id: str
    test_type: str
    questions: List[str]
    answers: List[SubmitAnswer]
    is_retry: Optional[bool] = False
    previous_attempt_id: Optional[str] = None
    attempt_number: Optional[int] = 1

class TestAttemptData(BaseModel):
    """Data for a single test attempt."""
    attempt_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    attempt_number: int = 1
    score: float
    accuracy: float
    submitted_at: datetime = Field(default_factory=lambda: datetime.now())
    time_taken: Optional[float] = None
    mastered: bool = False  # Whether mastery threshold was achieved
    questions: List[Dict[str, Any]] = []

class RemediationData(BaseModel):
    """Data for remediation content provided after failed attempts."""
    remediation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    provided_at: datetime = Field(default_factory=lambda: datetime.now())
    concepts: List[str] = []
    content: str
    viewed: bool = False
    helpful: Optional[bool] = None

class TestResult(BaseModel):
    test_id: str
    score: float
    feedback_requested: bool
    attempt_number: Optional[int] = 1
    mastered: Optional[bool] = False
    needs_remediation: Optional[bool] = False
    attempts_remaining: Optional[int] = 3
    can_retry: Optional[bool] = True
    previous_attempts: Optional[List[str]] = []  # IDs of previous attempt submissions

    class Config:
        orm_mode = True

class TestListResponse(BaseModel):
    test_id: str
    test_name: str
    test_type: str
    question_count: int
    created_at: datetime
    attempt_count: Optional[int] = 0
    last_attempt_at: Optional[datetime] = None
    mastered: Optional[bool] = False
    can_retry: Optional[bool] = True

class QuestionDetail(BaseModel):
    question_id: str
    question_text: str
    options: Dict[str, str]
    correct_answer: Optional[str] = None
    explanation: Optional[str] = None
    section: Optional[str] = None
    reference: Optional[str] = None
    is_ai_generated: Optional[bool] = False
    figure_url: Optional[str] = None

class TestDetailResponse(BaseModel):
    test_id: str
    test_name: str
    test_type: str
    questions: List[QuestionDetail]
    created_at: datetime
    topics: List[str] = []
    attempt_count: Optional[int] = 0
    mastered: Optional[bool] = False
    can_retry: Optional[bool] = True
    needs_remediation: Optional[bool] = False
    current_attempt_number: Optional[int] = 1

    class Config:
        from_attributes = True

class TestRankingResponse(BaseModel):
    test_id: str
    user_rank: int
    total_users: int
    average_score: float
    user_score: float

class UserAnswer(BaseModel):
    question_id: str
    selected_option: str  # A, B, C, or D

class SubmitTestRequest(BaseModel):
    test_id: str
    answers: List[UserAnswer]
    is_retry: Optional[bool] = False
    previous_attempt_id: Optional[str] = None
    attempt_number: Optional[int] = 1

class AnswerBreakdown(BaseModel):
    question_id: str
    selected: str  # Selected option (A, B, C, or D)
    correct: str   # Correct answer (A, B, C, or D)
    is_correct: bool 
    explanation: str

class TestResultResponse(BaseModel):
    test_id: str
    score: float
    accuracy: float
    total_questions: int
    correct_answers: int
    incorrect_answers: int
    completion_time: datetime
    answers_breakdown: List[AnswerBreakdown]
    attempt_number: Optional[int] = 1
    mastered: Optional[bool] = False
    needs_remediation: Optional[bool] = False
    attempts_remaining: Optional[int] = 3
    can_retry: Optional[bool] = True
    
    class Config:
        from_attributes = True

class UserTestResultResponse(BaseModel):
    test_id: str
    test_name: str
    score: float
    accuracy: float
    total_questions: int
    correct_answers: int
    incorrect_answers: int
    completion_time: datetime
    test_type: str
    answers_breakdown: List[AnswerBreakdown]
    attempt_number: Optional[int] = 1
    mastered: Optional[bool] = False
    needs_remediation: Optional[bool] = False
    attempts_remaining: Optional[int] = 3
    can_retry: Optional[bool] = True
    previous_attempts: Optional[List[TestAttemptData]] = []
    remediation_content: Optional[List[RemediationData]] = []

    class Config:
        from_attributes = True

class RetryTestRequest(BaseModel):
    """Request to retry a test."""
    test_id: str
    user_id: str
    previous_attempt_id: Optional[str] = None

class RetryTestResponse(BaseModel):
    """Response to a retry test request."""
    test_id: str
    can_retry: bool
    attempts_remaining: int
    needs_remediation: bool
    message: str
    attempt_number: Optional[int] = None

class RemediationRequest(BaseModel):
    """Request for remedial content."""
    test_id: str
    user_id: str
    previous_attempt_id: Optional[str] = None
    knowledge_gaps: List[str] = []

class RemediationResponse(BaseModel):
    """Response with remedial content."""
    test_id: str
    remediation_content: RemediationData
    can_retry: bool
    attempts_remaining: int
    message: str

class RemédiationStatusUpdate(BaseModel):
    completed: bool = False