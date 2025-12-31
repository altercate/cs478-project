from pymongo import MongoClient
from datetime import datetime, timedelta, timezone
import os

# 🔹 MongoDB Connection
MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
client = MongoClient(MONGO_URL)
db = client["frm_db"]

def reset_test_analytics():
    """
    Reset the test analytics collection and recalculate all analytics from test_submissions.
    Ensures accurate stats even when test submissions are deleted.
    """
    print("🔄 Resetting test analytics...")

    # Fetch all user IDs from test_submissions
    user_ids = db.test_submissions.distinct("user_id")

    for user_id in user_ids:
        print(f"🔹 Processing analytics for user: {user_id}")

        # Fetch all test submissions for this user
        test_submissions = list(db.test_submissions.find({"user_id": user_id}))

        if not test_submissions:
            print(f"⚠️ No test submissions found for user {user_id}. Resetting analytics.")
            db.test_analytics.update_one(
                {"user_id": user_id},
                {"$set": {
                    "total_tests": 0,
                    "average_score": 0.0,
                    "average_accuracy": 0.0,
                    "recent_wrong_questions": [],
                    "weekly_progress": [],
                    "latest_test": None
                }},
                upsert=True
            )
            continue

        # Compute new analytics
        total_tests = len(test_submissions)
        total_score = sum(sub["score"] for sub in test_submissions)
        total_accuracy = sum(sub["accuracy"] for sub in test_submissions)

        new_avg_score = round(total_score / total_tests, 2)
        new_avg_accuracy = round(total_accuracy / total_tests, 2)

        # Get latest test submission
        latest_test = max(test_submissions, key=lambda x: x["submitted_at"])
        latest_test.pop("_id", None)  # Remove MongoDB ObjectId

        # Extract recent wrong questions from the latest test (max 5)
        recent_wrong_questions = []
        for q in latest_test["questions"]:
            if not q["is_correct"]:
                user_answer_text = q.get("user_answer_text", "Unknown Answer")
                correct_answer_text = q.get("correct_answer_text", "Unknown Answer")

                # Fetch answer choices from practice_tests if missing
                if user_answer_text == "Unknown Answer" or correct_answer_text == "Unknown Answer":
                    practice_test = db.practice_tests.find_one({"practice_test_id": latest_test["test_id"]})
                    if practice_test:
                        question_mapping = {qt["question"]: qt["choices"] for qt in practice_test["questions"]}
                        if q["question"] in question_mapping:
                            user_answer_text = question_mapping[q["question"]].get(q["user_answer"], "Unknown Answer")
                            correct_answer_text = question_mapping[q["question"]].get(q["correct_answer"], "Unknown Answer")

                recent_wrong_questions.append({
                    "question_id": q["question_id"],
                    "question": q["question"],
                    "user_choice": q["user_answer"],
                    "correct_answer": q["correct_answer"],
                    "user_answer_text": user_answer_text,
                    "correct_answer_text": correct_answer_text,
                    "wrong_count": 1
                })

        # Limit to last 5 wrong questions
        recent_wrong_questions = recent_wrong_questions[:5]

        # Get start of current week
        current_week = datetime.now(timezone.utc) - timedelta(days=datetime.now(timezone.utc).weekday())

        # Prepare weekly progress entry
        weekly_progress = [
            {"week_start": current_week.isoformat(), "average_accuracy": new_avg_accuracy}
        ]

        # 🔹 Update test analytics document
        db.test_analytics.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "total_tests": total_tests,
                    "average_score": new_avg_score,
                    "average_accuracy": new_avg_accuracy,
                    "recent_wrong_questions": recent_wrong_questions,
                    "weekly_progress": weekly_progress,
                    "latest_test": latest_test
                }
            },
            upsert=True
        )

        print(f"✅ Updated analytics for user {user_id}")

    print("🎯 Test analytics reset and updated successfully!")

if __name__ == "__main__":
    reset_test_analytics()