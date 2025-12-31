import os
import json
from pathlib import Path
from colivara_py import ColiVara
from openai import OpenAI
from app.database.connection import db  
from fastapi.encoders import jsonable_encoder
from bson import ObjectId
import sys
import importlib.util
from datetime import datetime, timezone
import uuid
import logging
from typing import Optional, List, Dict

# Setup logger
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# # Load API Keys
# rag_client = ColiVara(api_key=os.environ.get("COLIVARA_API_KEY"))
# llm_client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

# # Import the existing study guide generation code
# # Path to the study_guide_slides_fixed.py file
# study_guide_module_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 
#                                       "study_guide_slides_fixed.py")

# # Import the module dynamically
# spec = importlib.util.spec_from_file_location("study_guide_slides_fixed", study_guide_module_path)    
# study_guide_module = importlib.util.module_from_spec(spec)
# sys.modules["study_guide_module"] = study_guide_module
# spec.loader.exec_module(study_guide_module)

# # Now we can use the functions from the module
# generate_quiz_from_slides = study_guide_module.generate_quiz_from_slides
# extract_text_from_slides = study_guide_module.extract_text_from_slides
# generate_quizzes_for_topics = study_guide_module.generate_quizzes_for_topics
# get_existing_document = study_guide_module.get_existing_document

# def get_existing_document(collection_name: str, file_name: str):
#     """Retrieves an existing document from ColiVara by filename."""
#     documents = rag_client.list_documents(collection_name=collection_name)

#     if not documents or not isinstance(documents, list):
#         return None

#     for doc in documents:
#         if hasattr(doc, "name") and doc.name == file_name:
#             return doc.name  # Return document ID

#     return None  # Document not found

# def extract_text_from_existing_document(collection_name: str, document_name: str):
#     """Extract structured text from an already uploaded document in ColiVara."""
#     doc = rag_client.get_document(
#         document_name=document_name,
#         collection_name=collection_name,
#         expand="pages"
#     )

#     content = [{"type": "text", "text": "Extract structured study material in JSON format."}]
#     for page in doc.pages:
#         base64_img = f"data:image/png;base64,{page.img_base64}"
#         content.append({"type": "image_url", "image_url": {"url": base64_img}})

#     messages = [{"role": "system", "content": "Extract the study material in JSON format."},
#                 {"role": "user", "content": content}]

#     completion = llm_client.chat.completions.create(
#         model="gpt-4o",
#         messages=messages,
#         response_format={"type": "json_object"},
#         temperature=0.3
#     )

#     return json.loads(completion.choices[0].message.content)

# def generate_quizzes(concept: str):
#     """Generate quizzes for a given concept."""
#     quiz_prompt = f"""
#     Generate exactly 3 multiple-choice quizzes for the concept "{concept}".
#     Each quiz should include:
#     - A question
#     - 4 answer options (A, B, C, D)
#     - Correct answer
#     - Explanation

#     Return in JSON format:
#     {{
#         "quizzes": [
#             {{
#                 "question": "What is {concept}?",
#                 "choices": {{"A": "Option A", "B": "Option B", "C": "Option C", "D": "Option D"}},
#                 "correct": "A",
#                 "explanation": "Explanation for the correct answer."
#             }}
#         ]
#     }}
#     """

#     try:
#         response = llm_client.chat.completions.create(
#             model="gpt-4o",
#             messages=[{"role": "user", "content": quiz_prompt}],
#             response_format={"type": "json_object"},
#             temperature=0.7
#         )
#         parsed_response = json.loads(response.choices[0].message.content)
#         return parsed_response.get("quizzes", [])

#     except json.JSONDecodeError:
#         return []
#     except Exception:
#         return []

# def generate_quiz_only(file_name: str, collection_name: str):
#     """Extract structured text and generate quizzes only."""
#     extracted_text = extract_text_from_existing_document(collection_name, file_name)

#     if not extracted_text or "sections" not in extracted_text:
#         return extracted_text

#     quiz_structure = {"title": extracted_text.get("title", "Generated Quizzes"), "sections": []}

#     for section in extracted_text.get("sections", []):
#         section_quiz = {"title": section.get("title", "Untitled Section"), "concepts": []}

#         # Extract concepts from content (assume each bullet point is a concept)
#         key_concepts = section.get("content", [])

#         for concept in key_concepts:
#             quizzes = generate_quizzes(concept)  # Generate quizzes for each concept
#             section_quiz["concepts"].append({"concept": concept, "quizzes": quizzes})

