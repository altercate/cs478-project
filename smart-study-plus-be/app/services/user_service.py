from fastapi import HTTPException
from app.database.connection import db
from app.schemas.user_schema import UserUpdate, UserResponse
from bson import ObjectId
import logging
import random
from typing import Dict, Any, List

logging.basicConfig(level=logging.DEBUG)

def _parse_mongodb_user(user: Dict[str, Any]) -> Dict[str, Any]:
    """Convert MongoDB user document to API response format"""
    return {
        "user_id": str(user["_id"]),
        "supabase_id": user.get("supabase_id", ""),
        "username": user.get("username", ""),
        "name": user.get("name", user.get("fullName", "")),
        "email": user["email"],
        "diagnostic_test_completed": user.get("diagnostic_test_completed", False),
        "study_log": user.get("study_log", []),
        "preferences": user.get("preferences", {"mode": "Learn", "ai_assistance": True})
    }

def get_all_users() -> List[UserResponse]:
    """Retrieve all users from the database"""
    try:
        users = db.users.find({})
        return [UserResponse(**_parse_mongodb_user(user)) for user in users]
    except Exception as e:
        logging.error(f"Error fetching users: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail="Error retrieving users from database"
        )

def get_user(user_id: str) -> UserResponse:
    try:
        # First try to find by MongoDB ObjectId
        try:
            user = db.users.find_one({"_id": ObjectId(user_id)})
        except (ValueError, TypeError):
            # If not a valid ObjectId, try to find by Supabase ID
            user = db.users.find_one({"supabase_id": user_id})
            
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        return UserResponse(**_parse_mongodb_user(user))
    except ValueError as e:
        # Try to find by Supabase ID if ObjectId conversion fails
        user = db.users.find_one({"supabase_id": user_id})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        return UserResponse(**_parse_mongodb_user(user))
    except Exception as e:
        logging.error(f"Error fetching user: {str(e)}")
        raise HTTPException(status_code=500, detail="Error fetching user information")

def update_user(user_id: str, update_data: UserUpdate) -> UserResponse:
    try:
        update_dict = {k: v for k, v in update_data.dict(exclude_unset=True).items() if v is not None}
        
        if not update_dict:
            raise HTTPException(status_code=400, detail="No valid update data provided")

        if "name" in update_dict:
            update_dict["fullName"] = update_dict["name"]

        if not db.users.find_one({"_id": ObjectId(user_id)}):
            raise HTTPException(status_code=404, detail="User not found")

        result = db.users.update_one(
            {"_id": ObjectId(user_id)},
            {"$set": update_dict}
        )

        if result.modified_count == 0:
            raise HTTPException(status_code=400, detail="No changes made")

        return get_user(user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail="Invalid user ID format")
    except HTTPException as e:
        raise e
    except Exception as e:
        logging.error(f"Error updating user: {str(e)}")
        raise HTTPException(status_code=500, detail="Error updating user information")

def save_user_note(user_id: str, question_id: str, note: str):
    """Save user notes in MongoDB."""
    try:
        user = db.users.find_one({"_id": ObjectId(user_id)})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        # Check if notes already exist
        notes = user.get("notes", {})
        notes[question_id] = note

        db.users.update_one(
            {"_id": ObjectId(user_id)}, 
            {"$set": {"notes": notes}}
        )

        return {"message": "Note saved successfully"}
    
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user ID format")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error saving note: {str(e)}")

def create_user_from_supabase(user_data: Dict[str, Any]) -> UserResponse:
    """Create a new user from Supabase authentication data"""
    try:
        # Check if user already exists with this supabase_id
        existing_user = db.users.find_one({"supabase_id": user_data["supabase_id"]})
        if existing_user:
            # User already exists, return the existing user
            return UserResponse(**_parse_mongodb_user(existing_user))
        
        # Generate a username if not provided
        if "username" not in user_data or not user_data["username"]:
            # Generate a random username based on email or a random string
            email_prefix = user_data["email"].split('@')[0] if "@" in user_data["email"] else ""
            random_suffix = ''.join([str(random.randint(0, 9)) for _ in range(4)])
            user_data["username"] = f"{email_prefix}_{random_suffix}"
            
            # Check if username already exists
            while db.users.find_one({"username": user_data["username"]}):
                random_suffix = ''.join([str(random.randint(0, 9)) for _ in range(4)])
                user_data["username"] = f"{email_prefix}_{random_suffix}"
        
        # Create new user document - explicitly set user_id to supabase_id to satisfy unique constraint
        new_user = {
            "user_id": user_data["supabase_id"],  # Explicitly set user_id to be the same as supabase_id
            "supabase_id": user_data["supabase_id"],
            "email": user_data["email"],
            "username": user_data["username"],
            "name": user_data.get("name", ""),
            "created_at": user_data.get("created_at"),
            "diagnostic_test_completed": False,
            "study_log": [],
            "preferences": {"mode": "Learn", "ai_assistance": True}
        }
        
        # Insert into users collection
        result = db.users.insert_one(new_user)
        new_user["_id"] = result.inserted_id
        
        # Create learning profile for the user
        learning_profile = {
            "user_id": user_data["supabase_id"],  # Use supabase_id as user_id in learning profile
            "ai_chat_interactions": [],
            "performance_summary": {
                "total_tests": 0,
                "average_score": 0,
                "average_accuracy": 0,
                "most_recent_test_date": None
            },
            "weak_areas": [],
            "weekly_progress": []
        }
        
        # Check if learning profile already exists
        existing_profile = db.user_learning_profiles.find_one({"user_id": user_data["supabase_id"]})
        if not existing_profile:
            # Insert learning profile only if it doesn't exist
            db.user_learning_profiles.insert_one(learning_profile)
            logging.info(f"Created learning profile for user with Supabase ID: {user_data['supabase_id']}")
        else:
            logging.info(f"Learning profile already exists for user with Supabase ID: {user_data['supabase_id']}")
        
        return UserResponse(**_parse_mongodb_user(new_user))
    except Exception as e:
        logging.error(f"Error creating user: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"Error creating user: {str(e)}"
        )