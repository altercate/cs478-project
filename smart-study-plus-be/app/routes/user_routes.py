from fastapi import APIRouter, Depends, HTTPException, Request
from app.schemas.user_schema import (
    UserResponse,
    UserUpdate,
    SessionStart,
    SessionEnd,
    SessionResponse,
    UserCreate,
    ClaimSessionsRequest,
)
from app.services.user_service import (
    get_user,
    update_user,
    get_all_users,
    save_user_note,
)
from app.utils.messages import (
    USER_NOT_FOUND,
    NO_DATA_AVAILABLE,
    NO_STUDY_HOURS,
    NO_TEST_DATA,
    INSUFFICIENT_DATA,
    PROGRESS_UPDATE,
    AUTH_FAILED,
    SESSION_START_FAILED,
    SESSION_END_FAILED,
    SESSION_NOT_FOUND,
)
from typing import List, Optional
import uuid
from datetime import datetime, timezone, timedelta
from app.database.connection import db
from bson import ObjectId
import logging
import traceback
import asyncio
import time
from app.routes.study_guide_routes import get_all_study_guides

# Set up logging with more detailed format
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/session/start")
async def start_session(session_data: SessionStart):
    """Start a user session."""
    session_id = None
    user_id = None

    try:
        logger.info(f"Starting session with data: {session_data}")

        # Get user ID from request, handling potential None/empty values
        raw_user_id = session_data.user_id
        user_id = raw_user_id if raw_user_id else f"anon_{str(uuid.uuid4())[:8]}"

        logger.info(
            f"Using user_id: {user_id} (raw: {raw_user_id}, type: {type(raw_user_id)})"
        )

        # Generate a new session ID
        session_id = str(uuid.uuid4())
        session_start = datetime.now(timezone.utc)

        # Create the session document step by step to avoid type conversion issues
        session_doc = {
            "session_id": session_id,
            "session_start": session_start.isoformat(),
            "session_end": None,
            "duration_seconds": 0,
            "device": session_data.device,
            "user_id": str(user_id),  # Force string conversion
            "is_anonymous": user_id.startswith("anon_") if user_id else True,
        }

        logger.info(f"Inserting session document: {session_doc}")

        # Insert the session into the database
        result = db.user_sessions.insert_one(session_doc)

        if not result.acknowledged:
            logger.error(f"Failed to insert session: {result}")
            raise Exception("Failed to insert session document")

        # Verify the session was inserted properly
        inserted_session = db.user_sessions.find_one({"session_id": session_id})
        logger.info(f"Inserted session verified: {inserted_session}")

        # Check if the user_id was stored correctly
        stored_user_id = inserted_session.get("user_id")
        if stored_user_id != str(user_id):
            logger.error(f"user_id mismatch! Expected {user_id}, got {stored_user_id}")
            # Try to fix it with an update
            update_result = db.user_sessions.update_one(
                {"session_id": session_id}, {"$set": {"user_id": str(user_id)}}
            )
            logger.info(
                f"Fixed user_id for session {session_id}, modified count: {update_result.modified_count}"
            )

            # Re-verify the fix
            fixed_session = db.user_sessions.find_one({"session_id": session_id})
            logger.info(f"After fix - user_id: {fixed_session.get('user_id')}")

        # Prepare response data - always include user_id
        response_data = {
            "session_id": session_id,
            "session_start": session_start.isoformat(),
            "user_id": str(user_id),  # Explicitly include user_id in response
        }

        logger.info(f"Session started successfully: {response_data}")
        return response_data

    except Exception as e:
        error_traceback = traceback.format_exc()
        logger.error(f"Error starting session: {str(e)}\n{error_traceback}")
        # Include partial data in error response to aid debugging
        return {
            "error": f"Failed to start session: {str(e)}",
            "user_id": str(user_id) if user_id else None,
            "session_id": session_id if session_id else None,
        }


@router.post("/session/end", response_model=SessionResponse)
async def end_session(request: Request, session_data: SessionEnd = None, user_id: Optional[str] = None, session_id: Optional[str] = None):
    """End the user session."""
    try:
        # Handle cases where session data comes through query params (for beacon API)
        if session_id and not session_data:
            logger.info(f"Ending session from beacon API, session_id: {session_id}")
            session_data = SessionEnd(session_id=session_id)
        elif not session_data:
            # Try to get session_id from direct request body for navigator.sendBeacon
            request_body = await request.json()
            if isinstance(request_body, dict) and "session_id" in request_body:
                session_id = request_body["session_id"]
                session_data = SessionEnd(session_id=session_id)
                logger.info(f"Parsed session_id {session_id} from request body")
        
        if not session_data or not session_data.session_id:
            logger.warning("No session ID provided")
            return {
                "error": "No session ID provided",
                "message": "Session end failed: No session ID",
                "status_code": 400,
            }

        logger.info(
            f"Ending session with ID: {session_data.session_id}, user_id: {user_id}"
        )

        # Build query with flexible user_id matching
        query = {"session_id": session_data.session_id, "session_end": None}

        # Only add user_id to query if provided
        if user_id:
            query["user_id"] = user_id

        logger.info(f"Searching for session with query: {query}")
        session = db.user_sessions.find_one(query)

        if not session:
            logger.warning(f"Session not found: {session_data.session_id}")
            return {
                "error": "Session not found",
                "message": SESSION_NOT_FOUND,
                "status_code": 404,
            }

        session_end = datetime.now(timezone.utc)
        try:
            session_start = datetime.fromisoformat(
                session["session_start"].replace("Z", "+00:00")
            )
        except (ValueError, TypeError) as e:
            logger.error(
                f"Error parsing session start time: {e}, raw value: {session['session_start']}"
            )
            session_start = (
                datetime.fromisoformat(session["session_start"])
                if isinstance(session["session_start"], str)
                else session["session_start"]
            )

        duration_seconds = int((session_end - session_start).total_seconds())
        logger.info(f"Session duration: {duration_seconds} seconds")

        update_result = db.user_sessions.update_one(
            {"session_id": session_data.session_id},
            {
                "$set": {
                    "session_end": session_end.isoformat(),
                    "duration_seconds": duration_seconds,
                }
            },
        )

        logger.info(
            f"Updated session end result: {update_result.modified_count} document(s) modified"
        )

        # Create a new dict with all session data plus updates
        session_response = dict(session)
        session_response.update(
            {"session_end": session_end, "duration_seconds": duration_seconds}
        )

        # Convert ObjectId to string for JSON response
        if "_id" in session_response:
            session_response["_id"] = str(session_response["_id"])

        return SessionResponse(**session_response)
    except Exception as e:
        error_traceback = traceback.format_exc()
        logger.error(f"Error ending session: {str(e)}\n{error_traceback}")
        return {
            "error": "Session end failed",
            "message": SESSION_END_FAILED,
            "details": str(e),
            "status_code": 500,
        }


