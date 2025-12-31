from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional, Union
from datetime import datetime
from enum import Enum

class ActivityType(str, Enum):
    HINT_REQUEST = "Hint Request"
    CHAT_MESSAGE = "Chat Message"
    TEST_SUBMISSION = "Test Submission"
    TEST_CREATION = "Test Creation"
    LOGIN = "User Login"
    MASTERY_UPDATE = "Mastery Update"

class LogQueryParams(BaseModel):
    user_id: str
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    activity_types: Optional[List[ActivityType]] = None

class StudyGuideLogQueryParams(BaseModel):
    guide_ids: List[str]
    start_date: Optional[str] = None
    end_date: Optional[str] = None

class ExportFormat(str, Enum):
    CSV = "csv"
    JSON = "json"

class LogExportRequest(BaseModel):
    format: ExportFormat
    user_id: Optional[str] = None
    study_guide_ids: Optional[List[str]] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    activity_types: Optional[List[ActivityType]] = None
    download: bool = True

class StandardizedLogEntry(BaseModel):
    activity_id: str
    activity_type: ActivityType
    user_id: str
    timestamp: str
    test_id: Optional[str] = None
    question_id: Optional[str] = None
    study_guide_id: Optional[str] = None
    study_guide_title: Optional[str] = None
    content_length: Optional[int] = None
    content_preview: Optional[str] = None
    score: Optional[float] = None
    accuracy: Optional[float] = None
    questions_count: Optional[int] = None
    wrong_questions_count: Optional[int] = None
    source_context: Optional[Dict[str, Any]] = None

class UserActivityLogsResponse(BaseModel):
    user_id: str
    total_logs: int
    logs: List[StandardizedLogEntry]

class StudyGuideActivityLogsResponse(BaseModel):
    study_guides: List[str]
    activity_logs: Dict[str, List[StandardizedLogEntry]]

class DailyActivityCount(BaseModel):
    date: str
    count: int

class DailyActivityData(BaseModel):
    hint_requests: List[DailyActivityCount]
    test_submissions: List[DailyActivityCount]

class ActivitySummary(BaseModel):
    hint_requests: int
    chat_messages: int
    test_submissions: int
    average_test_score: float
    average_test_accuracy: float

class UserActivitySummaryResponse(BaseModel):
    user_id: str
    period_days: int
    activity_summary: ActivitySummary

class UserDailyActivityResponse(BaseModel):
    user_id: str
    period_days: int
    daily_activity: DailyActivityData

class PerformanceMetrics(BaseModel):
    total_submissions: int
    unique_users: int
    average_score: float
    average_accuracy: float
    minimum_score: float
    maximum_score: float

class StudyGuidePerformanceResponse(BaseModel):
    study_guide_id: str
    performance_metrics: Optional[PerformanceMetrics] = None
    message: Optional[str] = None

class QuestionDifficultyData(BaseModel):
    question_id: str
    question_text: str
    total_attempts: int
    correct_count: int
    accuracy_rate: float
    difficulty_level: str

class DifficultyDistribution(BaseModel):
    easy_percentage: float
    medium_percentage: float
    hard_percentage: float

class QuestionDifficultySummary(BaseModel):
    total_questions: int
    easy_questions: int
    medium_questions: int
    hard_questions: int
    difficulty_distribution: DifficultyDistribution

class QuestionDifficultyResponse(BaseModel):
    study_guide_id: str
    question_difficulty_summary: Optional[QuestionDifficultySummary] = None
    hardest_questions: Optional[List[QuestionDifficultyData]] = None
    easiest_questions: Optional[List[QuestionDifficultyData]] = None
    all_questions: Optional[List[QuestionDifficultyData]] = None
    message: Optional[str] = None

class AnalyticsDashboardResponse(BaseModel):
    user_id: str
    period_days: int
    timestamp: str
    activity_summary: ActivitySummary
    daily_activity: DailyActivityData

