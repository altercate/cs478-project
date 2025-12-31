from fastapi import APIRouter, HTTPException, Query
from app.database.connection import db
from app.services.tests_service import (
    get_user_tests, get_test_details, get_all_tests, 
    get_public_test_details, submit_practice_test , get_user_test_results, get_all_practice_tests, get_practice_test_details, get_practice_tests_by_module
)
from app.schemas.tests_schema import (
    TestListResponse, TestDetailResponse, 
    SubmitTestRequest, TestResultResponse, UserTestResultResponse
)
from typing import List, Optional, Dict
from bson import ObjectId
import logging

router = APIRouter()

@router.get("/progress", response_model=Dict)
async def get_user_progress(user_id: str):
    """
    Retrieve the user's learning progress for modules & chapters.
    """
    try:
        user = db.users.find_one({"user_id": user_id})

        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        progress = user.get("progress", {"modules": {}, "chapters": {}})

        return {"progress": progress}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    
@router.get("/results", response_model=List[UserTestResultResponse])
async def get_user_results(user_id: str):
    """Get all test results for the authenticated user."""
    return get_user_test_results(user_id)

@router.get("", response_model=List[TestListResponse])
async def list_all_tests(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=10, ge=1, le=100),
    test_type: Optional[str] = Query(default=None)
):
    """Get all tests with pagination and optional filtering."""
    return get_all_tests(skip=skip, limit=limit, test_type=test_type)

@router.get("/practice-tests", response_model=List[dict])
async def get_practice_tests():
    """
    Returns structured practice tests:
    - Module -> Chapters -> Practice Tests
    """
    return get_all_practice_tests()

@router.post("/practice-tests/{test_id}/submit", response_model=TestResultResponse)
async def submit_practice_test_answers(
    test_id: str, 
    submission: SubmitTestRequest,
    user_id: str
):
    """
    Submit answers for a practice test and get performance results.
    """
    if not user_id:
        raise HTTPException(status_code=401, detail="User authentication failed")

    if test_id != submission.test_id:
        raise HTTPException(status_code=400, detail="Test ID mismatch")

    return submit_practice_test(user_id, submission)

@router.get("/practice-tests/{test_id}", response_model=TestDetailResponse)
async def get_practice_test(test_id: str):
    """
    Retrieve full details of a practice test.
    """
    return get_practice_test_details(test_id)

@router.get("/practice-tests/module/{module_id}", response_model=Dict)
async def get_practice_tests_by_module_id(module_id: str):
    """
    Retrieve practice tests for a specific module.
    - Returns chapters containing practice tests.
    """
    return get_practice_tests_by_module(module_id)

@router.get("/{test_id}", response_model=TestDetailResponse)
async def get_test(test_id: str, user_id: str):
    """Get details of a specific test."""
    return get_test_details(test_id, user_id)

@router.post("/{test_id}/submit", response_model=TestResultResponse)
async def submit_test(
    test_id: str,
    submission: SubmitTestRequest,
    user_id: str
):
    """Submit test answers and get results."""
    if test_id != submission.test_id:
        raise HTTPException(status_code=400, detail="Test ID mismatch")
    return submit_practice_test(user_id, submission)


