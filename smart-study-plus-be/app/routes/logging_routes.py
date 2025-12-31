from fastapi import APIRouter, HTTPException, Query, Response, Depends, status
from app.services.logging_service import (
    get_user_activity_logs,
    get_study_activity_for_guides,
    export_logs_to_csv,
    export_logs_to_json,
    get_user_activity_summary,
    get_daily_activity_counts,
    get_study_guide_performance,
    get_question_difficulty_analysis,
    get_user_profile,
    json_serialize,
    serialize_obj,
    ACTIVITY_TYPES,
    get_unique_users,
    get_content_overview,
    get_topic_completion_stats
)
from app.schemas.logging_schemas import (
    ActivityType,
    LogQueryParams,
    StudyGuideLogQueryParams,
    ExportFormat,
    LogExportRequest,
    StandardizedLogEntry,
    UserActivityLogsResponse,
    StudyGuideActivityLogsResponse,
    UserActivitySummaryResponse,
    UserDailyActivityResponse,
    StudyGuidePerformanceResponse,
    QuestionDifficultyResponse,
    AnalyticsDashboardResponse,
    UserProfileResponse,
    ContentOverviewResponse,
    ContentOverviewStats,
    TopicCompletionResponse,
    TopicCompletionStats
)
from typing import List, Optional, Dict, Any
from fastapi.responses import JSONResponse, StreamingResponse
from datetime import datetime, timedelta, timezone
import json
from fastapi.encoders import jsonable_encoder
from bson import ObjectId
import time
import asyncio
import logging

router = APIRouter()

# Provide available activity types
@router.get("/activity-types")
async def get_activity_types():
    """
    Return available activity types that can be used for filtering logs.
    """
    return {"activity_types": ACTIVITY_TYPES}

