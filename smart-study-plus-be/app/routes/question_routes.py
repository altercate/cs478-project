from fastapi import APIRouter
from app.services.question_service import get_all_modules_with_data
from app.schemas.question_schema import ModuleSchema
from typing import List

router = APIRouter()

@router.get("/practice-questions", response_model=List[ModuleSchema])
async def get_practice_tests():
    """
    Returns structured practice tests in a hierarchical format:
    - Module (Section) -> Chapter -> Questions
    """
    return get_all_modules_with_data()