def cleanup_stale_sessions(user_id: str = None):
    """Clean up stale sessions (ongoing sessions that are over 24 hours old)."""
    try:
        # Calculate the cutoff time (24 hours ago)
        cutoff_time = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        
        # Build query for stale sessions
        query = {
            "session_end": None,  # Session is still ongoing
            "session_start": {"$lt": cutoff_time}  # Started more than 24 hours ago
        }
        
        # Add user_id to query if provided
        if user_id:
            query["user_id"] = user_id
            
        logger.info(f"Cleaning up stale sessions with query: {query}")
        
        # Find stale sessions
        stale_sessions = list(db.user_sessions.find(query))
        logger.info(f"Found {len(stale_sessions)} stale sessions to clean up")
        
        # End each stale session
        for session in stale_sessions:
            session_id = session["session_id"]
            session_start_str = session["session_start"]
            
            # Parse session start time
            try:
                if isinstance(session_start_str, str):
                    session_start = datetime.fromisoformat(
                        session_start_str.replace("Z", "+00:00")
                    )
                else:
                    session_start = session_start_str
                    
                # Set session end time to 24 hours after start
                session_end = session_start + timedelta(hours=24)
                
                # Calculate duration (24 hours in seconds)
                duration_seconds = 24 * 60 * 60
                
                # Update the session
                db.user_sessions.update_one(
                    {"session_id": session_id},
                    {
                        "$set": {
                            "session_end": session_end.isoformat(),
                            "duration_seconds": duration_seconds,
                            "auto_closed": True
                        }
                    }
                )
                
                logger.info(f"Auto-closed stale session {session_id} with duration of 24 hours")
                
            except Exception as e:
                logger.error(f"Error closing stale session {session_id}: {str(e)}")
                
        return len(stale_sessions)
    except Exception as e:
        logger.error(f"Error in cleanup_stale_sessions: {str(e)}")
        return 0


@router.get("/study-hours/{user_id}")
async def get_study_hours(
    user_id: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    include_ongoing: bool = True,
    aggregate_by: Optional[str] = None,
    include_anonymous: bool = True,
):
    """Get study hours for a user."""
    try:
        logger.info(
            f"Study hours request - user_id: {user_id}, include_ongoing: {include_ongoing}, include_anonymous: {include_anonymous}"
        )
        
        # Clean up any stale sessions first
        stale_sessions_cleaned = cleanup_stale_sessions(user_id)
        if stale_sessions_cleaned > 0:
            logger.info(f"Cleaned up {stale_sessions_cleaned} stale sessions for user {user_id}")

        # Base query for user sessions - include both string and ObjectId possibilities
        user_query = {
            "$or": [
                {"user_id": user_id},
                {"user_id": {"$eq": user_id}},
                {
                    "user_id": {"$regex": f"^{user_id}$", "$options": "i"}
                },  # Case-insensitive exact match
            ]
        }

        if include_anonymous:
            user_query["$or"].extend(
                [{"user_id": None}, {"user_id": "null"}, {"user_id": ""}]
            )
            logger.info("Including anonymous sessions in query")

        # Log the actual query being used
        logger.info(f"Session query: {user_query}")

        # Check for any sessions with detailed logging
        all_sessions = list(db.user_sessions.find(user_query))
        logger.info(f"Found {len(all_sessions)} total sessions")

        if not all_sessions:
            logger.info(f"No sessions found for query: {user_query}")
            
            return {
                "user_id": user_id,
                "total_hours": 0,
                "message": NO_STUDY_HOURS,
                "debug_info": {
                    "query": str(user_query),
                    "include_anonymous": include_anonymous,
                    "session_count": 0,
                },
            }

        if len(all_sessions) > 0:
            logger.info("Sample session details:")
            sample = all_sessions[0]
            logger.info(f"- Session ID: {sample.get('session_id')}")
            logger.info(f"- User ID: {sample.get('user_id')}")
            logger.info(f"- Start: {sample.get('session_start')}")
            logger.info(f"- End: {sample.get('session_end')}")
            logger.info(f"- Duration: {sample.get('duration_seconds')} seconds")

        # Calculate completed sessions total
        completed_seconds = 0
        completed_sessions = [
            s for s in all_sessions if s.get("session_end") is not None
        ]
        logger.info(f"Found {len(completed_sessions)} completed sessions")

        for session in completed_sessions:
            duration = session.get("duration_seconds", 0)
            if duration > 0:
                completed_seconds += duration
                logger.debug(
                    f"Added {duration} seconds from session {session.get('session_id')}"
                )

        # Handle ongoing session
        ongoing_seconds = 0
        has_ongoing_session = False

        if include_ongoing:
            ongoing_sessions = [
                s
                for s in all_sessions
                if s.get("session_end") is None and s.get("session_start") is not None
            ]

            if ongoing_sessions:
                latest_ongoing = ongoing_sessions[-1]  # Get the most recent
                has_ongoing_session = True
                logger.info(
                    f"Found ongoing session: {latest_ongoing.get('session_id')}"
                )

                try:
                    session_start_str = latest_ongoing["session_start"]
                    # Handle different date formats
                    if isinstance(session_start_str, str):
                        session_start = datetime.fromisoformat(
                            session_start_str.replace("Z", "+00:00")
                        )
                    else:
                        session_start = session_start_str

                    current_time = datetime.now(timezone.utc)
                    ongoing_seconds = int(
                        (current_time - session_start).total_seconds()
                    )

                    logger.info(f"Ongoing session duration: {ongoing_seconds} seconds")

                    if ongoing_seconds > 24 * 3600:  # Cap at 24 hours
                        ongoing_seconds = 24 * 3600
                        logger.warning(f"Capped unreasonably long ongoing session")
                except Exception as e:
                    logger.error(f"Error calculating ongoing session time: {str(e)}")
                    ongoing_seconds = 0

        # Calculate total hours
        total_seconds = completed_seconds + ongoing_seconds
        total_hours = round(total_seconds / 3600, 2)

        response = {
            "user_id": user_id,
            "total_hours": total_hours,
            "completed_hours": round(completed_seconds / 3600, 2),
            "ongoing_hours": round(ongoing_seconds / 3600, 2)
            if ongoing_seconds > 0
            else 0,
            "has_ongoing_session": has_ongoing_session,
            "message": PROGRESS_UPDATE(total_hours)
            if total_hours > 0
            else NO_STUDY_HOURS,
            "debug_info": {
                "query": str(user_query),
                "total_sessions": len(all_sessions),
                "completed_sessions": len(completed_sessions),
                "has_ongoing": has_ongoing_session,
                "ongoing_seconds": ongoing_seconds if has_ongoing_session else 0,
            },
        }

        logger.info(f"Study hours response: {response}")
        return response

    except Exception as e:
        error_traceback = traceback.format_exc()
        logger.error(
            f"Unhandled exception in get_study_hours: {str(e)}\n{error_traceback}"
        )
        return {
            "user_id": user_id,
            "total_hours": 0,
            "message": f"Error calculating study hours: {str(e)}",
            "debug_info": {"error": str(e)},
        }


