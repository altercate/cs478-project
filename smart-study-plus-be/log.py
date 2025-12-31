from pymongo import MongoClient
import datetime
import os

MONGO_URL = os.getenv("MONGO_URL", "mongodb://admin:password@be-mongo-1:27017/frm_db")
client = MongoClient(MONGO_URL)
db = client["frm_db"]

def update_user_profile(user_id):
    """
    Aggregates test analytics, progress, and AI chat interactions into a single user profile.
    """
    # Fetch user analytics
    analytics = db.test_analytics.find_one({"user_id": user_id})
    
    # Fetch latest submissions
    submissions = list(db.test_submissions.find({"user_id": user_id}))
    
    # Fetch AI chat interactions
    ai_chats = list(db.question_chat_histories.find({"user_id": user_id}))

    # Calculate key statistics
    total_tests = len(submissions)
    average_score = sum(sub["score"] for sub in submissions) / total_tests if total_tests > 0 else 0
    average_accuracy = sum(sub["accuracy"] for sub in submissions) / total_tests if total_tests > 0 else 0
    last_test_date = max(sub["submitted_at"] for sub in submissions) if submissions else None

    # Identify weak areas (most incorrect questions)
    weak_areas = analytics.get("recent_wrong_questions", []) if analytics else []

    # AI chat interactions count
    ai_chat_summary = [
        {
            "test_id": chat["test_id"],
            "question_id": chat["question_id"],
            "message_count": len(chat["history"]),
            "last_interaction": chat["updated_at"]
        }
        for chat in ai_chats
    ]

    # Construct the profile document
    profile_data = {
        "user_id": user_id,
        "performance_summary": {
            "total_tests": total_tests,
            "average_score": round(average_score, 2),
            "average_accuracy": round(average_accuracy, 2),
            "most_recent_test_date": last_test_date
        },
        "weak_areas": weak_areas,
        "progress_tracking": analytics.get("progress", {}),
        "weekly_progress": analytics.get("weekly_progress", []),
        "ai_chat_interactions": ai_chat_summary
    }

    # Update or insert
    db.user_learning_profiles.update_one(
        {"user_id": user_id}, {"$set": profile_data}, upsert=True
    )

    print(f"Updated user profile for {user_id}")

# Run for all users
if __name__ == "__main__":
    user_ids = db.test_submissions.distinct("user_id")
    for user_id in user_ids:
        update_user_profile(user_id)