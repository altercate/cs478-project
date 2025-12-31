# be/app/schemas/topic_mastery_schemas.py
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any, Set, Union # Use Any for now, refine if needed
from datetime import datetime, timezone # Import datetime and timezone
from bson import ObjectId # <--- Add this import
import uuid

# --- New TestAttempt Schema ---
class TestAttempt(BaseModel):
    """Represents a single attempt at a test."""
    attempt_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    attempt_number: int
    score: float
    accuracy: float
    questions: List[Dict[str, Any]]
    submitted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    time_taken: Optional[float] = None
    mastered: bool = False  # Whether this attempt achieved mastery
    remediation_provided: bool = False  # Whether remediation was provided after this attempt

# --- Remediation Content Schema ---
class RemediationContent(BaseModel):
    """Represents remedial content provided after failed attempts."""
    remediation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    target_concepts: List[str] = []
    content_type: str = "explanation"  # explanation, practice, video, etc.
    content: Optional[str] = None
    viewed_at: Optional[datetime] = None
    helpful: Optional[bool] = None

# --- Submission and Section Details (Bottom-up) ---
class TopicSubmissionQuestion(BaseModel):
    # Define fields based on your actual question data within submissions
    question_id: Optional[str] = None # Assuming question_id might exist
    question: Optional[str] = None
    user_answer: Optional[Any] = None # Can be choice letter or text
    correct_answer: Optional[Any] = None
    is_correct: Optional[bool] = None
    explanation: Optional[str] = None
    notes: Optional[str] = None
    choices: Optional[Dict[str, str]] = None
    question_type: Optional[str] = None
    topic_id: Optional[str] = None
    topic_name: Optional[str] = None
    confidence_level: Optional[float] = None

class TopicSubmission(BaseModel):
    # Use Field alias if MongoDB uses "_id" but Pydantic prefers "id"
    submission_id: str = Field(alias="_id")
    user_id: str
    topic_id: str # Specific topic/section ID this submission relates to
    accuracy_rate: float
    confidence_score: float
    last_interaction: datetime
    mastery_score: float
    question_exposure_count: int
    recency_weight: float
    questions: List[TopicSubmissionQuestion]
    # New fields for Bloom's model
    attempt_number: Optional[int] = 1
    mastered: Optional[bool] = False  # True if accuracy_rate >= 90%
    # New fields for attempts tracking
    attempts: Optional[List[TestAttempt]] = []
    total_attempts: Optional[int] = 1
    remediation_content: Optional[List[RemediationContent]] = []
    needs_remediation: Optional[bool] = False
    # New fields for review recommendation
    review_recommended: Optional[bool] = False  # Indicates if review is recommended
    can_proceed: Optional[bool] = False  # Indicates if user can proceed despite not mastering
    mastered_on_first_attempt: Optional[bool] = False  # Track if mastered on first try

    class Config:
        populate_by_name = True # Allows using alias "_id" for "submission_id"
        json_encoders = {
            ObjectId: str # Ensure ObjectIds are serialized as strings
        }

class TopicSection(BaseModel):
    section_title: str
    submissions: List[TopicSubmission]
    # New fields for Bloom's model
    mastered: Optional[bool] = False
    cumulative_mastery: Optional[float] = 0.0
    is_locked: Optional[bool] = False
    prerequisite_sections: Optional[List[str]] = []

# --- New Chapter Level --- 
class TopicChapter(BaseModel):
    chapter_title: str
    sections: List[TopicSection]
    # New fields for Bloom's model
    mastered: Optional[bool] = False
    cumulative_mastery: Optional[float] = 0.0
    is_locked: Optional[bool] = False
    prerequisites: Optional[List[str]] = []

# --- Top Level Structures --- 
class MasteryStudyGuide(BaseModel):
    study_guide_title: str
    study_guide_id: str
    # Update this to use TopicChapter instead of TopicSection
    chapters: List[TopicChapter]
    # New field for Bloom's model
    guide_type: Optional[str] = "standard"  # "standard" or "slides"