@router.get("/test-analytics/{user_id}")
async def get_test_analytics(user_id: str):
    """Retrieve test analytics for a user."""
    try:
        logger.info(f"Getting test analytics for user: {user_id}")
        latest_submission = db.test_submissions.find_one(
            {"user_id": user_id}, sort=[("submitted_at", -1)]
        )

        if not latest_submission:
            logger.info(f"No test submissions found for user: {user_id}")
            return {
                "user_id": user_id,
                "total_tests": 0,
                "average_score": 0.0,
                "average_accuracy": 0.0,
                "recent_wrong_questions": [],
                "weekly_progress": [],
                "latest_test": None,
                "message": NO_TEST_DATA,
            }

        # remove `_id` field before storing (MongoDB ObjectId cannot be stored as JSON)
        latest_submission_copy = dict(latest_submission)
        latest_submission_copy.pop("_id", None)

        db.test_analytics.update_one(
            {"user_id": user_id},
            {"$set": {"latest_test": latest_submission_copy}},
            upsert=True,
        )

        # get the latest test submission
        analytics = db.test_analytics.find_one(
            {"user_id": str(user_id)}, {"_id": 0}
        )  # Ensure user_id is a string

        if not analytics:
            logger.info(
                f"No test analytics found for user: {user_id}, using latest submission"
            )
            return {
                "user_id": user_id,
                "total_tests": 0,
                "average_score": 0.0,
                "average_accuracy": 0.0,
                "recent_wrong_questions": [],
                "weekly_progress": [],
                "latest_test": latest_submission_copy,
                "message": "No analytics data available, but latest test is stored.",
            }

        logger.info(f"Test analytics found for user: {user_id}")
        return analytics

    except Exception as e:
        error_traceback = traceback.format_exc()
        logger.error(f"Error retrieving test analytics: {str(e)}\n{error_traceback}")
        return {
            "user_id": user_id,
            "error": f"Error retrieving test analytics: {str(e)}",
            "total_tests": 0,
            "average_score": 0.0,
            "average_accuracy": 0.0,
            "recent_wrong_questions": [],
            "weekly_progress": [],
            "latest_test": None,
            "message": f"Error retrieving test analytics: {str(e)}",
        }