# User activity logs endpoint
@router.get("/user/{user_id}/activity", response_model=UserActivityLogsResponse)
async def user_activity_logs(
    user_id: str,
    start_date: Optional[str] = Query(None, description="Start date in ISO format (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date in ISO format (YYYY-MM-DD)"),
    activity_type: Optional[List[str]] = Query(None, description="Filter by activity type")
):
    """
    Get activity logs for a specific user with optional filtering.
    """
    try:
        activity_logs = get_user_activity_logs(
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
            activity_types=activity_type
        )
        
        return UserActivityLogsResponse(
            user_id=user_id,
            total_logs=len(activity_logs),
            logs=activity_logs
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving activity logs: {str(e)}")

# Study guide activity logs endpoint
@router.get("/study-guides/activity")
async def study_guide_activity_logs(
    guide_ids: List[str] = Query(..., description="List of study guide IDs to query"),
    start_date: Optional[str] = Query(None, description="Start date in ISO format (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date in ISO format (YYYY-MM-DD)")
):
    """
    Get activity logs for specific study guides.
    """
    try:
        activity_logs = get_study_activity_for_guides(
            study_guide_ids=guide_ids,
            start_date=start_date,
            end_date=end_date
        )
        
        # Properly serialize the response with our custom serializer
        json_data = json.loads(json_serialize({
            "study_guides": guide_ids,
            "activity_logs": activity_logs
        }))
        
        return json_data
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving study guide activity logs: {str(e)}")

# Export logs to CSV
@router.get("/user/{user_id}/export/csv")
async def export_user_logs_csv(
    user_id: str,
    start_date: Optional[str] = Query(None, description="Start date in ISO format (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date in ISO format (YYYY-MM-DD)"),
    activity_type: Optional[List[str]] = Query(None, description="Filter by activity type")
):
    """
    Export user activity logs to CSV format.
    """
    try:
        logs = get_user_activity_logs(
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
            activity_types=activity_type
        )
        
        if not logs:
            return JSONResponse(
                status_code=404,
                content={"message": "No logs found for the specified criteria"}
            )
        
        csv_response = export_logs_to_csv(logs)
        csv_response.headers["Content-Disposition"] = f"attachment; filename=user_{user_id}_logs.csv"
        
        return csv_response
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error exporting logs to CSV: {str(e)}")

# Export logs to JSON
@router.get("/user/{user_id}/export/json")
async def export_user_logs_json(
    user_id: str,
    start_date: Optional[str] = Query(None, description="Start date in ISO format (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date in ISO format (YYYY-MM-DD)"),
    activity_type: Optional[List[str]] = Query(None, description="Filter by activity type"),
    download: bool = Query(False, description="Whether to download as a file or return in response")
):
    """
    Export user activity logs to JSON format.
    """
    try:
        logs = get_user_activity_logs(
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
            activity_types=activity_type
        )
        
        if not logs:
            return JSONResponse(
                status_code=404,
                content={"message": "No logs found for the specified criteria"}
            )
        
        json_data = export_logs_to_json(logs)
        
        if download:
            # Return as downloadable file
            return Response(
                content=json_data,
                media_type="application/json",
                headers={"Content-Disposition": f"attachment; filename=user_{user_id}_logs.json"}
            )
        else:
            # Return as regular JSON response
            return json.loads(json_data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error exporting logs to JSON: {str(e)}")

# Analytics Endpoints (using aggregation pipeline)

@router.get("/analytics/user/{user_id}/summary", response_model=UserActivitySummaryResponse)
async def user_activity_summary(
    user_id: str,
    days: int = Query(30, description="Number of days to look back", ge=1, le=365)
):
    """
    Get summary of user activity using aggregation pipeline.
    """
    try:
        summary = get_user_activity_summary(user_id, days)
        return summary
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating activity summary: {str(e)}")

@router.get("/analytics/user/{user_id}/daily-activity", response_model=UserDailyActivityResponse)
async def user_daily_activity(
    user_id: str,
    days: int = Query(30, description="Number of days to look back", ge=1, le=365)
):
    """
    Get daily activity counts for a user.
    """
    try:
        daily_activity = get_daily_activity_counts(user_id, days)
        return daily_activity
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating daily activity counts: {str(e)}")

@router.get("/analytics/study-guide/{study_guide_id}/performance", response_model=StudyGuidePerformanceResponse)
async def study_guide_performance_metrics(study_guide_id: str):
    """
    Get performance metrics for a study guide.
    """
    try:
        performance = get_study_guide_performance(study_guide_id)
        return performance
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating study guide performance metrics: {str(e)}")

@router.get("/analytics/study-guide/{study_guide_id}/question-difficulty", response_model=QuestionDifficultyResponse)
async def question_difficulty_analysis(study_guide_id: str):
    """
    Analyze question difficulty for a study guide.
    """
    try:
        difficulty = get_question_difficulty_analysis(study_guide_id)
        return difficulty
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error analyzing question difficulty: {str(e)}")

# Bulk export endpoint for study guide data
@router.post("/study-guides/export/{format}")
async def export_study_guide_data(
    format: ExportFormat,
    request: StudyGuideLogQueryParams
):
    """
    Export activity data for multiple study guides in CSV or JSON format.
    """
    try:
        # Get logs for each study guide
        activity_logs = get_study_activity_for_guides(
            study_guide_ids=request.guide_ids,
            start_date=request.start_date,
            end_date=request.end_date
        )
        
        # Flatten the logs for export
        flattened_logs = []
        for guide_id, logs in activity_logs.items():
            for log in logs:
                log["study_guide_id"] = guide_id
                flattened_logs.append(log)
        
        if not flattened_logs:
            return JSONResponse(
                status_code=404,
                content={"message": "No logs found for the specified study guides"}
            )
        
        if format == ExportFormat.CSV:
            csv_response = export_logs_to_csv(flattened_logs)
            csv_response.headers["Content-Disposition"] = f"attachment; filename=study_guide_logs.csv"
            return csv_response
        else:  # JSON
            json_data = export_logs_to_json(flattened_logs)
            return Response(
                content=json_data,
                media_type="application/json",
                headers={"Content-Disposition": f"attachment; filename=study_guide_logs.json"}
            )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error exporting study guide data: {str(e)}")

# Aggregate analytics dashboard data
@router.get("/analytics/dashboard/{user_id}", response_model=AnalyticsDashboardResponse)
async def analytics_dashboard(
    user_id: str,
    days: int = Query(30, description="Number of days for activity data", ge=1, le=365)
):
    """
    Get comprehensive analytics dashboard data for a user.
    """
    try:
        # Get activity summary
        summary = get_user_activity_summary(user_id, days)
        
        # Get daily activity
        daily = get_daily_activity_counts(user_id, days)
        
        # Combine into a dashboard response
        return AnalyticsDashboardResponse(
            user_id=user_id,
            period_days=days,
            timestamp=datetime.now(timezone.utc).isoformat(),
            activity_summary=summary.get("activity_summary"),
            daily_activity=daily.get("daily_activity")
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating dashboard data: {str(e)}")

@router.get("/user/{user_id}/profile")
async def get_user_complete_profile(user_id: str):
    """
    Get a centralized user profile containing all test submissions, adaptive tests, and analytics.
    
    This endpoint aggregates data from multiple collections to provide a comprehensive
    view of the user's learning activity and performance.
    
    Args:
        user_id: The user ID to retrieve the profile for
        
    Returns:
        A comprehensive user profile with test submissions, analytics, and study metrics
    """
    try:
        profile = get_user_profile(user_id)
        if not profile:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"User with ID {user_id} not found"
            )
            
        # Use the custom JSON serializer to handle MongoDB types
        profile_json = json.loads(json_serialize(profile))
        return profile_json
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error retrieving user profile: {str(e)}"
        )

# --- New Endpoint for Unique Active Users --- #
@router.get("/analytics/unique-active-users")
async def get_unique_users_route(require_activity: bool = Query(True, description="If true, only return users with test submissions. If false, return all registered users.")):
    """
    Retrieves a list of unique users.
    By default, only includes users who have submitted at least one test.
    Set require_activity=false to include all registered users.
    """
    try:
        # Use the renamed service function
        unique_users = get_unique_users(require_activity=require_activity)
        return {
            "count": len(unique_users),
            "require_activity": require_activity, # Include the flag in response for clarity
            "users": unique_users
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving unique active users: {str(e)}") 

# --- New Endpoint for Content Overview --- #
@router.get("/analytics/content-overview", response_model=ContentOverviewResponse)
async def get_content_overview_stats():
    """
    Get overview statistics for learning content (guides, tests, questions).
    """
    try:
        stats_dict = get_content_overview() # Call the new service function
        stats = ContentOverviewStats(**stats_dict) # Create the Pydantic model instance
        return ContentOverviewResponse(
            message="Content overview statistics retrieved successfully.",
            stats=stats
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving content overview: {str(e)}")

# --- New Endpoint for Topic Completion Statistics --- #
@router.get("/analytics/topic-completions", response_model=TopicCompletionResponse)
async def get_topic_completion_statistics():
    """
    Get statistics on topic/section completion across all users.
    Returns the total number of completed topics and users who have completed all topics.
    """
    try:
        stats_dict = get_topic_completion_stats()
        stats = TopicCompletionStats(**stats_dict)
        return TopicCompletionResponse(
            message="Topic completion statistics retrieved successfully.",
            stats=stats
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving topic completion statistics: {str(e)}") 