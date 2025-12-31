from app.database.connection import db
from bson import ObjectId
from datetime import datetime, timezone, timedelta
import json
from typing import List, Dict, Any, Optional, Union, Tuple, Set
import pandas as pd
import io
from fastapi.responses import StreamingResponse
from pymongo import DESCENDING

# Define a utility function to convert dates to ISO format
def convert_to_iso_date(date_obj):
    """Convert a datetime object to ISO format string."""
    if isinstance(date_obj, datetime):
        return date_obj.isoformat()
    return date_obj

# Define activity types for standardization
ACTIVITY_TYPES = {
    "HINT_REQUEST": "Hint Request",
    "CHAT_MESSAGE": "Chat Message",
    "TEST_SUBMISSION": "Test Submission",
    "TEST_CREATION": "Test Creation",
    "LOGIN": "User Login",
    "MASTERY_UPDATE": "Mastery Update"
}

# Add a JSON serializer for ObjectId and datetime
class JSONEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, ObjectId):
            return str(obj)
        if isinstance(obj, datetime):
            return obj.isoformat()
        return super().default(obj)

def json_serialize(obj):
    """Helper function to serialize MongoDB documents to JSON."""
    return json.dumps(obj, cls=JSONEncoder)

def serialize_obj(obj):
    """Helper function to handle ObjectId and datetime serialization."""
    if isinstance(obj, ObjectId):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    return obj

def standardize_timestamp(timestamp):
    """Standardize various timestamp formats into ISO format."""
    if isinstance(timestamp, datetime):
        return timestamp.replace(tzinfo=timezone.utc).isoformat()
    elif isinstance(timestamp, str):
        # Try to parse various formats
        try:
            # If it ends with Z, it's already ISO format with UTC timezone
            if timestamp.endswith('Z'):
                return timestamp
            # If it has timezone info
            elif '+' in timestamp or timestamp.endswith('UTC'):
                return datetime.fromisoformat(timestamp.replace('Z', '+00:00')).isoformat()
            # If it's a simple date string without timezone
            else:
                return datetime.fromisoformat(timestamp).replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            # If we can't parse it, return as is
            return timestamp
    return timestamp

def get_user_activity_logs(
    user_id: str, 
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    activity_types: Optional[List[str]] = None
) -> List[Dict[str, Any]]:
    """
    Aggregate user activity across multiple collections.
    
    Args:
        user_id: The user ID to query for
        start_date: Optional ISO format start date filter
        end_date: Optional ISO format end date filter
        activity_types: Optional list of activity types to filter by
        
    Returns:
        A list of standardized activity log entries
    """
    aggregated_logs = []
    
    # Convert date strings to datetime objects for filtering
    start_datetime = None
    end_datetime = None
    
    if start_date:
        try:
            start_datetime = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
        except ValueError:
            pass
            
    if end_date:
        try:
            end_datetime = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            # Add a day to make it inclusive
            end_datetime = end_datetime + timedelta(days=1)
        except ValueError:
            pass
    
    # 1. Get activity from hints collection
    hint_query = {"user_id": user_id}
    if start_datetime or end_datetime:
        hint_query["created_at"] = {}
        if start_datetime:
            hint_query["created_at"]["$gte"] = start_datetime.isoformat()
        if end_datetime:
            hint_query["created_at"]["$lte"] = end_datetime.isoformat()
    
    hints = db.hints.find(hint_query)
    
    for hint in hints:
        hint_log = {
            "activity_id": str(hint["_id"]),
            "activity_type": ACTIVITY_TYPES["HINT_REQUEST"],
            "user_id": hint["user_id"],
            "timestamp": standardize_timestamp(hint.get("created_at")),
            "test_id": hint.get("test_id"),
            "question_id": hint.get("question_id"),
            "content_length": len(hint.get("hint", "")),
            "content_preview": hint.get("hint", "")[:100] + "..." if len(hint.get("hint", "")) > 100 else hint.get("hint", ""),
            "source_context": hint.get("source_context"),
            "raw_document": hint
        }
        aggregated_logs.append(hint_log)
    
    # 2. Get activity from question_chat_histories collection
    chat_query = {"user_id": user_id}
    if start_datetime or end_datetime:
        chat_query["updated_at"] = {}
        if start_datetime:
            chat_query["updated_at"]["$gte"] = start_datetime.isoformat()
        if end_datetime:
            chat_query["updated_at"]["$lte"] = end_datetime.isoformat()
    
    chats = db.question_chat_histories.find(chat_query)
    
    for chat in chats:
        # Each history entry has multiple messages
        for i, message in enumerate(chat.get("history", [])):
            if message.get("role") == "user":  # Only count user messages as activities
                chat_log = {
                    "activity_id": f"{str(chat['_id'])}-{i}",
                    "activity_type": ACTIVITY_TYPES["CHAT_MESSAGE"],
                    "user_id": chat["user_id"],
                    "timestamp": standardize_timestamp(chat.get("updated_at")),
                    "test_id": chat.get("test_id"),
                    "question_id": chat.get("question_id"),
                    "content_length": len(message.get("content", "")),
                    "content_preview": message.get("content", "")[:100] + "..." if len(message.get("content", "")) > 100 else message.get("content", ""),
                    "raw_document": {
                        "message": message,
                        "chat_id": str(chat["_id"])
                    }
                }
                aggregated_logs.append(chat_log)
    
    # 3. Get activity from test_submissions collection
    submission_query = {"user_id": user_id}
    if start_datetime or end_datetime:
        submission_query["submitted_at"] = {}
        if start_datetime:
            submission_query["submitted_at"]["$gte"] = start_datetime
        if end_datetime:
            submission_query["submitted_at"]["$lte"] = end_datetime
    
    submissions = db.test_submissions.find(submission_query)
    
    for submission in submissions:
        submission_log = {
            "activity_id": str(submission["_id"]),
            "activity_type": ACTIVITY_TYPES["TEST_SUBMISSION"],
            "user_id": submission["user_id"],
            "timestamp": standardize_timestamp(submission.get("submitted_at")),
            "test_id": submission.get("test_id"),
            "study_guide_id": submission.get("study_guide_id"),
            "study_guide_title": submission.get("study_guide_title"),
            "score": submission.get("score"),
            "accuracy": submission.get("accuracy"),
            "questions_count": len(submission.get("questions", [])),
            "wrong_questions_count": len(submission.get("wrong_questions", [])),
            "raw_document": submission
        }
        aggregated_logs.append(submission_log)
    
    # 4. Optionally filter by activity types
    if activity_types:
        aggregated_logs = [log for log in aggregated_logs if log["activity_type"] in activity_types]
    
    # Sort all logs by timestamp
    aggregated_logs.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    
    return aggregated_logs