@router.get("/test-analytics/all/{user_id}")
async def get_all_study_guide_analytics(user_id: str):
    """
    Retrieve test analytics for a user across ALL study guides they have taken tests for.
    """
    try:
        logger.info(f"Retrieving all study guide analytics for user {user_id}")

        # Get all study guide IDs this user has submitted tests for
        study_guide_ids = db.test_submissions.distinct(
            "study_guide_id", {"user_id": user_id}
        )

        logger.info(f"Found {len(study_guide_ids)} study guides with test submissions for user {user_id}")

        if not study_guide_ids:
            return {
                "user_id": user_id,
                "study_guides": [],
                "message": "No test data available for any study guide.",
            }

        # Get study guide titles for context
        study_guide_info = {}
        for sg_id in study_guide_ids:
            try:
                # Try to get the study guide information for context
                sg_obj_id = sg_id
                if not isinstance(sg_id, ObjectId):
                    try:
                        if len(sg_id) == 24:  # Valid ObjectId
                            sg_obj_id = ObjectId(sg_id)
                    except (ValueError, TypeError):
                        pass

                # Try both string and ObjectId formats to find the study guide
                study_guide = db.study_guides.find_one(
                    {"_id": sg_obj_id}
                ) or db.study_guides.find_one({"_id": sg_id})

                if study_guide:
                    study_guide_info[sg_id] = {
                        "title": study_guide.get("title", "Unknown Study Guide"),
                        "description": study_guide.get("description", ""),
                    }
                else:
                    # Backup: look for any submission that has this study guide ID and get title
                    submission = db.test_submissions.find_one({"study_guide_id": sg_id, "user_id": user_id})
                    if submission and "study_guide_title" in submission:
                        study_guide_info[sg_id] = {
                            "title": submission["study_guide_title"],
                            "description": "",
                        }
                    else:
                        study_guide_info[sg_id] = {
                            "title": f"Study Guide {sg_id}",
                            "description": "",
                        }
            except Exception as e:
                logger.error(f"Error getting study guide info for {sg_id}: {str(e)}")
                study_guide_info[sg_id] = {
                    "title": f"Study Guide {sg_id}",
                    "description": "",
                }

        # Find cached analytics for all study guides
        analytics_list = []
        for sg_id in study_guide_ids:
            # Try to get analytics from the cache - ENSURE USER_ID FILTERING
            analytics = db.study_guide_analytics.find_one(
                {"user_id": user_id, "study_guide_id": sg_id}
            )

            if not analytics:
                # If not found in cache, compute it now
                logger.info(
                    f"No cached analytics found for {sg_id}, triggering computation for user {user_id}"
                )
                from app.routes.study_guide_routes import update_study_guide_analytics

                update_study_guide_analytics(user_id, sg_id)

                # Try to retrieve the newly computed analytics - ENSURE USER_ID FILTERING
                analytics = db.study_guide_analytics.find_one(
                    {"user_id": user_id, "study_guide_id": sg_id}
                )

                if not analytics:
                    # If still not found, compute basic metrics from test submissions
                    submissions = list(
                        db.test_submissions.find(
                            {"user_id": user_id, "study_guide_id": sg_id}
                        )
                    )

                    if submissions:
                        total_tests = len(submissions)
                        avg_score = round(
                            sum(sub["score"] for sub in submissions) / total_tests, 2
                        )
                        avg_accuracy = round(
                            sum(sub["accuracy"] for sub in submissions) / total_tests, 2
                        )
                        latest_test = max(submissions, key=lambda x: x["submitted_at"])

                        # Clean _id from latest test
                        latest_test_copy = dict(latest_test)
                        if "_id" in latest_test_copy:
                            latest_test_copy["_id"] = str(latest_test_copy["_id"])

                        # Check if this is a slide-based guide by looking at practice tests
                        is_slides_guide = False
                        practice_test = db.practice_tests.find_one({"study_guide_id": sg_id})
                        if practice_test and practice_test.get("guide_type") == "slides":
                            is_slides_guide = True
                            logger.info(f"Detected slides-based guide: {sg_id}")

                        analytics = {
                            "user_id": user_id,
                            "study_guide_id": sg_id,
                            "total_tests": total_tests,
                            "average_score": avg_score,
                            "average_accuracy": avg_accuracy,
                            "latest_test": latest_test_copy,
                            "recent_wrong_questions": [],
                            "weekly_progress": [],
                            "computed_on_the_fly": True,
                            "guide_type": "slides" if is_slides_guide else "regular"
                        }

            if analytics:
                # Clean _id and add study guide title
                if "_id" in analytics:
                    analytics["_id"] = str(analytics["_id"])

                # Add study guide information if missing
                if (
                    "study_guide_title" not in analytics
                    or not analytics["study_guide_title"]
                ):
                    analytics["study_guide_title"] = study_guide_info.get(
                        sg_id, {}
                    ).get("title", f"Study Guide {sg_id}")

                if "study_guide_description" not in analytics or not analytics.get(
                    "study_guide_description"
                ):
                    analytics["study_guide_description"] = study_guide_info.get(
                        sg_id, {}
                    ).get("description", "")

                analytics_list.append(analytics)

        # Sort analytics by most recent test
        analytics_list.sort(
            key=lambda x: x.get("latest_test", {}).get(
                "submitted_at", "1970-01-01T00:00:00Z"
            ),
            reverse=True,
        )

        return {
            "user_id": user_id,
            "study_guides": analytics_list,
            "total_study_guides": len(analytics_list),
        }

    except Exception as e:
        logger.error(f"Error retrieving all study guide analytics: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"Error retrieving all study guide analytics: {str(e)}",
        )