#         quiz_structure["sections"].append(section_quiz)

#     return quiz_structure

def save_study_guide_to_db(study_guide: dict):
    """Saves study guide to MongoDB, ensuring ObjectIds are converted properly."""
    study_guide = jsonable_encoder(study_guide)  # Convert ObjectId to string
    db.study_guides.insert_one(study_guide)

def get_latest_study_guide():
    """Retrieve the latest generated study guide from MongoDB and convert ObjectId to string."""
    study_guide = db.study_guides.find_one({}, sort=[("_id", -1)])

    if study_guide:
        study_guide["_id"] = str(study_guide["_id"])  # Convert ObjectId to string
    return study_guide

def get_slides_study_guide(guide_id=None):
    """
    Retrieve study guides from the study_guides_slides collection.
    
    Args:
        guide_id: Optional ID to retrieve a specific guide. If None, returns all guides.
        
    Returns:
        A study guide or list of study guides from the slides collection with proper formatting.
    """
    try:
        if guide_id:
            # Try to convert string ID to ObjectId if it's a valid format
            try:
                if isinstance(guide_id, str) and len(guide_id) == 24:
                    object_id = ObjectId(guide_id)
                    study_guide = db.study_guides_slides.find_one({"_id": object_id})
                else:
                    study_guide = db.study_guides_slides.find_one({"_id": guide_id})
            except:
                # If conversion fails, try with the original ID
                study_guide = db.study_guides_slides.find_one({"_id": guide_id})
            
            if not study_guide:
                return None
                
            # Convert ObjectId to string for JSON serialization
            study_guide["_id"] = str(study_guide["_id"])
            return study_guide
        else:
            # Find all guides
            study_guides = list(db.study_guides_slides.find({}))
            
            # Convert ObjectIds to strings
            for guide in study_guides:
                guide["_id"] = str(guide["_id"])
                
            return study_guides
    except Exception as e:
        print(f"Error retrieving slides study guide: {str(e)}")
        return None

def save_slides_study_guide(study_guide_data):
    """
    Save a slides-based study guide to the database.
    
    Args:
        study_guide_data: A dictionary containing the study guide data with topics and quizzes
        
    Returns:
        The inserted document ID (string)
    """
    try:
        # Ensure proper encoding for MongoDB
        encoded_guide = jsonable_encoder(study_guide_data)
        
        # Insert into the slides collection
        result = db.study_guides_slides.insert_one(encoded_guide)
        
        if result.acknowledged:
            return str(result.inserted_id)
        return None
    except Exception as e:
        print(f"Error saving slides study guide: {str(e)}")
        return None

