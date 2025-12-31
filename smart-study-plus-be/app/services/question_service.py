from bson import ObjectId
from fastapi import HTTPException
import pandas as pd
from app.database.connection import db
from app.schemas.question_schema import ModuleSchema, ChapterSchema, QuestionResponse
import logging
from typing import List

logging.basicConfig(level=logging.DEBUG)

def get_all_modules_with_data() -> List[ModuleSchema]:
    """
    Retrieve all modules (Sections) along with their chapters and questions.
    
    Returns:
        A list of modules, each containing chapters and their corresponding questions.
    """
    try:
        # Fetch all modules
        module_docs = db.modules.find()
        modules = []

        for module_doc in module_docs:
            module_id = str(module_doc["_id"])
            module_name = module_doc["name"]

            # Fetch all chapters for this module
            chapter_docs = db.chapters.find({"module_id": ObjectId(module_id)})
            chapters = []

            for chapter_doc in chapter_docs:
                chapter_id = str(chapter_doc["_id"])
                chapter_name = chapter_doc["name"]

                # Fetch questions for this Chapter
                questions_cursor = db.questions.find({"chapter_id": chapter_id})
                questions = [
                    QuestionResponse(
                        question_id=str(q["_id"]),
                        question_text=q["question_text"],
                        options=q["options"],
                        correct_answer=str(q.get("correct_answer", "")).strip() if pd.notna(q.get("correct_answer", "")) else "", 
                        explanation=q.get("explanation", ""),
                        figure_url=q.get("figure_url") if isinstance(q.get("figure_url"), str) else None,
                        is_ai_generated=q.get("is_ai_generated", False),
                        topic_tags=q.get("topic_tags", []),
                        chapter_id=chapter_id
                    ) for q in questions_cursor
                ]

                # Append to Chapter List
                chapters.append(ChapterSchema(
                    chapter_id=chapter_id,
                    name=chapter_name,
                    module_id=module_id,
                    questions=questions
                ))

            # Append Module with its Chapters
            modules.append(ModuleSchema(
                module_id=module_id,
                name=module_name,
                chapters=chapters
            ))

        return modules

    except Exception as e:
        logging.error(f"Error fetching hierarchical module data: {str(e)}")
        raise HTTPException(status_code=500, detail="Error retrieving module data")