@router.get("/test-analytics/{user_id}/{study_guide_id}")
async def get_study_guide_analytics(user_id: str, study_guide_id: str):
    """
    Retrieve test analytics for a user **specific to a study guide**.
    """
    try:
        logger.info(
            f"Retrieving analytics for user {user_id} and study guide {study_guide_id}"
        )

        # Try to convert study_guide_id to ObjectId if it's a valid MongoDB ObjectId
        study_guide_id_query = study_guide_id
        try:
            if len(study_guide_id) == 24:  # Check if it could be a valid ObjectId
                study_guide_id_query = ObjectId(study_guide_id)
        except (ValueError, TypeError):
            pass  # If conversion fails, use the original string

        # First check the study_guide_analytics collection (using both string and ObjectId versions if applicable)
        cached_analytics = None

        # Check for string version - ENSURE USER_ID IS INCLUDED IN QUERY
        cached_analytics = db.study_guide_analytics.find_one(
            {"user_id": user_id, "study_guide_id": study_guide_id}
        )

        # If not found and we have an ObjectId, check that version - ENSURE USER_ID IS INCLUDED IN QUERY
        if not cached_analytics and isinstance(study_guide_id_query, ObjectId):
            cached_analytics = db.study_guide_analytics.find_one(
                {"user_id": user_id, "study_guide_id": str(study_guide_id_query)}
            )

        if cached_analytics:
            logger.info(
                f"Found cached analytics for user {user_id} and study guide {study_guide_id}"
            )
            # Format the cached analytics response
            if "_id" in cached_analytics:
                cached_analytics.pop("_id")

            # Try to find study guide title if not already present
            if "study_guide_title" not in cached_analytics:
                try:
                    # First check regular study guides
                    study_guide = db.study_guides.find_one(
                        {"_id": study_guide_id_query}
                    )
                    if study_guide and "title" in study_guide:
                        cached_analytics["study_guide_title"] = study_guide["title"]
                    else:
                        # Then check slides-based study guides
                        slides_guide = db.study_guides_slides.find_one(
                            {"_id": study_guide_id_query}
                        )
                        if slides_guide and "title" in slides_guide:
                            cached_analytics["study_guide_title"] = slides_guide["title"]
                            cached_analytics["guide_type"] = "slides"
                except Exception as e:
                    logger.warning(f"Could not find study guide title: {e}")

            return cached_analytics

        # If not found in cache, search for test submissions directly
        logger.info(f"No cached analytics found, searching test submissions directly")
        
        # ENSURE USER_ID IS INCLUDED IN QUERY - Fix by adding consistent user_id filter
        study_guide_submissions = list(
            db.test_submissions.find(
                {
                    "user_id": user_id,  # Ensure user_id is included
                    "$or": [
                        {"study_guide_id": study_guide_id},
                        {"study_guide_id": str(study_guide_id_query)},
                    ],
                }
            )
        )

        logger.info(f"Found {len(study_guide_submissions)} test submissions for user {user_id}")

        if not study_guide_submissions:
            # Try to force a recomputation
            logger.info(f"No test submissions found, attempting to force recomputation")
            from app.routes.study_guide_routes import update_study_guide_analytics

            update_study_guide_analytics(user_id, study_guide_id)

            # Check if analytics were updated
            updated_analytics = db.study_guide_analytics.find_one(
                {"user_id": user_id, "study_guide_id": study_guide_id}
            )

            if updated_analytics:
                logger.info(
                    f"Successfully updated analytics for user {user_id} and study guide {study_guide_id}"
                )
                if "_id" in updated_analytics:
                    updated_analytics.pop("_id")
                return updated_analytics

            # If still nothing, check for all study guides this user has worked with
            all_study_guide_ids = db.test_submissions.distinct(
                "study_guide_id", {"user_id": user_id}
            )
            logger.info(
                f"User has worked with the following study guides: {all_study_guide_ids}"
            )

            # Check if this specific guide is a slides guide
            is_slides_guide = False
            practice_test = db.practice_tests.find_one({"study_guide_id": study_guide_id, "guide_type": "slides"})
            if practice_test:
                is_slides_guide = True
                logger.info(f"Study guide {study_guide_id} is a slides-based guide")

            return {
                "user_id": user_id,
                "study_guide_id": study_guide_id,
                "total_tests": 0,
                "average_score": 0.0,
                "average_accuracy": 0.0,
                "recent_wrong_questions": [],
                "weekly_progress": [],
                "latest_test": None,
                "guide_type": "slides" if is_slides_guide else "regular",
                "message": (
                    "No test data available for this study guide. "
                    "User has data for study guides: {}".format(
                        ", ".join(all_study_guide_ids)
                        if all_study_guide_ids
                        else "none"
                    )
                ),
            }

        # Find study guide title
        study_guide_title = None
        try:
            study_guide = db.study_guides.find_one({"_id": study_guide_id_query})
            if study_guide and "title" in study_guide:
                study_guide_title = study_guide["title"]
        except Exception as e:
            logger.warning(f"Error finding study guide title: {str(e)}")

        # Found submissions, compute metrics
        total_tests = len(study_guide_submissions)
        total_score = sum(sub["score"] for sub in study_guide_submissions)
        total_accuracy = sum(sub["accuracy"] for sub in study_guide_submissions)

        avg_score = round(total_score / total_tests, 2)
        avg_accuracy = round(total_accuracy / total_tests, 2)

        # Get latest test submission for this study guide
        latest_test = max(study_guide_submissions, key=lambda x: x["submitted_at"])

        # Extract wrong questions from the latest test
        recent_wrong_questions = []
        for q in latest_test["questions"]:
            if not q["is_correct"]:
                user_answer_text = q.get("user_answer_text", "Unknown Answer")
                correct_answer_text = q.get("correct_answer_text", "Unknown Answer")

                # Fetch correct answer choices if missing
                if (
                    user_answer_text == "Unknown Answer"
                    or correct_answer_text == "Unknown Answer"
                ):
                    practice_test = db.practice_tests.find_one(
                        {"practice_test_id": latest_test["test_id"]}
                    )
                    if practice_test:
                        question_mapping = {
                            qt["question"]: qt["choices"]
                            for qt in practice_test["questions"]
                        }
                        if q["question"] in question_mapping:
                            user_answer_text = question_mapping[q["question"]].get(
                                q["user_answer"], "Unknown Answer"
                            )
                            correct_answer_text = question_mapping[q["question"]].get(
                                q["correct_answer"], "Unknown Answer"
                            )

                recent_wrong_questions.append(
                    {
                        "question_id": q["question_id"],
                        "question": q["question"],
                        "user_choice": q["user_answer"],
                        "correct_answer": q["correct_answer"],
                        "user_answer_text": user_answer_text,
                        "correct_answer_text": correct_answer_text,
                        "wrong_count": 1,
                    }
                )

        # Find persistent weak areas across all submissions for this study guide
        all_wrong_questions = {}
        for submission in study_guide_submissions:
            for q in submission["questions"]:
                if not q["is_correct"]:
                    question_key = q["question"]  # Use the question text as the key

                    if question_key in all_wrong_questions:
                        all_wrong_questions[question_key]["wrong_count"] += 1
                    else:
                        user_answer_text = q.get("user_answer_text", "Unknown Answer")
                        correct_answer_text = q.get(
                            "correct_answer_text", "Unknown Answer"
                        )

                        # Fallback: Fetch from practice_tests if missing
                        if (
                            user_answer_text == "Unknown Answer"
                            or correct_answer_text == "Unknown Answer"
                        ):
                            practice_test = db.practice_tests.find_one(
                                {"practice_test_id": submission["test_id"]}
                            )
                            if practice_test:
                                question_mapping = {
                                    qt["question"]: qt["choices"]
                                    for qt in practice_test["questions"]
                                }
                                if q["question"] in question_mapping:
                                    user_answer_text = question_mapping[
                                        q["question"]
                                    ].get(q["user_answer"], "Unknown Answer")
                                    correct_answer_text = question_mapping[
                                        q["question"]
                                    ].get(q["correct_answer"], "Unknown Answer")

                        all_wrong_questions[question_key] = {
                            "question_id": q["question_id"],
                            "question": q["question"],
                            "user_choice": q["user_answer"],
                            "correct_answer": q["correct_answer"],
                            "user_answer_text": user_answer_text,
                            "correct_answer_text": correct_answer_text,
                            "wrong_count": 1,
                        }

        # Sort by wrong count (descending) to get the most problematic questions
        sorted_weak_areas = sorted(
            all_wrong_questions.values(), key=lambda x: x["wrong_count"], reverse=True
        )[
            :5
        ]  # Get top 5 weak areas

        # Calculate weekly progress
        current_week = datetime.now(timezone.utc) - timedelta(
            days=datetime.now(timezone.utc).weekday()
        )
        weekly_progress = [
            {"week_start": current_week.isoformat(), "average_accuracy": avg_accuracy}
        ]

        # Format latest test for response (clean _id and other MongoDB-specific fields)
        latest_test_copy = dict(latest_test)
        if "_id" in latest_test_copy:
            latest_test_copy["_id"] = str(latest_test_copy["_id"])

        # Update persistent analytics in the database for this user-study guide combination
        # Detect if this is a slides-based guide
        is_slides_guide = False
        try:
            # Check if any practice tests for this guide are marked as slides
            slides_test = db.practice_tests.find_one({"study_guide_id": study_guide_id, "guide_type": "slides"})
            if slides_test:
                is_slides_guide = True
                logger.info(f"Detected study guide {study_guide_id} as slides-based guide")
        except Exception as e:
            logger.warning(f"Error checking if guide is slides-based: {str(e)}")

        # Store with the original study_guide_id format that was requested
        analytics_data = {
            "user_id": user_id,
            "study_guide_id": study_guide_id,
            "study_guide_title": study_guide_title,
            "total_tests": total_tests,
            "average_score": avg_score,
            "average_accuracy": avg_accuracy,
            "recent_wrong_questions": sorted_weak_areas,
            "weekly_progress": weekly_progress,
            "latest_test": latest_test_copy,
            "last_updated": datetime.now(timezone.utc).isoformat(),
            "guide_type": "slides" if is_slides_guide else "regular"
        }

        db.study_guide_analytics.update_one(
            {"user_id": user_id, "study_guide_id": study_guide_id},
            {"$set": analytics_data},
            upsert=True,
        )

        logger.info(
            f"Successfully computed and updated analytics for user {user_id} and study guide {study_guide_id}"
        )

        # Return the analytics
        return analytics_data

    except Exception as e:
        logger.error(f"Error retrieving study guide analytics: {str(e)}")
        raise HTTPException(
            status_code=500, detail="Error retrieving study guide analytics: " + str(e)
        )


