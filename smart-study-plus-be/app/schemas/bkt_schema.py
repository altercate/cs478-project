from pydantic import BaseModel
from typing import Optional

class BKTParameters(BaseModel):
    p_L0: Optional[float] = 0.2
    p_T: Optional[float] = 0.1
    p_G: Optional[float] = 0.2
    p_S: Optional[float] = 0.1

class BKTResponse(BaseModel):
    correct: bool
    current_knowledge: float
    state: dict

class BKTState(BaseModel):
    p_L: float
    p_T: float
    p_G: float
    p_S: float
    current_knowledge: float 