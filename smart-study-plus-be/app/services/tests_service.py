from fastapi import HTTPException
import pandas as pd
from app.database.connection import db
from app.schemas.tests_schema import TestListResponse, TestDetailResponse, QuestionDetail, SubmitTestRequest, TestResultResponse, UserTestResultResponse, PracticeTestResponse
from bson import ObjectId
from bson.errors import InvalidId
from datetime import datetime, timezone
import logging
from typing import List, Optional, Dict
from app.schemas.tests_schema import AnswerBreakdown

logging.basicConfig(level=logging.DEBUG)

def get_all_tests(
    skip: int = 0, 
    limit: int = 10, 
    test_type: Optional[str] = None
) -> List[TestListResponse]:
    """
    Retrieve all tests from the database with pagination and optional filtering
    
    Args:
        skip: Number of records to skip (for pagination)
        limit: Maximum number of records to return
        test_type: Optional filter for test type (e.g., "diagnostic", "mock")
    """
    try:
        # Build query filter
        query = {}
        if test_type:
            query["test_type"] = test_type

        # Execute query with pagination
        tests = db.tests.find(query).skip(skip).limit(limit).sort("created_at", -1)
        
        return [
            TestListResponse(
                test_id=str(test.get("test_id", test["_id"])),  # Use test_id if exists, fallback to _id
                test_name=test.get("test_name", "Practice Test"),
                test_type=test.get("test_type", "practice"),  # Default to practice if not specified
                question_count=len(test.get("questions", [])),
                created_at=test.get("created_at", datetime.now(timezone.utc))
            ) for test in tests
        ]
    except Exception as e:
        logging.error(f"Error fetching all tests: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail="Error retrieving tests from database"
        )

def get_user_tests(user_id: str) -> List[TestListResponse]:
    try:
        tests = db.tests.find({"user_id": user_id})
        return [
            TestListResponse(
                test_id=str(test["_id"]),
                test_type=test["test_type"],
                score=test["score"],
                date_taken=test["end_time"]
            ) for test in tests
        ]
    except Exception as e:
        logging.error(f"Error fetching tests: {str(e)}")
        raise HTTPException(status_code=500, detail="Error retrieving tests")

def get_test_details(test_id: str, user_id: str) -> TestDetailResponse:
    try:
        print(f"Debug: Received user_id: {user_id}")

        test = db.tests.find_one({"$or": [{"_id": ObjectId(test_id)}, {"test_id": test_id}]})

        if not test:
            raise HTTPException(status_code=404, detail="Test not found")

        print(f"Debug: Retrieved test document: {test}")

        if "user_id" not in test:
            raise HTTPException(status_code=500, detail="Test record is missing 'user_id' field")

        if str(test["user_id"]) != user_id:
            raise HTTPException(status_code=403, detail="Not authorized to view this test")

        questions = []
        for question in test.get("questions", []):
            questions.append(QuestionDetail(
                question_id=str(question["question_id"]),
                question_text=question["question_text"],
                correct_answer=question.get("correct_answer", ""),
                explanation=question.get("explanation", ""),
                section=question.get("section", "Uncategorized"),
                options=question.get("options", {}),
                reference=question.get("reference", None),
                is_ai_generated=question.get("is_ai_generated", False),
                figure_url=question.get("figure_url", None),
            ))

        return TestDetailResponse(
            test_id=str(test["_id"]),
            test_name=test.get("test_name", "Unknown Test"),
            test_type=test.get("test_type", "practice"),
            questions=questions,
            created_at=test.get("created_at", datetime.now(timezone.utc))
        )
    
    except InvalidId:
        raise HTTPException(status_code=400, detail="Invalid test ID format")
    except HTTPException as e:
        raise e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def get_public_test_details(test_id: str) -> TestDetailResponse:
    """
    Retrieve details of a specific test without authorization
    
    Args:
        test_id: ID of the test to retrieve
    """
    try:
        # Try to find test by test_id or _id
        test = db.tests.find_one({
            "$or": [
                {"_id": ObjectId(test_id)}, 
                {"test_id": test_id}
            ]
        })
        
        if not test:
            raise HTTPException(status_code=404, detail="Test not found")

        # Map questions from the test document
        questions = []
        for question in test.get("questions", []):
            questions.append(QuestionDetail(
                question_id=str(question["question_id"]),
                question_text=question["question_text"],
                options=question["options"]
            ))

        return TestDetailResponse(
            test_id=str(test.get("test_id", test["_id"])),
            test_name=test.get("test_name", "Practice Test"),
            test_type=test.get("test_type", "practice"),
            questions=questions,
            created_at=test.get("created_at", datetime.now(timezone.utc))
        )
    except InvalidId:
        raise HTTPException(status_code=400, detail="Invalid test ID format")
    except HTTPException as e:
        raise e
    except Exception as e:
        logging.error(f"Error fetching test details: {str(e)}")
        raise HTTPException(status_code=500, detail="Error retrieving test details")