def generate_single_practice_test(study_guide_id: str, chapter_title: str, section_title: str) -> Optional[dict]:
    """
    Generates a practice test for a single specified section within a study guide.

    Args:
        study_guide_id: The ObjectId (as string) of the study guide.
        chapter_title: The title of the chapter containing the section.
        section_title: The title of the section to generate the test for.

    Returns:
        A dictionary representing the generated practice test, or None if failed or test already exists.
    """
    logger.info(f"Attempting to generate single practice test for guide {study_guide_id}, chapter '{chapter_title}', section '{section_title}'")
    try:
        # 1. Check if a practice test already exists for this section
        existing_test = db.practice_tests.find_one({
            "study_guide_id": study_guide_id, # Assuming you store the ID here
            "chapter_title": chapter_title,
            "section_title": section_title
        })
        if existing_test:
            logger.warning(f"Practice test for section '{section_title}' in chapter '{chapter_title}' already exists (ID: {existing_test.get('practice_test_id')}). Skipping generation.")
            # You might want to return the existing test or a specific indicator
            existing_test["_id"] = str(existing_test["_id"]) # Ensure ID is string
            return {"message": "Practice test already exists", "existing_test": existing_test}

        # 2. Retrieve the specific study guide
        try:
            guide_object_id = ObjectId(study_guide_id)
        except Exception:
            logger.error(f"Invalid ObjectId format for study_guide_id: {study_guide_id}")
            return {"error": "Invalid study guide ID format"}

        study_guide = db.study_guides.find_one({"_id": guide_object_id})
        if not study_guide:
            logger.error(f"Study guide with ID {study_guide_id} not found.")
            return {"error": "Study guide not found"}

        # 3. Find the specified chapter and section
        target_section = None
        study_guide_title_from_db = study_guide.get("title", "Unknown Guide")
        for chapter in study_guide.get("chapters", []):
            if chapter.get("title") == chapter_title:
                for section in chapter.get("sections", []):
                    if section.get("title") == section_title:
                        target_section = section
                        break
                break

        if not target_section:
            logger.error(f"Section '{section_title}' not found in chapter '{chapter_title}' of guide ID {study_guide_id}.")
            return {"error": "Chapter or section not found"}

        # 4. Extract quizzes from the target section
        multiple_choice = []
        short_answer = []
        section_quizzes = target_section.get("quizzes", [])
        logger.info(f"Processing section: {section_title}, found {len(section_quizzes)} quiz items")

        if isinstance(section_quizzes, list):
            for quiz_item in section_quizzes:
                if isinstance(quiz_item, dict) and "quizzes" in quiz_item:
                    quiz_content = quiz_item.get("quizzes", {})
                    if isinstance(quiz_content, dict):
                        mc = quiz_content.get("multiple_choice", [])
                        sa = quiz_content.get("short_answer", [])
                        multiple_choice.extend(mc)
                        short_answer.extend(sa)
                        logger.info(f"Extracted {len(mc)} MC and {len(sa)} SA questions from quiz item.")

        if not multiple_choice and not short_answer:
            logger.warning(f"No quizzes (multiple_choice or short_answer) found within the quizzes structure for section '{section_title}'. Cannot generate test.")
            return {"error": "No quizzes found in the specified section"}

        # 5. Create the practice test document
        practice_test = {
            "practice_test_id": str(uuid.uuid4()),
            "study_guide_id": study_guide_id, # Store the ObjectId as string
            "study_guide_title": study_guide_title_from_db,
            "chapter_title": chapter_title,
            "section_title": section_title,
            "questions": multiple_choice,
            "short_answer": short_answer,
            "created_at": datetime.now(timezone.utc)
            # Add source_texts/pages if needed, similar to generate_practices
        }

        # 6. Save to MongoDB
        insert_result = db.practice_tests.insert_one(jsonable_encoder(practice_test))
        if not insert_result.acknowledged:
             logger.error(f"Failed to insert practice test for section '{section_title}'")
             return {"error": "Failed to save practice test to database"}

        logger.info(f"Successfully generated and saved practice test {practice_test['practice_test_id']} for section '{section_title}'")

        # Return the created test (convert ObjectId to string for response)
        practice_test["_id"] = str(insert_result.inserted_id)
        return practice_test

    except Exception as e:
        logger.error(f"Error generating single practice test for section '{section_title}': {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return {"error": f"An internal server error occurred: {str(e)}"}

# def process_study_guide(file_name, collection_name="Stat", test_id=None):
#     """
#     Process a study guide from a PDF file and extract structured content with quizzes.
    
#     Args:
#         file_name: The name of the PDF file
#         collection_name: The name of the collection in Colivara
#         test_id: Optional test ID to associate the guide with
    
#     Returns:
#         Dictionary with structured study guide data
#     """
#     try:
#         # Generate structured quiz from slides
#         result = generate_quiz_from_slides(file_name, collection_name)
        
#         # If we get an error, return it
#         if "error" in result:
#             return {"status": "error", "message": result.get("error", "Unknown error")}
            
#         # Add timestamp and test_id if provided
#         result["generated_at"] = datetime.now(timezone.utc).isoformat()
#         if test_id:
#             result["test_id"] = test_id
            
#         return result
        
#     except Exception as e:
#         print(f"Error processing study guide: {str(e)}")
#         return {"status": "error", "message": str(e)}

# def generate_quiz_for_topic(topic_data, language="English"):
#     """
#     Generate quiz questions for a topic.
    
#     Args:
#         topic_data: Dictionary with topic title, key_points, and other fields
#         language: Language to generate quizzes in
    
#     Returns:
#         Dictionary with quiz questions
#     """
#     try:
#         # Add language to the topic data
#         topic_data["language"] = language
        
#         # Generate quiz using the function from the imported module
#         quiz_result = generate_quizzes_for_topics(topic_data)
        
#         if quiz_result:
#             return quiz_result.model_dump()
#         else:
#             return {"error": "Failed to generate quiz"}
            
#     except Exception as e:
#         print(f"Error generating quiz for topic: {str(e)}")
#         return {"error": str(e)}

