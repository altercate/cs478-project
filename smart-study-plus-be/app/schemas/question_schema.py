from pydantic import BaseModel
from typing import Dict, List, Optional

class QuizSchema(BaseModel):
    question: str
    choices: Dict[str, str]  # {"A": "Option A", "B": "Option B", "C": "Option C", "D": "Option D"}
    correct: str
    explanation: str

class KeyConceptSchema(BaseModel):
    concept: str
    quizzes: List[QuizSchema] = []

class SectionSchema(BaseModel):
    title: str
    concepts: List[KeyConceptSchema] = []

class ChapterSchema(BaseModel):
    title: str
    sections: List[SectionSchema] = []

class StudyGuideSchema(BaseModel):
    title: str
    chapters: List[ChapterSchema] = []

class QuestionCreate(BaseModel):
    question_text: str
    options: Dict[str, str]  # {"A": "Option A", "B": "Option B"}
    correct_answer: str
    explanation: str
    figure_url: Optional[str] = None
    is_ai_generated: bool = False
    topic_tags: List[str]
    chapter_id: str  # Questions must belong to a Chapter

class QuestionResponse(QuestionCreate):
    question_id: str

    class Config:
        orm_mode = True

class ModuleSchema(BaseModel):
    module_id: str
    name: str
    chapters: List[ChapterSchema] = []

    class Config:
        orm_mode = True