@router.get("/auth-status", tags=["user"], summary="Check authentication status", description="Checks if a user is authenticated based on their Supabase ID", response_description="Authentication status and user information")
async def check_auth_status(user_id: Optional[str] = None):
    """Check authentication status."""
    try:
        logger.info(f"Auth status check for user_id: {user_id}")

        if not user_id:
            logger.warning("No user_id provided to auth-status endpoint")
            return {
                "authenticated": False,
                "message": USER_NOT_FOUND,
                "debug": "No user_id provided",
            }

        # Check if user exists in the database by Supabase ID
        logger.info(f"Searching for user with supabase_id: {user_id}")
        user = db.users.find_one({"supabase_id": user_id})

        if not user:
            logger.warning(f"User not found with supabase_id: {user_id}")
            return {
                "authenticated": False,
                "message": USER_NOT_FOUND,
                "debug": f"No user found with supabase_id: {user_id}",
            }

        logger.info(f"User found: {user.get('username')}")
        return {
            "authenticated": True,
            "user_id": str(user["_id"]),
            "supabase_id": user_id,
            "username": user.get("username", ""),
            "email": user.get("email", ""),
            "display_name": user.get("name", ""),
        }
    except Exception as e:
        error_traceback = traceback.format_exc()
        logger.error(f"Auth status check error: {str(e)}\n{error_traceback}")
        return {
            "authenticated": False,
            "message": f"Error checking authentication status: {str(e)}",
            "debug": {
                "error": str(e),
                "user_id_provided": user_id,
                "traceback": error_traceback,
            },
        }


@router.get("/test-create", tags=["user"])
async def test_create_user():
    """Test endpoint to verify the user creation API is accessible."""
    logger.info("Test create user endpoint called")
    return {"message": "User creation API is working"}