class TopicMasteryDataStructure(BaseModel):
    study_guides: List[MasteryStudyGuide]

# --- API Endpoint Schemas --- 
class TopicMasteryResponse(BaseModel):
    message: str
    # Reference the updated top-level structure
    mastery_data: Optional[TopicMasteryDataStructure] = None

class UpdateTopicMasteryRequest(BaseModel):
    user_id: str
    test_id: str
    study_guide_id: str
    test_submission_id: str
    is_retry: Optional[bool] = False  # Whether this is a retry of an existing test
    previous_attempt_id: Optional[str] = None  # ID of the previous attempt if this is a retry

class GenerateAdaptiveTestRequest(BaseModel):
    user_id: str
    study_guide_id: str
    chapter_title: str

class AdaptiveTestResponse(BaseModel):
    message: str
    # Define a more specific model for practice_test if possible
    practice_test: Optional[Dict[str, Any]] = None

# --- Retry Test Request Schema ---
class RetryTestRequest(BaseModel):
    """Request to retry a test."""
    user_id: str
    test_id: str  # ID of the test to retry
    study_guide_id: str
    topic_id: Optional[str] = None  # Section or topic ID
    previous_attempt_id: Optional[str] = None  # ID of the previous attempt

# --- Remediation Request Schema ---
class RemediationRequest(BaseModel):
    """Request for remedial content."""
    user_id: str
    test_id: str  # ID of the test needing remediation
    study_guide_id: Optional[str] = None
    topic_id: Optional[str] = None  # Section or topic ID
    previous_attempt_id: Optional[str] = None  # ID of the previous attempt/submission
    knowledge_gaps: List[str] = []  # Concepts that need remediation

class RemediationResponse(BaseModel):
    """Response containing remedial content."""
    message: str
    remediation_content: Optional[RemediationContent] = None
    can_retry: bool = True
    attempts_remaining: int = 0

# --- Schemas for Listing Existing Adaptive Tests ---
class ExistingAdaptiveTestInfo(BaseModel):
    practice_test_id: str
    study_guide_id: str
    study_guide_title: Optional[str] = None
    chapter_title: Optional[str] = None
    created_at: Optional[datetime] = None
    test_type: Optional[str] = 'adaptive' # Indicate type

class ListAdaptiveTestsResponse(BaseModel):
    message: str
    adaptive_tests: List[ExistingAdaptiveTestInfo] = []

# --- Schemas for Submitting Adaptive Tests ---

class AdaptiveTestSubmissionQuestion(BaseModel):
    """Represents a single question's result within an adaptive test submission."""
    question_id: Optional[str] = None
    question: str
    question_type: str # 'multiple_choice' or 'short_answer'
    user_answer: Any # Could be string (choice letter) or list of strings/text
    correct_answer: Any
    is_correct: bool
    choices: Optional[Dict[str, str]] = None # For MC questions
    # Add any other relevant fields like topic, explanation if needed

class AdaptiveTestSubmissionRequest(BaseModel):
    """Request body for submitting an adaptive test."""
    user_id: str
    practice_test_id: str # The ID of the adaptive test being submitted
    study_guide_id: str
    chapter_title: str
    score: int
    accuracy: float # Percentage 0-100
    total_questions: int
    time_taken: int # Seconds
    questions: List[AdaptiveTestSubmissionQuestion] # Detailed results per question
    is_retry: Optional[bool] = False  # Whether this is a retry
    previous_attempt_id: Optional[str] = None  # Previous attempt ID if this is a retry

class AdaptiveTestSubmissionData(AdaptiveTestSubmissionRequest):
    """Data structure stored in the 'adaptive_tests_submissions' collection."""
    # Inherits fields from the request
    submission_id: str = Field(default_factory=lambda: str(ObjectId()))
    submitted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    attempt_number: int = 1
    mastered: bool = False  # Whether mastery was achieved
    needs_remediation: bool = False  # Whether remediation is needed
    remediation_provided: bool = False  # Whether remediation has been provided
    
    class Config:
        populate_by_name = True # Allows using alias "_id" for "submission_id" potentially
        json_encoders = {
            ObjectId: str,
            datetime: lambda dt: dt.isoformat() # Ensure dates are ISO strings
        }

