from pydantic import BaseModel, EmailStr
from typing import Dict, List, Optional, Literal
from datetime import datetime
from pydantic import validator

class UserCreate(BaseModel):
    supabase_id: str
    email: str
    username: Optional[str] = None
    name: Optional[str] = None
    created_at: Optional[str] = None
    password: Optional[str] = None

class UserUpdate(BaseModel):
    name: Optional[str] = None
    preferences: Optional[Dict] = None

class UserResponse(BaseModel):
    user_id: str
    supabase_id: Optional[str] = None
    username: str
    name: str
    email: EmailStr
    diagnostic_test_completed: bool
    study_log: List[Dict] = []
    preferences: Dict = {"mode": "Learn", "ai_assistance": True}

    class Config:
        from_attributes = True

class SessionStart(BaseModel):
    device: Literal["browser", "mobile"]
    user_id: Optional[str] = None
    
    class Config:
        validate_assignment = True
        
    @validator('user_id')
    def validate_user_id(cls, v):
        """Ensure user_id is properly formatted."""
        if v is None:
            return None
        
        # Convert to string and check if it's empty after stripping
        str_v = str(v).strip()
        if not str_v:
            return None
            
        return str_v  # Return validated string version

class SessionEnd(BaseModel):
    session_id: str
    user_id: Optional[str] = None


class SessionResponse(BaseModel):
    session_id: str
    user_id: str
    session_start: datetime
    session_end: datetime
    duration_seconds: int
    device: str

class ClaimSessionsRequest(BaseModel):
    user_id: str
    session_ids: Optional[List[str]] = None