@router.post("/create", response_model=UserResponse, tags=["user"], summary="Create a new user", description="Creates a new user in the database with the provided information", response_description="Created user information", include_in_schema=True)
async def create_user(user_data: UserCreate):
    """
    Create a new user in the database.
    
    This endpoint creates a new user with the provided information or returns an existing user if one is found with the same Supabase ID.
    
    - **user_data**: User information including Supabase ID, username, email, and name
    
    Returns the created or existing user information.
    """
    try:
        logger.info(f"========== CREATE USER API CALLED ==========")
        logger.info(f"Headers received for create_user: REQUEST_RECEIVED")
        logger.info(f"Request body for create_user: {user_data.dict()}")
        
        # Check if user already exists with this supabase_id or username
        existing_by_supabase = db.users.find_one({"supabase_id": user_data.supabase_id})
        existing_by_username = None

        if user_data.username:
            existing_by_username = db.users.find_one({"username": user_data.username})
            logger.info(f"Username check result: {existing_by_username is not None}")

        if existing_by_supabase:
            # User already exists with this supabase ID
            logger.info(
                f"User already exists with supabase_id: {user_data.supabase_id}, id: {existing_by_supabase.get('_id')}"
            )

            # Check if user has a learning profile, create one if not
            existing_profile = db.user_learning_profiles.find_one({"user_id": user_data.supabase_id})
            if not existing_profile:
                logger.info(f"Creating missing learning profile for existing user: {user_data.supabase_id}")
                learning_profile = {
                    "user_id": user_data.supabase_id,
                    "ai_chat_interactions": [],
                    "performance_summary": {
                        "total_tests": 0,
                        "average_score": 0,
                        "average_accuracy": 0,
                        "most_recent_test_date": None,
                    },
                    "weak_areas": [],
                    "weekly_progress": [],
                }
                try:
                    profile_result = db.user_learning_profiles.insert_one(learning_profile)
                    logger.info(f"Created missing learning profile, acknowledged: {profile_result.acknowledged}, inserted_id: {profile_result.inserted_id}")
                except Exception as e:
                    logger.error(f"Failed to create learning profile for existing user: {str(e)}")

            # Prepare existing user response with proper field handling
            user_response = {
                "user_id": str(existing_by_supabase.get("_id")),
                "supabase_id": existing_by_supabase.get("supabase_id"),
                "email": existing_by_supabase.get("email"),
                "username": existing_by_supabase.get("username", ""),
                "name": existing_by_supabase.get("name", ""),
                "created_at": existing_by_supabase.get("created_at"),
                "diagnostic_test_completed": existing_by_supabase.get(
                    "diagnostic_test_completed", False
                ),
                "study_log": existing_by_supabase.get("study_log", []),
                "preferences": existing_by_supabase.get(
                    "preferences", {"mode": "Learn", "ai_assistance": True}
                ),
            }

            return user_response

        if existing_by_username:
            # Username is already taken
            error_msg = f"Username '{user_data.username}' is already taken"
            logger.warning(error_msg)
            raise HTTPException(status_code=409, detail=error_msg)

        # Format data for MongoDB insertion
        user_dict = user_data.dict()

        # Add created_at if not provided
        if not user_dict.get("created_at"):
            user_dict["created_at"] = datetime.now(timezone.utc).isoformat()

        # Add additional fields for new users
        user_dict["diagnostic_test_completed"] = False
        user_dict["study_log"] = []
        user_dict["preferences"] = {"mode": "Learn", "ai_assistance": True}

        # Insert user document
        result = db.users.insert_one(user_dict)

        if not result.acknowledged:
            logger.error(f"MongoDB failed to acknowledge document insertion: {result}")
            raise HTTPException(status_code=500, detail="Failed to create user")

        # Get the created user
        user_id = result.inserted_id
        user = db.users.find_one({"_id": user_id})

        if not user:
            logger.error(f"User created but not found in database, ID: {user_id}")
            raise HTTPException(
                status_code=404, detail="User created but not found in database"
            )

        logger.info(f"User created successfully: {user.get('username')}")

        # Create learning profile for the user - ensure this uses supabase_id consistently
        learning_profile = {
            "user_id": user_data.supabase_id,  # Use supabase_id consistently for user_id
            "ai_chat_interactions": [],
            "performance_summary": {
                "total_tests": 0,
                "average_score": 0,
                "average_accuracy": 0,
                "most_recent_test_date": None,
            },
            "weak_areas": [],
            "weekly_progress": [],
        }

        # Check if profile already exists before creating
        existing_profile = db.user_learning_profiles.find_one({"user_id": user_data.supabase_id})
        if existing_profile:
            logger.info(f"Learning profile already exists for user {user_data.supabase_id}, profile_id: {existing_profile.get('_id')}")
        else:
            # Insert learning profile
            try:
                profile_result = db.user_learning_profiles.insert_one(learning_profile)
                logger.info(
                    f"Created learning profile for user with Supabase ID: {user_data.supabase_id}, acknowledged: {profile_result.acknowledged}, inserted_id: {profile_result.inserted_id}"
                )
            except Exception as e:
                logger.error(f"Failed to create learning profile for new user: {str(e)}")

        # Return user data
        return {
            "user_id": str(user.get("_id")),
            "supabase_id": user.get("supabase_id"),
            "email": user.get("email"),
            "username": user.get("username", ""),
            "name": user.get("name", ""),
            "created_at": user.get("created_at"),
            "diagnostic_test_completed": user.get("diagnostic_test_completed", False),
            "study_log": user.get("study_log", []),
            "preferences": user.get(
                "preferences", {"mode": "Learn", "ai_assistance": True}
            ),
        }

    except HTTPException as e:
        # Re-raise HTTP exceptions
        raise e
    except Exception as e:
        error_traceback = traceback.format_exc()
        logger.error(f"Error creating user: {str(e)}\n{error_traceback}")
        raise HTTPException(status_code=500, detail=f"Server error: {str(e)}")


@router.post("/claim-sessions")
async def claim_anonymous_sessions(request: ClaimSessionsRequest):
    """
    Claim anonymous sessions (with user_id=null) for a specific user.
    If session_ids is provided, only claim those specific sessions.
    Otherwise, claim all anonymous sessions for this user.
    """
    try:
        user_id = request.user_id
        session_ids = request.session_ids

        query = {"user_id": None}

        # If specific session IDs are provided, only claim those
        if session_ids and len(session_ids) > 0:
            query["session_id"] = {"$in": session_ids}

        # Find all matching anonymous sessions
        anonymous_sessions = list(db.user_sessions.find(query))

        if not anonymous_sessions:
            return {
                "success": False,
                "message": "No anonymous sessions found to claim",
                "claimed_count": 0,
            }

        # Update the sessions to assign them to this user
        result = db.user_sessions.update_many(
            query,
            {
                "$set": {
                    "user_id": user_id,
                    "is_anonymous": False,
                    "claimed_at": datetime.now(timezone.utc).isoformat(),
                }
            },
        )

        # Clear any cached study time analytics for this user
        db.user_time_analytics.delete_many({"user_id": user_id})

        return {
            "success": True,
            "message": f"Successfully claimed {result.modified_count} anonymous sessions",
            "claimed_count": result.modified_count,
            "session_ids": [s["session_id"] for s in anonymous_sessions],
        }
    except Exception as e:
        logger.error(f"Error claiming anonymous sessions: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Error claiming anonymous sessions: {str(e)}"
        )


