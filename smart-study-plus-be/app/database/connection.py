from pymongo import MongoClient
import os

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
client = MongoClient(MONGO_URL)
db = client["frm_db"]

# Collections
users_collection = db["users"]
questions_collection = db["questions"]
tests_collection = db["tests"]
topics_collection = db["topics"]