from pydantic import BaseModel
from typing import Optional, Dict, List
from bson import ObjectId

class QuizModel(BaseModel):
    question_text: str
    options: Dict[str, str]  # {"A": "Option A", "B": "Option B", "C": "Option C", "D": "Option D"}
    correct_answer: str
    explanation: str

class KeyConceptModel(BaseModel):
    name: str  # "Parameter Distribution"
    quizzes: List[QuizModel] = []

class SectionModel(BaseModel):
    section_id: Optional[str]
    title: str  # "3.3 Bayesian Linear Regression"
    key_concepts: List[KeyConceptModel] = []

    class Config:
        from_attributes = True
        json_encoders = {ObjectId: str}


# class QuestionModel(BaseModel):
#     question_id: Optional[str]
#     question_text: str
#     options: Dict[str, str]  # {"A": "Option A", "B": "Option B"}
#     correct_answer: str
#     explanation: str
#     figure_url: Optional[str] = None
#     is_ai_generated: bool = False
#     topic_tags: List[str] = []
#     chapter_id: Optional[str]  # Link to ChapterModel

#     class Config:
#         from_attributes = True
#         json_encoders = {ObjectId: str}

class ChapterModel(BaseModel):
    chapter_id: Optional[str]
    name: str  # "Chapter 3: Linear Models for Regression"
    sections: List[SectionModel] = []

    class Config:
        from_attributes = True
        json_encoders = {ObjectId: str}

class ModuleModel(BaseModel):
    module_id: Optional[str]
    name: str  # "Machine Learning Study Guide"
    chapters: List[ChapterModel] = []

    class Config:
        from_attributes = True
        json_encoders = {ObjectId: str}