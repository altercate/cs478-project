from pydantic import BaseModel
from typing import List, Optional
from bson import ObjectId

class TopicModel(BaseModel):
    topic_id: Optional[str]
    name: str  
    description: str
    related_questions: List[str] = []  # List of Question IDs

    class Config:
        from_attributes = True
        json_encoders = {ObjectId: str}