def get_study_activity_for_guides(
    study_guide_ids: List[str], 
    start_date: Optional[str] = None,
    end_date: Optional[str] = None
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Get activity logs for specific study guides.
    
    Args:
        study_guide_ids: List of study guide IDs
        start_date: Optional ISO format start date filter
        end_date: Optional ISO format end date filter
        
    Returns:
        Dictionary mapping study guide IDs to their activity logs
    """
    result = {}
    
    # Convert date strings to datetime objects for filtering
    start_datetime = None
    end_datetime = None
    
    if start_date:
        try:
            start_datetime = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
        except ValueError:
            pass
            
    if end_date:
        try:
            end_datetime = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            # Add a day to make it inclusive
            end_datetime = end_datetime + timedelta(days=1)
        except ValueError:
            pass
    
    for study_guide_id in study_guide_ids:
        # Query test submissions for this study guide
        submission_query = {"study_guide_id": study_guide_id}
        if start_datetime or end_datetime:
            submission_query["submitted_at"] = {}
            if start_datetime:
                submission_query["submitted_at"]["$gte"] = start_datetime
            if end_datetime:
                submission_query["submitted_at"]["$lte"] = end_datetime
        
        submissions = db.test_submissions.find(submission_query)
        
        study_guide_logs = []
        for submission in submissions:
            submission_id = str(submission["_id"])
            
            # If there are any ObjectId values in the raw document, convert them
            for key, value in submission.items():
                if isinstance(value, ObjectId):
                    submission[key] = str(value)
                    
            submission_log = {
                "activity_id": str(submission["_id"]),
                "activity_type": ACTIVITY_TYPES["TEST_SUBMISSION"],
                "user_id": submission["user_id"],
                "timestamp": standardize_timestamp(submission.get("submitted_at")),
                "test_id": submission.get("test_id"),
                "study_guide_id": submission.get("study_guide_id"),
                "study_guide_title": submission.get("study_guide_title"),
                "score": submission.get("score"),
                "accuracy": submission.get("accuracy"),
                "questions_count": len(submission.get("questions", [])),
                "wrong_questions_count": len(submission.get("wrong_questions", [])),
                "raw_document": submission
            }
            study_guide_logs.append(submission_log)
        
        # Sort logs by timestamp
        study_guide_logs.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
        
        result[study_guide_id] = study_guide_logs
    
    return result

def export_logs_to_csv(logs: List[Dict[str, Any]]) -> StreamingResponse:
    """
    Convert log data to CSV format for export.
    
    Args:
        logs: List of standardized log entries
        
    Returns:
        A StreamingResponse with CSV data
    """
    # Create a simplified version of logs for CSV export (exclude raw_document)
    export_logs = []
    for log in logs:
        export_log = {k: v for k, v in log.items() if k != 'raw_document' and k != 'source_context'}
        export_logs.append(export_log)
    
    # Convert to pandas DataFrame
    df = pd.DataFrame(export_logs)
    
    # Convert to CSV
    stream = io.StringIO()
    df.to_csv(stream, index=False)
    
    # Create response
    response = StreamingResponse(iter([stream.getvalue()]), media_type="text/csv")
    response.headers["Content-Disposition"] = "attachment; filename=activity_logs.csv"
    
    return response

def export_logs_to_json(logs: List[Dict[str, Any]]) -> str:
    """Convert log data to JSON format for export."""
    return json_serialize({"logs": logs})

# MongoDB Aggregation Pipeline Functions

def get_user_activity_summary(user_id: str, days: int = 30) -> Dict[str, Any]:
    """
    Get summary of user activity using MongoDB aggregation pipeline.
    
    Args:
        user_id: User ID
        days: Number of days to look back
        
    Returns:
        Dictionary with activity summary
    """
    start_date = datetime.now(timezone.utc) - timedelta(days=days)
    
    # Aggregation pipeline for hints
    hint_pipeline = [
        {"$match": {"user_id": user_id, "created_at": {"$gte": start_date.isoformat()}}},
        {"$group": {"_id": None, "count": {"$sum": 1}}},
    ]
    
    # Aggregation pipeline for chat messages
    chat_pipeline = [
        {"$match": {"user_id": user_id, "updated_at": {"$gte": start_date.isoformat()}}},
        {"$project": {
            "_id": 1,
            "user_id": 1,
            "test_id": 1,
            "question_id": 1,
            "message_count": {"$size": {"$filter": {
                "input": "$history", 
                "as": "msg", 
                "cond": {"$eq": ["$$msg.role", "user"]}
            }}}
        }},
        {"$group": {"_id": None, "count": {"$sum": "$message_count"}}},
    ]
    
    # Aggregation pipeline for test submissions
    submission_pipeline = [
        {"$match": {"user_id": user_id, "submitted_at": {"$gte": start_date}}},
        {"$group": {
            "_id": None, 
            "count": {"$sum": 1},
            "avg_score": {"$avg": "$score"},
            "avg_accuracy": {"$avg": "$accuracy"},
        }},
    ]
    
    # Execute aggregations
    hint_results = list(db.hints.aggregate(hint_pipeline))
    chat_results = list(db.question_chat_histories.aggregate(chat_pipeline))
    submission_results = list(db.test_submissions.aggregate(submission_pipeline))
    
    # Process results
    hint_count = hint_results[0]["count"] if hint_results else 0
    chat_count = chat_results[0]["count"] if chat_results else 0
    submission_count = submission_results[0]["count"] if submission_results else 0
    avg_score = submission_results[0]["avg_score"] if submission_results else 0
    avg_accuracy = submission_results[0]["avg_accuracy"] if submission_results else 0
    
    return {
        "user_id": user_id,
        "period_days": days,
        "activity_summary": {
            "hint_requests": hint_count,
            "chat_messages": chat_count,
            "test_submissions": submission_count,
            "average_test_score": round(avg_score, 2),
            "average_test_accuracy": round(avg_accuracy, 2),
        }
    }

def get_daily_activity_counts(user_id: str, days: int = 30) -> Dict[str, List[Dict[str, Any]]]:
    """
    Get daily activity counts using MongoDB aggregation pipeline.
    
    Args:
        user_id: User ID
        days: Number of days to look back
        
    Returns:
        Dictionary with daily activity counts
    """
    start_date = datetime.now(timezone.utc) - timedelta(days=days)
    
    # Helper function to create date grouping stage
    def date_group_stage(date_field):
        return {
            "$group": {
                "_id": {
                    "year": {"$year": {"$dateFromString": {"dateString": f"${date_field}"}}},
                    "month": {"$month": {"$dateFromString": {"dateString": f"${date_field}"}}},
                    "day": {"$dayOfMonth": {"$dateFromString": {"dateString": f"${date_field}"}}}
                },
                "count": {"$sum": 1}
            }
        }
    
    # Aggregation pipeline for hints by day
    hint_pipeline = [
        {"$match": {"user_id": user_id, "created_at": {"$gte": start_date.isoformat()}}},
        date_group_stage("created_at"),
        {"$project": {
            "_id": 0,
            "date": {
                "$dateToString": {
                    "format": "%Y-%m-%d",
                    "date": {
                        "$dateFromParts": {
                            "year": "$_id.year",
                            "month": "$_id.month",
                            "day": "$_id.day"
                        }
                    }
                }
            },
            "count": 1
        }},
        {"$sort": {"date": 1}}
    ]
    
    # Aggregation pipeline for test submissions by day
    submission_pipeline = [
        {"$match": {"user_id": user_id, "submitted_at": {"$gte": start_date}}},
        {"$group": {
            "_id": {
                "year": {"$year": "$submitted_at"},
                "month": {"$month": "$submitted_at"},
                "day": {"$dayOfMonth": "$submitted_at"}
            },
            "count": {"$sum": 1}
        }},
        {"$project": {
            "_id": 0,
            "date": {
                "$dateToString": {
                    "format": "%Y-%m-%d",
                    "date": {
                        "$dateFromParts": {
                            "year": "$_id.year",
                            "month": "$_id.month",
                            "day": "$_id.day"
                        }
                    }
                }
            },
            "count": 1
        }},
        {"$sort": {"date": 1}}
    ]
    
    # Execute aggregations
    hint_results = list(db.hints.aggregate(hint_pipeline))
    submission_results = list(db.test_submissions.aggregate(submission_pipeline))
    
    # Generate all dates in range
    all_dates = []
    for i in range(days):
        date = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
        all_dates.append(date)
    all_dates.sort()
    
    # Create complete date series with zeros for missing dates
    hint_by_date = {date: 0 for date in all_dates}
    submission_by_date = {date: 0 for date in all_dates}
    
    # Fill in actual values
    for item in hint_results:
        if item["date"] in hint_by_date:
            hint_by_date[item["date"]] = item["count"]
    
    for item in submission_results:
        if item["date"] in submission_by_date:
            submission_by_date[item["date"]] = item["count"]
    
    # Format the results
    hint_series = [{"date": date, "count": count} for date, count in hint_by_date.items()]
    submission_series = [{"date": date, "count": count} for date, count in submission_by_date.items()]
    
    return {
        "user_id": user_id,
        "period_days": days,
        "daily_activity": {
            "hint_requests": hint_series,
            "test_submissions": submission_series
        }
    }

def get_study_guide_performance(study_guide_id: str) -> Dict[str, Any]:
    """
    Get performance metrics for a study guide using MongoDB aggregation pipeline.
    
    Args:
        study_guide_id: Study guide ID
        
    Returns:
        Dictionary with performance metrics
    """
    # Aggregation pipeline for study guide performance
    pipeline = [
        {"$match": {"study_guide_id": study_guide_id}},
        {"$group": {
            "_id": None,
            "total_submissions": {"$sum": 1},
            "avg_score": {"$avg": "$score"},
            "avg_accuracy": {"$avg": "$accuracy"},
            "min_score": {"$min": "$score"},
            "max_score": {"$max": "$score"},
            "user_count": {"$addToSet": "$user_id"}
        }},
        {"$project": {
            "_id": 0,
            "total_submissions": 1,
            "avg_score": 1,
            "avg_accuracy": 1,
            "min_score": 1,
            "max_score": 1,
            "unique_users": {"$size": "$user_count"}
        }}
    ]
    
    # Execute aggregation
    results = list(db.test_submissions.aggregate(pipeline))
    
    if not results:
        return {
            "study_guide_id": study_guide_id,
            "performance_metrics": None,
            "message": "No submissions found for this study guide"
        }
    
    return {
        "study_guide_id": study_guide_id,
        "performance_metrics": {
            "total_submissions": results[0]["total_submissions"],
            "unique_users": results[0]["unique_users"],
            "average_score": round(results[0]["avg_score"], 2),
            "average_accuracy": round(results[0]["avg_accuracy"], 2),
            "minimum_score": results[0]["min_score"],
            "maximum_score": results[0]["max_score"]
        }
    }

def get_question_difficulty_analysis(study_guide_id: str) -> Dict[str, Any]:
    """
    Analyze question difficulty for a study guide using MongoDB aggregation pipeline.
    
    Args:
        study_guide_id: Study guide ID
        
    Returns:
        Dictionary with question difficulty analysis
    """
    # First, unwind the questions array to analyze each question
    pipeline = [
        {"$match": {"study_guide_id": study_guide_id}},
        {"$unwind": "$questions"},
        {"$group": {
            "_id": "$questions.question_id",
            "question_text": {"$first": "$questions.question"},
            "total_attempts": {"$sum": 1},
            "correct_count": {
                "$sum": {"$cond": ["$questions.is_correct", 1, 0]}
            }
        }},
        {"$project": {
            "_id": 0,
            "question_id": "$_id",
            "question_text": 1,
            "total_attempts": 1,
            "correct_count": 1,
            "accuracy_rate": {
                "$round": [{"$multiply": [{"$divide": ["$correct_count", "$total_attempts"]}, 100]}, 2]
            },
            "difficulty_level": {
                "$switch": {
                    "branches": [
                        {"case": {"$gte": [{"$divide": ["$correct_count", "$total_attempts"]}, 0.8]}, "then": "Easy"},
                        {"case": {"$gte": [{"$divide": ["$correct_count", "$total_attempts"]}, 0.5]}, "then": "Medium"}
                    ],
                    "default": "Hard"
                }
            }
        }},
        {"$sort": {"accuracy_rate": 1}}  # Sort by difficulty (ascending accuracy rate)
    ]
    
    # Execute aggregation
    results = list(db.test_submissions.aggregate(pipeline))
    
    if not results:
        return {
            "study_guide_id": study_guide_id,
            "question_analysis": None,
            "message": "No questions found for this study guide"
        }
    
    # Calculate summary statistics
    question_count = len(results)
    easy_count = sum(1 for q in results if q["difficulty_level"] == "Easy")
    medium_count = sum(1 for q in results if q["difficulty_level"] == "Medium")
    hard_count = sum(1 for q in results if q["difficulty_level"] == "Hard")
    
    # Find the hardest and easiest questions
    hardest_questions = [q for q in results[:3]]  # Top 3 hardest
    easiest_questions = [q for q in results[-3:]]  # Top 3 easiest
    easiest_questions.reverse()  # Reverse to get highest accuracy first
    
    return {
        "study_guide_id": study_guide_id,
        "question_difficulty_summary": {
            "total_questions": question_count,
            "easy_questions": easy_count,
            "medium_questions": medium_count,
            "hard_questions": hard_count,
            "difficulty_distribution": {
                "easy_percentage": round(easy_count / question_count * 100, 2),
                "medium_percentage": round(medium_count / question_count * 100, 2),
                "hard_percentage": round(hard_count / question_count * 100, 2)
            }
        },
        "hardest_questions": hardest_questions,
        "easiest_questions": easiest_questions,
        "all_questions": results
    }

def get_user_profile(user_id: str) -> Dict[str, Any]:
    """
    Get a centralized user profile with all test submissions, adaptive tests, and study analytics.
    
    Args:
        user_id: ID of the user
        
    Returns:
        Dictionary containing comprehensive user data
    """
    # Get user information - looking for user_id field, not _id
    user = db.users.find_one({"supabase_id": user_id})
    if not user:
        # Removed the fallback check using _id as it was incorrect
        return None
    
    # Get standard test submissions
    test_submissions = list(db.test_submissions.find({"user_id": user_id}).sort("submitted_at", DESCENDING))
    
    # Process and normalize the test submissions
    normalized_submissions = []
    for submission in test_submissions:
        # Convert ObjectId to string
        submission_id = str(submission["_id"])
        
        # Process the questions to ensure consistency
        processed_questions = []
        for question in submission.get("questions", []):
            # Handle different question types
            if question.get("question_type") == "short_answer":
                # Short answer questions might have different fields
                processed_question = {
                    "question_id": question.get("question_id", ""),
                    "question": question.get("question", ""),
                    "question_type": "short_answer",
                    "user_answer_text": question.get("user_answer_text", ""),
                    "ideal_answer": question.get("ideal_answer", ""),
                    "is_correct": question.get("is_correct", False),
                    "judgment": question.get("judgment", 0),
                    "feedback": question.get("feedback", ""),
                    "reference_part": question.get("reference_part", ""),
                    "student_part": question.get("student_part", ""),
                    "notes": question.get("notes", ""),
                    "topic_id": question.get("topic_id", ""),
                    "topic_name": question.get("topic_name", ""),
                    "confidence_level": question.get("confidence_level", 0.0)
                }
            else:
                # Multiple choice or other question types
                processed_question = {
                    "question_id": question.get("question_id", ""),
                    "question": question.get("question", ""),
                    "question_type": question.get("question_type", "multiple_choice"),
                    "user_answer": question.get("user_answer", ""),
                    "correct_answer": question.get("correct_answer", ""),
                    "is_correct": question.get("is_correct", False),
                    "explanation": question.get("explanation", ""),
                    "notes": question.get("notes", ""),
                    "choices": question.get("choices", {}),
                    "topic_id": question.get("topic_id", ""),
                    "topic_name": question.get("topic_name", ""),
                    "confidence_level": question.get("confidence_level", 0.0)
                }
            
            processed_questions.append(processed_question)
        
        # Create a normalized submission
        normalized_submission = {
            "_id": submission_id,
            "user_id": submission.get("user_id", ""),
            "test_id": submission.get("test_id", ""),
            "study_guide_id": submission.get("study_guide_id", ""),
            "study_guide_title": submission.get("study_guide_title", ""),
            "questions": processed_questions,
            "score": submission.get("score", 0.0),
            "accuracy": submission.get("accuracy", 0.0),
            "total_questions": submission.get("total_questions", 0),
            "multiple_choice_count": submission.get("multiple_choice_count", 0),
            "short_answer_count": submission.get("short_answer_count", 0),
            "short_answer_correct": submission.get("short_answer_correct", 0),
            "time_taken": submission.get("time_taken", 0.0),
            "submitted_at": submission.get("submitted_at", datetime.now(timezone.utc)),
            "status": submission.get("status", "completed"),
            "wrong_questions": submission.get("wrong_questions", []),
            "section_title": submission.get("section_title"),
            "chapter_title": submission.get("chapter_title")
        }
        
        normalized_submissions.append(normalized_submission)
    
    # Get adaptive test submissions
    adaptive_tests = list(db.adaptive_tests.find({"user_id": user_id}).sort("submitted_at", DESCENDING))
    
    # Normalize adaptive test submissions
    normalized_adaptive_tests = []
    for test in adaptive_tests:
        test_id = str(test["_id"])
        
        # Process adaptive test questions
        processed_questions = []
        for question in test.get("questions", []):
            processed_question = {
                "question_id": question.get("question_id", ""),
                "question": question.get("question", ""),
                "question_type": question.get("question_type", "multiple_choice"),
                "user_answer": question.get("user_answer", ""),
                "correct_answer": question.get("correct_answer", ""),
                "is_correct": question.get("is_correct", False),
                "choices": question.get("choices", {})
            }
            processed_questions.append(processed_question)
        
        # Create normalized adaptive test
        normalized_test = {
            "_id": test_id,
            "user_id": test.get("user_id", ""),
            "practice_test_id": test.get("practice_test_id", ""),
            "study_guide_id": test.get("study_guide_id", ""),
            "chapter_title": test.get("chapter_title", ""),
            "score": test.get("score", 0.0),
            "accuracy": test.get("accuracy", 0.0),
            "total_questions": test.get("total_questions", 0),
            "time_taken": test.get("time_taken", 0.0),
            "questions": processed_questions,
            "submission_id": test.get("submission_id", ""),
            "submitted_at": test.get("submitted_at", datetime.now(timezone.utc))
        }
        
        normalized_adaptive_tests.append(normalized_test)
    
    # Calculate test analytics
    total_submissions = len(normalized_submissions)
    average_accuracy = 0
    average_confidence = 0
    
    if total_submissions > 0:
        accuracies = [sub.get("accuracy", 0) for sub in normalized_submissions]
        average_accuracy = sum(accuracies) / total_submissions
        
        # Calculate average confidence if available
        confidence_values = []
        for submission in normalized_submissions:
            for question in submission.get("questions", []):
                if "confidence_level" in question:
                    confidence_values.append(question["confidence_level"])
        
        if confidence_values:
            average_confidence = sum(confidence_values) / len(confidence_values)
    
    # Calculate study hours (time spent on tests)
    study_hours = 0
    # Loop through RAW standard test submissions (before normalization)
    for submission in test_submissions: # Use the original list fetched from DB
        # Iterate through the attempts array within each submission
        for attempt in submission.get("attempts", []):
            study_hours += attempt.get("time_taken", 0) / 3600  # Sum time_taken from each attempt
    
    # Loop through RAW adaptive test submissions (before normalization)
    for test in adaptive_tests: # Use the original list fetched from DB
        # Assume adaptive tests store time_taken at the root (adjust if needed)
        study_hours += test.get("time_taken", 0) / 3600
    
    # Create the centralized user profile
    user_profile = {
        "user_id": user_id,
        "email": user.get("email", ""),
        "test_submissions": normalized_submissions,
        "test_analytics": {
            "total_submissions": total_submissions,
            "average_accuracy": average_accuracy,
            "average_confidence": average_confidence
        },
        "adaptive_tests_submission": normalized_adaptive_tests,
        "study_hours": round(study_hours, 2)
    }
    
    return user_profile

def get_unique_users(require_activity: bool = True) -> List[Dict[str, Any]]:
    """
    Get a list of unique users.
    If require_activity is True, only returns users who have submitted at least one test.
    If require_activity is False, returns all registered non-anonymous users.
    Fetches details for each unique user from the users collection.
    """
    try:
        if require_activity:
            # --- Logic for Active Users (Existing Logic) --- 
            # Get distinct user_ids from test_submissions
            # Assuming user_id in test_submissions corresponds to supabase_id in users
            distinct_user_ids = db.test_submissions.distinct("user_id")
            
            # Filter out None, empty strings, and anonymous users
            valid_user_ids: Set[str] = { 
                uid for uid in distinct_user_ids 
                if uid and isinstance(uid, str) and not uid.startswith("anon_") 
            }
            
            if not valid_user_ids:
                return []
                
            print(f"Found {len(valid_user_ids)} unique, non-anonymous active user IDs with test submissions.")
            
            # Fetch user details for these IDs from the users collection
            # Query using supabase_id which we assume is stored in test_submissions.user_id
            query_filter = {"supabase_id": {"$in": list(valid_user_ids)}}
            found_ids_source = "submissions"

        else:
            # --- Logic for All Users --- 
            # Directly query the users collection for all non-null supabase_ids
            # We assume supabase_id signifies a registered user vs internal/other types
            query_filter = {
                "supabase_id": {"$exists": True, "$ne": None, "$not": {"$regex": "^anon_"}}
            }
            valid_user_ids = set() # Not strictly needed here, but helps structure
            found_ids_source = "users collection"
            print(f"Fetching all unique, non-anonymous users directly from users collection.")

        # --- Fetch and Format User Details (Common Logic) ---
        users_cursor = db.users.find(query_filter)
        
        unique_users_list = []
        found_ids = set()
        for user_doc in users_cursor:
            supabase_id = user_doc.get("supabase_id")
            if supabase_id:
                unique_users_list.append({
                    "user_id": str(user_doc.get("_id")), # MongoDB _id
                    "supabase_id": supabase_id,
                    "email": user_doc.get("email"),
                    "username": user_doc.get("username"),
                    "name": user_doc.get("name")
                })
                found_ids.add(supabase_id)
        
        # Log any IDs from submissions that weren't found (only if require_activity=True)
        if require_activity:
            missing_ids = valid_user_ids - found_ids
            if missing_ids:
                print(f"Could not find user details for {len(missing_ids)} user IDs found in {found_ids_source}: {list(missing_ids)}")
            
        return unique_users_list
        
    except Exception as e:
        # ... (keep existing error handling) ...
        return [] 

# --- New Function for Content Overview --- #
def get_content_overview() -> Dict[str, Union[int, List[str]]]:
    """
    Calculates overview statistics for study guides, tests, and questions,
    including their titles.

    Returns:
        Dictionary containing counts and titles for different content types.
    """
    try:
        # Count and get titles for study guides
        book_guides = list(db.study_guides.find({}, {"title": 1, "_id": 0}))
        slides_guides = list(db.study_guides_slides.find({}, {"title": 1, "_id": 0}))
        book_guide_count = len(book_guides)
        slides_guide_count = len(slides_guides)
        book_guide_titles = [g.get("title", "Untitled Book Guide") for g in book_guides]
        slides_guide_titles = [g.get("title", "Untitled Slides Guide") for g in slides_guides]


        # Count and get titles for unique practice tests
        practice_tests = list(db.practice_tests.find({}, {"section_title": 1, "_id": 0}))
        practice_test_count = len(practice_tests)
        practice_test_titles = [pt.get("section_title", "Untitled Practice Test") for pt in practice_tests]


        # Calculate total questions across all practice tests
        total_questions = 0
        pipeline = [
            {
                "$project": {
                    "mc_count": {"$size": {"$ifNull": ["$questions", []]}},
                    "sa_count": {"$size": {"$ifNull": ["$short_answer", []]}}
                }
            },
            {
                "$group": {
                    "_id": None,
                    "total_mc": {"$sum": "$mc_count"},
                    "total_sa": {"$sum": "$sa_count"}
                }
            }
        ]
        result = list(db.practice_tests.aggregate(pipeline))

        if result:
            total_questions = result[0].get("total_mc", 0) + result[0].get("total_sa", 0)

        return {
            "total_book_study_guides": book_guide_count,
            "total_slides_study_guides": slides_guide_count,
            "total_unique_practice_tests": practice_test_count,
            "total_questions": total_questions,
            "book_study_guide_titles": book_guide_titles,
            "slides_study_guide_titles": slides_guide_titles,
            "practice_test_titles": practice_test_titles
        }

    except Exception as e:
        # Log the error appropriately in a real application
        print(f"Error calculating content overview: {e}")
        # Return zeros or raise a specific exception
        return {
            "total_book_study_guides": 0,
            "total_slides_study_guides": 0,
            "total_unique_practice_tests": 0,
            "total_questions": 0,
            "book_study_guide_titles": [],
            "slides_study_guide_titles": [],
            "practice_test_titles": []
        } 

# --- New Function for Topic Completion Statistics --- #
def get_topic_completion_stats() -> Dict[str, Any]:
    """
    Calculates statistics on topic/section completion across all users.
    
    Returns:
        Dictionary containing topic completion statistics and users who completed all topics.
    """
    try:
        # Get all available topics/sections from study guides
        all_book_topics = {}
        all_slides_topics = {}
        
        # Get book study guide topics
        book_guides = list(db.study_guides.find({}))
        for guide in book_guides:
            guide_title = guide.get("title", "Untitled Guide")
            all_book_topics[guide_title] = []
            for chapter in guide.get("chapters", []):
                for section in chapter.get("sections", []):
                    section_title = section.get("title", "Untitled Section")
                    # Store as tuple (guide_id, section_title)
                    all_book_topics[guide_title].append((str(guide["_id"]), section_title))
        
        # Get slides study guide topics
        slides_guides = list(db.study_guides_slides.find({}))
        for guide in slides_guides:
            guide_title = guide.get("title", "Untitled Guide")
            all_slides_topics[guide_title] = []
            
            # Access the topics array directly from the guide document
            # Based on the structure in the sample data
            for topic in guide.get("topics", []):
                topic_title = topic.get("title", "Untitled Topic")
                # Store as tuple (guide_id, topic_title)
                all_slides_topics[guide_title].append((str(guide["_id"]), topic_title))
        
        # Calculate total available topics
        total_book_topics = sum(len(topics) for topics in all_book_topics.values())
        total_slides_topics = sum(len(topics) for topics in all_slides_topics.values())
        total_available_topics = total_book_topics + total_slides_topics
        
        # Get all mastered topics from test submissions
        completed_topics = {}  # user_id -> set of (guide_id, section_title) tuples
        completion_dates = {}  # user_id -> date of last completion
        
        # Query test submissions where mastered=True
        mastered_submissions = db.test_submissions.find({"mastered": True})
        
        for submission in mastered_submissions:
            user_id = submission.get("user_id")
            study_guide_id = submission.get("study_guide_id")
            section_title = submission.get("section_title")
            submitted_at = submission.get("submitted_at")
            
            if not user_id or not study_guide_id or not section_title:
                continue
                
            # Initialize user's completed topics set if not exists
            if user_id not in completed_topics:
                completed_topics[user_id] = set()
                
            # Add this topic to user's completed set
            completed_topics[user_id].add((study_guide_id, section_title))
            
            # Update completion date if this is more recent
            if user_id not in completion_dates or submitted_at > completion_dates[user_id]:
                completion_dates[user_id] = submitted_at
        
        # Count total completed topics across all users
        total_completed_topics = sum(len(topics) for topics in completed_topics.values())
        
        # Calculate completion by guide type
        completed_topics_by_book = {}
        completed_topics_by_slides = {}
        
        for guide_title, topics in all_book_topics.items():
            completed_count = 0
            for user_completed in completed_topics.values():
                for topic in topics:
                    if topic in user_completed:
                        completed_count += 1
            completed_topics_by_book[guide_title] = completed_count
        
        for guide_title, topics in all_slides_topics.items():
            completed_count = 0
            for user_completed in completed_topics.values():
                for topic in topics:
                    if topic in user_completed:
                        completed_count += 1
            completed_topics_by_slides[guide_title] = completed_count
        
        # Calculate completion rate
        completion_rate = 0
        if total_available_topics > 0:
            completion_rate = total_completed_topics / (total_available_topics * len(list(db.users.find())))
        
        # Find users who completed all topics
        all_topics = set()
        for topics in all_book_topics.values():
            all_topics.update(topics)
        for topics in all_slides_topics.values():
            all_topics.update(topics)
            
        users_completed_all = []
        users_completed_half = []
        per_user_completion = []
        
        # Get all users from users collection to include those with no completions
        all_users = list(db.users.find({}))
        user_lookup = {user.get("supabase_id"): user for user in all_users if user.get("supabase_id")}
        
        # Track users and their completion counts for finding top performers
        user_completion_tracking = []
        
        # Calculate per-user completion statistics
        for user_id, user_obj in user_lookup.items():
            completed_count = len(completed_topics.get(user_id, set()))
            completion_percentage = 0
            if len(all_topics) > 0:
                completion_percentage = (completed_count / len(all_topics)) * 100
                
            per_user_completion.append({
                "user_id": user_id,
                "email": user_obj.get("email"),
                "username": user_obj.get("username"),
                "completed_count": completed_count,
                "completion_percentage": round(completion_percentage, 2)
            })
            
            # Track users with at least one completed topic
            if completed_count > 0:
                user_completion_tracking.append({
                    "user_id": user_id,
                    "email": user_obj.get("email"),
                    "username": user_obj.get("username"),
                    "name": user_obj.get("name"),
                    "completion_date": completion_dates.get(user_id),
                    "topics_completed": completed_count,
                    "completion_percentage": round(completion_percentage, 2)
                })
                
        # Sort by completion count (highest first)
        per_user_completion.sort(key=lambda x: x["completed_count"], reverse=True)
        
        # Calculate half of total available topics
        half_topics_threshold = len(all_topics) / 2
        print(f"DEBUG - Half topics threshold: {half_topics_threshold}")
        print(f"DEBUG - Total available topics: {len(all_topics)}")
        
        # Find users who completed all topics or half of topics
        for user_id, topics in completed_topics.items():
            topic_count = len(topics)
            user = user_lookup.get(user_id)
            
            if topic_count == len(all_topics):  # User has completed all topics
                if user:
                    users_completed_all.append({
                        "user_id": user_id,
                        "email": user.get("email"),
                        "username": user.get("username"),
                        "name": user.get("name"),
                        "completion_date": completion_dates.get(user_id),
                        "topics_completed": topic_count
                    })
            elif topic_count >= half_topics_threshold and topic_count < len(all_topics):  # User has completed at least half, but not all
                if user:
                    users_completed_half.append({
                        "user_id": user_id,
                        "email": user.get("email"),
                        "username": user.get("username"),
                        "name": user.get("name"),
                        "completion_date": completion_dates.get(user_id),
                        "topics_completed": topic_count,
                        "completion_percentage": round((topic_count / len(all_topics)) * 100, 2)
                    })
        
        # If users_completed_half is empty, include the top performers
        if not users_completed_half and user_completion_tracking:
            # Sort by completion count
            user_completion_tracking.sort(key=lambda x: x["topics_completed"], reverse=True)
            
            # Get IDs of users already in completed_all to avoid duplicates
            completed_all_user_ids = {user["user_id"] for user in users_completed_all}
            
            # Add top 3 users to the half-completed list as long as they have completed at least one topic
            # and are not already in the completed_all list
            top_users_count = 0
            for user in user_completion_tracking:
                if user["user_id"] not in completed_all_user_ids and user["topics_completed"] > 0:
                    users_completed_half.append(user)
                    top_users_count += 1
                    if top_users_count >= 3:  # Limit to top 3 users
                        break
            
            print(f"DEBUG - Added {top_users_count} top performers to users_completed_half instead of leaving it empty")
        
        # Sort users_completed_half by topics_completed (highest first)
        users_completed_half.sort(key=lambda x: x["topics_completed"], reverse=True)
        
        print(f"DEBUG - Number of users in users_completed_all: {len(users_completed_all)}")
        print(f"DEBUG - Number of users in users_completed_half: {len(users_completed_half)}")
        if len(users_completed_half) > 0:
            print(f"DEBUG - First user in users_completed_half: {users_completed_half[0].get('email')} with {users_completed_half[0].get('topics_completed')} topics")
        
        return {
            "total_completed_topics": total_completed_topics,
            "total_available_topics": total_available_topics,
            "completion_rate": completion_rate,
            "completed_topics_by_book": completed_topics_by_book,
            "completed_topics_by_slides": completed_topics_by_slides,
            "users_completed_all": users_completed_all,
            "users_completed_half": users_completed_half,
            "per_user_completion": per_user_completion
        }
    
    except Exception as e:
        print(f"Error calculating topic completion statistics: {e}")
        # Return default values in case of error
        return {
            "total_completed_topics": 0,
            "total_available_topics": 0,
            "completion_rate": 0.0,
            "completed_topics_by_book": {},
            "completed_topics_by_slides": {},
            "users_completed_all": [],
            "users_completed_half": [],
            "per_user_completion": []
        } 