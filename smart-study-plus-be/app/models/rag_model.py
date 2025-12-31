from pydantic import BaseModel
from typing import List, Optional, Dict, Any
from datetime import datetime

class ChatMessage(BaseModel):
    user_id: str
    message: str
    timestamp: datetime
    is_ai: bool = False

class SourceContext(BaseModel):
    topic: Optional[str] = None
    key_points: List[str] = []
    explanation: Optional[str] = None
    source_page: Optional[int] = None
    source_text: Optional[str] = None
    context: List[str] = []

class HintModel(BaseModel):
    user_id: str
    test_id: str
    question_id: str
    hint_text: str
    generated_at: datetime
    source_context: Optional[SourceContext] = None
    used: bool = False

class ChatHistoryModel(BaseModel):
    user_id: str
    test_id: str
    question_id: str
    messages: List[ChatMessage] = []
    last_updated: datetime