class AdaptiveTestSubmissionResponse(BaseModel):
    """Response after successfully submitting an adaptive test."""
    message: str
    submission_id: str
    mastered: bool = False
    needs_remediation: bool = False
    attempt_number: int = 1
    attempts_remaining: int = 3
    can_retry: bool = True

class ListAdaptiveTestSubmissionsResponse(BaseModel):
    """Response for listing adaptive test submissions."""
    message: str
    submissions: List[AdaptiveTestSubmissionData] = []

# --- New Bloom's Mastery Learning Model Schemas ---

class MasteryThreshold(BaseModel):
    """Defines the mastery thresholds for a test, topic, or chapter."""
    accuracy_threshold: float = 75.0  # Changed default from 80.0 to 75.0
    minimum_mastery_score: float = 80.0  # Composite mastery score threshold
    max_attempts_before_remediation: int = 3  # After this many attempts, provide remedial content

class PrerequisiteStatus(BaseModel):
    """Represents the status of prerequisites for a topic or section."""
    id: str  # ID of the topic, section, or test
    title: str  # Name of the topic, section, or test
    is_mastered: bool  # Whether this prerequisite has been mastered
    mastery_level: float  # Current mastery level (0-100%)
    completed_on: Optional[datetime] = None  # When mastery was achieved

class TestAccessStatus(BaseModel):
    """Represents the access status of a test."""
    test_id: str
    test_title: str
    is_unlocked: bool
    is_mastered: bool
    mastery_level: Optional[float] = None
    attempt_count: int = 0
    last_attempt: Optional[datetime] = None
    section_title: str
    chapter_title: Optional[str] = None
    prerequisites: List[PrerequisiteStatus] = []
    all_prerequisites_met: bool
    # New fields for test retry status
    can_retry: bool = True
    needs_remediation: bool = False
    attempts_remaining: int = 3

class SectionAccessStatus(BaseModel):
    """Represents the access status of a section."""
    section_title: str
    chapter_title: Optional[str] = None
    is_unlocked: bool
    is_mastered: bool
    cumulative_mastery: float
    tests: List[TestAccessStatus] = []
    prerequisites: List[PrerequisiteStatus] = []
    all_prerequisites_met: bool

class ChapterAccessStatus(BaseModel):
    """Represents the access status of a chapter."""
    chapter_title: str
    is_unlocked: bool
    is_mastered: bool
    cumulative_mastery: float
    sections: List[SectionAccessStatus] = []
    prerequisites: List[PrerequisiteStatus] = []
    all_prerequisites_met: bool

class StudyGuideAccessStatus(BaseModel):
    """Represents the access status of a study guide."""
    study_guide_id: str
    study_guide_title: str
    guide_type: str  # "standard" or "slides"
    is_mastered: bool
    cumulative_mastery: float
    chapters: List[ChapterAccessStatus] = []  # For standard guides
    topics: List[SectionAccessStatus] = []    # For slides guides

class UserProgressResponse(BaseModel):
    """Response containing a user's progress and access status for study guides."""
    user_id: str
    message: str
    study_guides: List[StudyGuideAccessStatus] = []

class RemediationStatusUpdate(BaseModel):
    """
    Schema for updating remediation status for a test submission
    """
    submission_id: str
    remediation_viewed: Optional[bool] = True
    remediation_accuracy: Optional[float] = None

class RemediationStatusUpdateResponse(BaseModel):
    """
    Response schema for remediation status update
    """
    success: bool
    message: str
    submission_id: str
    mastery_achieved: Optional[bool] = False

# --- Create a reusable instance of the thresholds ---
MASTERY_THRESHOLD = MasteryThreshold()