@router.get("/all", response_model=List[UserResponse])
async def list_all_users():
    return get_all_users()


@router.get("/{user_id}", response_model=UserResponse)
async def get_user_info(user_id: str):
    user = get_user(user_id)
    if not user:
        return {"user_id": user_id, "message": NO_DATA_AVAILABLE}
    return user


@router.put("/{user_id}", response_model=UserResponse)
async def update_user_info(user_id: str, update_data: UserUpdate):
    return update_user(user_id, update_data)


@router.post("/notes")
async def save_note(question_id: str, note: str, user_id: str):
    """Save a user's note for a question."""
    return save_user_note(user_id, question_id, note)


@router.post("/admin/cleanup-sessions")
async def admin_cleanup_sessions():
    """Admin endpoint to clean up all stale sessions across all users."""
    try:
        stale_sessions_cleaned = cleanup_stale_sessions()
        return {
            "success": True,
            "stale_sessions_cleaned": stale_sessions_cleaned,
            "message": f"Successfully cleaned up {stale_sessions_cleaned} stale sessions"
        }
    except Exception as e:
        logger.error(f"Error in admin cleanup sessions: {str(e)}")
        return {
            "success": False,
            "error": str(e),
            "message": "Failed to clean up stale sessions"
        }


@router.get("/dashboard-data/{user_id}")
async def get_dashboard_data(user_id: str, start_date: Optional[str] = None, 
                            end_date: Optional[str] = None, include_ongoing: bool = True,
                            aggregate_by: Optional[str] = "week", include_anonymous: bool = False):
    """
    Get all data needed for the dashboard in one request:
    - Topic mastery data
    - Calculated total testing time (replaces study hours)
    - Test analytics
    - Guide analytics
    - Study guides
    """
    try:
        logger.info(f"Retrieving consolidated dashboard data for user {user_id}")
        start_time = time.time()
        
        # We need to import from mastery_routes here to avoid circular imports
        from app.routes.mastery_routes import get_user_topic_mastery
        
        # Call the function directly instead of creating a task since it's not async
        mastery_data = get_user_topic_mastery(user_id)
        
        # Fetch submissions to calculate total testing time
        submissions = list(db.test_submissions.find({"user_id": user_id}))
        total_testing_seconds = 0
        for sub in submissions:
            for attempt in sub.get("attempts", []):
                total_testing_seconds += attempt.get("time_taken", 0)
        
        total_testing_hours = round(total_testing_seconds / 3600, 2)
        
        # Construct the object formerly known as study_hours
        testing_time_data = {
            "total_hours": total_testing_hours
            # Removed other session-based fields
        }
        
        # Fetch other data asynchronously
        test_analytics, guide_analytics, study_guides = await asyncio.gather(
            get_test_analytics(user_id),
            get_all_study_guide_analytics(user_id),
            get_all_study_guides()
        )
        
        elapsed_time = time.time() - start_time
        logger.info(f"Dashboard data retrieval completed in {elapsed_time:.2f} seconds")
        
        return {
            "topic_mastery": mastery_data,
            "study_hours": testing_time_data, # Use the new testing time calculation
            "test_analytics": test_analytics,
            "guide_analytics": guide_analytics.get("study_guides", []),
            "study_guides": study_guides.get("study_guides", [])
        }
    except Exception as e:
        logger.error(f"Error getting dashboard data: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error getting dashboard data: {str(e)}")


@router.get("/api/user/dashboard-data/{user_id}")
async def get_dashboard_data(
    user_id: str,
    request: Request,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    include_ongoing: bool = True,
    aggregate_by: str = "day",
    include_anonymous: bool = False,
):
    """
    Get all dashboard data for a user in a single request.
    
    This endpoint consolidates multiple API calls into a single request to improve frontend performance.
    It fetches topic mastery data, study hours, test analytics, guide analytics, and study guides.
    
    Parameters:
    - user_id: The ID of the user
    - start_date: Optional start date for filtering study hours data (ISO format)
    - end_date: Optional end date for filtering study hours data (ISO format)
    - include_ongoing: Whether to include ongoing sessions in study hours data
    - aggregate_by: How to aggregate study hours data ("day", "week", or "month")
    - include_anonymous: Whether to include anonymous sessions in study hours data
    
    Returns:
    - A consolidated response containing all the requested data types
    """
    try:
        start_time = time.time()
        logger.info(f"Fetching dashboard data for user {user_id}")
        
        # Import the function here to avoid circular imports
        from app.routes.mastery_routes import get_user_topic_mastery
        
        # Set up the options for the study hours endpoint
        options = {
            "start_date": start_date,
            "end_date": end_date,
            "include_ongoing": include_ongoing,
            "aggregate_by": aggregate_by,
            "include_anonymous": include_anonymous
        }
        
        # Fetch all data in parallel using asyncio.gather
        # For get_user_topic_mastery, we need to call it directly since it's not async
        mastery_data = get_user_topic_mastery(user_id)
        
        # Other functions are async, so we can gather them
        study_hours, test_analytics, guide_analytics, study_guides = await asyncio.gather(
            get_study_hours(user_id, request, **options),
            get_test_analytics(user_id, request),
            get_all_study_guide_analytics(user_id, request),
            get_all_study_guides(request)
        )
        
        # Compile the response
        response = {
            "topic_mastery": mastery_data,
            "study_hours": study_hours,
            "test_analytics": test_analytics,
            "guide_analytics": guide_analytics.get("study_guides", []),
            "study_guides": [
                {"study_guide_id": guide["_id"], "title": guide["title"]}
                for guide in study_guides
            ]
        }
        
        logger.info(f"Dashboard data fetched successfully in {time.time() - start_time:.2f} seconds")
        return response
        
    except Exception as e:
        logger.error(f"Error fetching dashboard data: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to fetch dashboard data: {str(e)}"
        )