def submit_practice_test(user_id: str, submission: SubmitTestRequest) -> TestResultResponse:
    try:
        # ✅ Ensure user_id is a string (Supabase UUID)
        if not isinstance(user_id, str):
            raise HTTPException(status_code=400, detail="Invalid user ID format")

        # ✅ Ensure test_id is an ObjectId (MongoDB)
        try:
            test_id = ObjectId(submission.test_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid test ID format")

        # 🔍 Fetch the test details
        test = db.practice_tests.find_one({"_id": test_id})
        if not test:
            raise HTTPException(status_code=404, detail="Test not found")

        chapter_id = str(test["chapter_id"])  # Convert ObjectId to string
        module_id = str(test["module_id"])  # Convert ObjectId to string

        # Fetch full question details
        question_docs = db.questions.find({"_id": {"$in": test["questions"]}})
        question_map = {str(q["_id"]): q for q in question_docs}  # Create lookup dictionary

        # ✅ Calculate score and check correct answers
        correct_answers = 0
        total_questions = len(test["questions"])
        answer_breakdown = []

        for answer in submission.answers:
            question = question_map.get(answer.question_id)  # Fetch full question

            if question:
                is_correct = answer.selected_option == question.get("correct_answer", "")
                if is_correct:
                    correct_answers += 1

                answer_breakdown.append(AnswerBreakdown(
                    question_id=answer.question_id,
                    selected=answer.selected_option,
                    correct=question.get("correct_answer"),
                    is_correct=is_correct,
                    explanation=question.get("explanation", "No explanation available.")
                ))

        score = (correct_answers / total_questions) * 100 if total_questions > 0 else 0

        # ✅ Save results in `practice_results`
        result = {
            "user_id": user_id,
            "test_id": test_id,
            "chapter_id": chapter_id,  # Save as string
            "module_id": module_id,  # Save as string
            "score": score,
            "correct_answers": correct_answers,
            "incorrect_answers": total_questions - correct_answers,
            "total_questions": total_questions,
            "completion_time": datetime.now(timezone.utc),
            "answers_breakdown": [answer.model_dump() for answer in answer_breakdown]
        }
        db.practice_results.insert_one(result)

        # 🔄 Update user progress
        user = db.users.find_one({"user_id": user_id})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        progress = user.get("progress", {"modules": {}, "chapters": {}})

        # ✅ Update Chapter Progress
        if chapter_id not in progress["chapters"]:
            total_chapter_tests = db.practice_tests.count_documents({"chapter_id": ObjectId(chapter_id)})
            progress["chapters"][chapter_id] = {"completed": 0, "total": total_chapter_tests, "percentage": 0}

        progress["chapters"][chapter_id]["completed"] += 1
        progress["chapters"][chapter_id]["percentage"] = (
            progress["chapters"][chapter_id]["completed"] / progress["chapters"][chapter_id]["total"]
        ) * 100

        # ✅ Update Module Progress Based on Completed Tests
        if module_id not in progress["modules"]:
            total_module_tests = db.practice_tests.count_documents({"module_id": ObjectId(module_id)})
            progress["modules"][module_id] = {"completed": 0, "total": total_module_tests, "percentage": 0}

        # ✅ Count Completed Tests (Not Just Chapters)
        completed_tests = db.practice_results.count_documents({
            "user_id": user_id,
            "module_id": module_id
        })

        progress["modules"][module_id]["completed"] = completed_tests
        progress["modules"][module_id]["percentage"] = (
            (completed_tests / progress["modules"][module_id]["total"]) * 100
        )

        # ✅ Save Progress Back to User
        db.users.update_one({"user_id": user_id}, {"$set": {"progress": progress}})

        # ✅ Append Performance History in `users`
        db.users.update_one(
            {"user_id": user_id},
            {"$push": {
                "performance_history": {
                    "test_id": submission.test_id,
                    "score": score,
                    "total_questions": total_questions,
                    "correct_answers": correct_answers,
                    "incorrect_answers": total_questions - correct_answers,
                    "completion_time": datetime.now(timezone.utc),
                    "answers_breakdown": [ans.model_dump() for ans in answer_breakdown]
                }
            }},
            upsert=True
        )

        return TestResultResponse(
            test_id=submission.test_id,
            score=score,
            total_questions=total_questions,
            accuracy=score,
            correct_answers=correct_answers,
            incorrect_answers=total_questions - correct_answers,
            completion_time=result["completion_time"],
            answers_breakdown=answer_breakdown
        )

    except Exception as e:
        logging.error(f"Error processing practice test submission: {str(e)}")
        raise HTTPException(status_code=500, detail="Error processing test submission")

def get_user_test_results(user_id: str) -> List[UserTestResultResponse]:
    try:
        results = db.test_results.aggregate([
            {
                "$match": {"user_id": ObjectId(user_id)}
            },
            {
                "$lookup": {
                    "from": "tests",
                    "localField": "test_id",
                    "foreignField": "_id",
                    "as": "test_info"
                }
            },
            {
                "$sort": {"completion_time": -1}  # most recent 
            }
        ])

        test_results = []
        for result in results:
            test_info = result.get("test_info", [])

            if not test_info:
                test_info = [{"test_name": "Unknown Test", "test_type": "Unknown"}]
            
            test_info = test_info[0]

            accuracy = (result["correct_answers"] / result["total_questions"]) * 100 if result["total_questions"] > 0 else 0
            
            test_results.append(UserTestResultResponse(
                test_id=str(result["test_id"]),
                test_name=test_info.get("test_name", "Unknown Test"),
                score=result["score"],
                total_questions=result["total_questions"],
                correct_answers=result["correct_answers"],
                incorrect_answers=result["incorrect_answers"],
                accuracy=accuracy,
                completion_time=result["completion_time"],
                test_type=test_info.get("test_type", "practice"),
                answers_breakdown=[
                    AnswerBreakdown(**breakdown) 
                    for breakdown in result.get("answers_breakdown", [])
                ]
            ))

        return test_results
    except Exception as e:
        logging.error(f"Error fetching user test results: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail="Error retrieving test results"
        )

def get_all_practice_tests() -> List[dict]:
    """
    Retrieve all practice tests structured by module -> chapters -> tests.

    Returns:
        A list of modules, each containing chapters and their corresponding practice tests.
    """
    try:
        module_docs = db.modules.find()
        modules = []

        for module_doc in module_docs:
            module_id = str(module_doc["_id"])
            module_name = module_doc["name"]

            # Fetch chapters under this module
            chapter_docs = db.chapters.find({"module_id": ObjectId(module_id)})
            chapters = []

            for chapter_doc in chapter_docs:
                chapter_id = str(chapter_doc["_id"])
                chapter_name = chapter_doc["name"]

                # Fetch practice tests for this chapter
                practice_tests_cursor = db.practice_tests.find({"chapter_id": ObjectId(chapter_id)})
                practice_tests = [
                    {
                        "test_id": str(pt["_id"]),
                        "name": pt["name"],
                        "questions": [str(q_id) for q_id in pt["questions"]],
                        "difficulty": pt["difficulty"],
                        "created_at": pt["created_at"]
                    }
                    for pt in practice_tests_cursor
                ]

                if practice_tests:
                    chapters.append({
                        "chapter_id": chapter_id,
                        "name": chapter_name,
                        "practice_tests": practice_tests
                    })

            if chapters:
                modules.append({
                    "module_id": module_id,
                    "name": module_name,
                    "chapters": chapters
                })

        return modules

    except Exception as e:
        logging.error(f"Error fetching practice tests: {str(e)}")
        raise HTTPException(status_code=500, detail="Error retrieving practice tests")

def get_practice_test_details(test_id: str) -> TestDetailResponse:
    """
    Retrieve full details of a specific practice test.

    Args:
        test_id (str): The ID of the practice test.

    Returns:
        TestDetailResponse: Detailed information about the test including full question details.
    """
    try:
        # Fetch the practice test
        test_doc = db.practice_tests.find_one({"_id": ObjectId(test_id)})

        if not test_doc:
            raise HTTPException(status_code=404, detail="Practice test not found")

        # Fetch full question details
        question_ids = [ObjectId(q_id) for q_id in test_doc["questions"]]
        questions_cursor = db.questions.find({"_id": {"$in": question_ids}})

        questions = [
            QuestionDetail(
                question_id=str(q["_id"]),
                question_text=q["question_text"],
                options=q["options"],
                correct_answer=q.get("correct_answer"),
                explanation=q.get("explanation"),
                section=q.get("section"),
                reference=q.get("reference"),
                is_ai_generated=q.get("is_ai_generated", False),
                figure_url=q.get("figure_url")
            )
            for q in questions_cursor
        ]

        return TestDetailResponse(
            test_id=str(test_doc["_id"]),
            test_name=test_doc["name"],
            test_type="practice",
            questions=questions,
            created_at=test_doc["created_at"],
            topics=[]
        )

    except Exception as e:
        logging.error(f"Error fetching practice test details: {str(e)}")
        raise HTTPException(status_code=500, detail="Error retrieving practice test details")
    
def get_practice_tests_by_module(module_id: str) -> Dict:
    """
    Retrieve practice tests for a specific module.

    Args:
        module_id (str): The ID of the module.

    Returns:
        Dict: A structured response containing chapters and their associated practice tests.
    """
    try:
        # Fetch module details
        module_doc = db.modules.find_one({"_id": ObjectId(module_id)})
        if not module_doc:
            raise HTTPException(status_code=404, detail="Module not found")

        module_name = module_doc["name"]

        # Fetch chapters for the module
        chapter_docs = list(db.chapters.find({"module_id": ObjectId(module_id)}))
        if not chapter_docs:
            raise HTTPException(status_code=404, detail="No chapters found for this module")

        chapters = []
        
        for chapter_doc in chapter_docs:
            chapter_id = str(chapter_doc["_id"])
            chapter_name = chapter_doc["name"]

            # Fetch practice tests for this chapter
            practice_tests_cursor = db.practice_tests.find({"chapter_id": ObjectId(chapter_id)})
            practice_tests = [
                PracticeTestResponse(
                    test_id=str(pt["_id"]),
                    name=pt["name"],
                    questions=[str(q_id) for q_id in pt["questions"]],
                    difficulty=pt["difficulty"],
                    created_at=pt["created_at"]
                ) for pt in practice_tests_cursor
            ]

            if practice_tests:
                chapters.append({
                    "chapter_id": chapter_id,
                    "name": chapter_name,
                    "practice_tests": practice_tests
                })

        return {
            "module_id": module_id,
            "name": module_name,
            "chapters": chapters
        }

    except Exception as e:
        logging.error(f"Error fetching practice tests for module {module_id}: {str(e)}")
        raise HTTPException(status_code=500, detail="Error retrieving practice tests")
  
def update_user_progress(user_id: str, test_id: str):
    """
    Update the user's progress in modules and chapters after completing a test.
    """
    try:
        # ✅ Ensure user_id is a string
        user_id = str(user_id)

        # ✅ Fetch the test details using test_id as a string
        test = db.practice_tests.find_one({"test_id": test_id})  
        if not test:
            raise HTTPException(status_code=404, detail="Test not found")

        chapter_id = str(test["chapter_id"])
        chapter = db.chapters.find_one({"_id": ObjectId(chapter_id)})
        if not chapter:
            raise HTTPException(status_code=404, detail="Chapter not found")

        module_id = str(chapter["module_id"])

        # ✅ Fetch user progress using string-based user_id
        user = db.users.find_one({"user_id": user_id})  
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        progress = user.get("progress", {"modules": {}, "chapters": {}})

        # Update chapter progress
        if chapter_id not in progress["chapters"]:
            total_chapter_tests = db.practice_tests.count_documents({"chapter_id": ObjectId(chapter_id)})
            progress["chapters"][chapter_id] = {"completed": 0, "total": total_chapter_tests, "percentage": 0}

        progress["chapters"][chapter_id]["completed"] += 1
        progress["chapters"][chapter_id]["percentage"] = (
            progress["chapters"][chapter_id]["completed"] / progress["chapters"][chapter_id]["total"]
        ) * 100

        # Update module progress
        if module_id not in progress["modules"]:
            total_module_chapters = db.chapters.count_documents({"module_id": ObjectId(module_id)})
            progress["modules"][module_id] = {"completed": 0, "total": total_module_chapters, "percentage": 0}

        completed_chapters = sum(
            1 for ch_id, ch_data in progress["chapters"].items()
            if ch_data["percentage"] == 100 and db.chapters.find_one({"_id": ObjectId(ch_id), "module_id": ObjectId(module_id)})
        )

        progress["modules"][module_id]["completed"] = completed_chapters
        progress["modules"][module_id]["percentage"] = (completed_chapters / progress["modules"][module_id]["total"]) * 100

        # ✅ Save progress correctly in MongoDB
        db.users.update_one({"user_id": user_id}, {"$set": {"progress": progress}})  

    except Exception as e:
        logging.error(f"Error updating user progress: {str(e)}")