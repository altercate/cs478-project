from pydantic import BaseModel
from typing import Optional, List
from bson import ObjectId
from app.models.question_model import ChapterModel
from datetime import datetime


class StudyGuideModel(BaseModel):
    guide_id: Optional[str]
    title: str  # "Generated Study Guide"
    chapters: List[ChapterModel] = []  # Link to structured study guide
    gdrive_folder_url: Optional[str] = None # Add the Google Drive URL field

    class Config:
        from_attributes = True
        json_encoders = {ObjectId: str}

class PracticeTestModel(BaseModel):
    practice_test_id: str
    study_guide_title: str
    section_title: str
    questions: List[dict]

class TestSubmissionModel(BaseModel):
    user_id: str
    test_id: str
    study_guide_id: str
    questions: List[dict]
    score: int
    accuracy: float
    total_questions: int
    attempt_number: int
    time_taken: float
    submitted_at: datetime
    status: str