# User Profile Schemas
class TestQuestion(BaseModel):
    question_id: str
    question: str
    user_answer: Optional[str] = None
    user_answer_text: Optional[str] = None
    correct_answer: Optional[str] = None
    ideal_answer: Optional[str] = None
    is_correct: bool
    explanation: Optional[str] = None
    judgment: Optional[int] = None
    feedback: Optional[str] = None
    reference_part: Optional[str] = None
    student_part: Optional[str] = None
    notes: Optional[str] = None
    choices: Optional[Dict[str, str]] = None
    question_type: str
    topic_id: Optional[str] = None
    topic_name: Optional[str] = None
    confidence_level: Optional[float] = None

class WrongQuestion(BaseModel):
    question_id: str
    question: str
    user_choice: Optional[str] = None
    correct_answer: str
    wrong_count: int

class TestSubmission(BaseModel):
    id: str = Field(alias="_id")
    user_id: str
    test_id: str
    study_guide_id: str
    study_guide_title: Optional[str] = None
    questions: List[TestQuestion]
    score: float
    accuracy: float
    total_questions: int
    multiple_choice_count: Optional[int] = None
    short_answer_count: Optional[int] = None
    short_answer_correct: Optional[int] = None
    time_taken: float
    submitted_at: datetime
    status: str
    wrong_questions: Optional[List[WrongQuestion]] = None
    section_title: Optional[str] = None
    chapter_title: Optional[str] = None

class TestAnalytics(BaseModel):
    total_submissions: int
    average_accuracy: float
    average_confidence: Optional[float] = None

class AdaptiveTestQuestion(BaseModel):
    question_id: str
    question: str
    question_type: str
    user_answer: str
    correct_answer: str
    is_correct: bool
    choices: Optional[Dict[str, str]] = None

class AdaptiveTestSubmission(BaseModel):
    id: str = Field(alias="_id")
    user_id: str
    practice_test_id: str
    study_guide_id: str
    chapter_title: Optional[str] = None
    score: float
    accuracy: float
    total_questions: int
    time_taken: float
    questions: List[AdaptiveTestQuestion]
    submission_id: str
    submitted_at: datetime

class UserProfileResponse(BaseModel):
    user_id: str
    email: str
    test_submissions: List[TestSubmission]
    test_analytics: TestAnalytics
    adaptive_tests_submission: List[AdaptiveTestSubmission]
    study_hours: float 

# --- New Schemas for Content Overview --- #

class ContentOverviewStats(BaseModel):
    """Statistics for the learning content overview."""
    total_book_study_guides: int
    total_slides_study_guides: int
    total_unique_practice_tests: int
    total_questions: int
    book_study_guide_titles: List[str]
    slides_study_guide_titles: List[str]
    practice_test_titles: List[str]

class ContentOverviewResponse(BaseModel):
    """Response model for the content overview statistics."""
    message: str
    stats: ContentOverviewStats 

# --- New Schemas for Topic Completion Statistics --- #

class CompletedUser(BaseModel):
    """User who has completed all topics."""
    user_id: str
    email: Optional[str] = None
    username: Optional[str] = None
    name: Optional[str] = None
    completion_date: Optional[datetime] = None
    topics_completed: Optional[int] = None
    completion_percentage: Optional[float] = None

class UserCompletionCount(BaseModel):
    """Count of topics completed by a user."""
    user_id: str
    email: Optional[str] = None
    username: Optional[str] = None
    completed_count: int
    completion_percentage: float

class TopicCompletionStats(BaseModel):
    """Statistics for topic/section completion."""
    total_completed_topics: int
    total_available_topics: int
    completion_rate: float
    completed_topics_by_book: Dict[str, int]
    completed_topics_by_slides: Dict[str, int]
    users_completed_all: List[CompletedUser]
    users_completed_half: List[CompletedUser]
    per_user_completion: List[UserCompletionCount]

class TopicCompletionResponse(BaseModel):
    """Response model for topic completion statistics."""
    message: str
    stats: TopicCompletionStats 