import base64
import os
import re
import json
from pathlib import Path
from pydantic import BaseModel, Field, ValidationError
from typing import List, Dict
from colivara_py import ColiVara
from openai import OpenAI

# Initialize clients
rag_client = ColiVara(api_key=os.environ.get("COLIVARA_API_KEY"))
llm_client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

# Helper function to get existing document
def get_existing_document(collection_name, file_name):
    """Retrieves an existing document from ColiVara by filename."""
    
    # Call API to list documents (returns a list)
    documents = rag_client.list_documents(collection_name=collection_name)

    # Print raw response for debugging
    print("Raw Response from ColiVara:", documents)

    # Ensure the response contains documents
    if not documents or not isinstance(documents, list):
        print(f"No documents found in collection '{collection_name}'")
        return None

    # Iterate over the list of documents
    for doc in documents:
        if hasattr(doc, "name") and hasattr(doc, "id"):
            print(f"Checking Document: {doc.name} (ID: {doc.id})")  # Debugging print
            if doc.name == file_name:
                print(f"Found Document: {doc.name} with ID {doc.id}")
                return doc.name  # Return the correct document name
    
    print(f"⚠️ Document '{file_name}' not found in '{collection_name}'")
    return None  # Document not found

### Study Material Schema for Slides ###
class Topic(BaseModel):
    title: str  # Title of the slide or major heading
    key_points: List[str]  # Bullet points or key takeaways from the slide
    explanation: str  # A brief summary or interpretation
    source_pages: List[int] = Field(default=[], title="List of page numbers where this topic appears")
    source_texts: List[str] = Field(default=[], title="List of relevant text snippets from source pages")

class StudyMaterialExtractionSlides(BaseModel):
    title: str  # Overall title of the lecture
    topics: List[Topic]  # List of extracted topics

### Quiz Schema ###
class MultipleChoiceQuestion(BaseModel):
    question: str = Field(..., title="Question Text")
    choices: Dict[str, str] = Field(..., title="Multiple Choice Options")
    correct: str = Field(..., title="Correct Answer")
    explanation: str = Field(..., title="Explanation of Correct Answer")
    source_page: int = Field(..., title="Page Number in Source Material")
    source_text: str = Field(..., title="Relevant Text from Source")

class ShortAnswerQuestion(BaseModel):
    question: str = Field(..., title="Short Answer Question")
    ideal_answer: str = Field(..., title="Ideal Answer")
    source_page: int = Field(..., title="Page Number in Source Material")
    source_text: str = Field(..., title="Relevant Text from Source")

class Quiz(BaseModel):
    multiple_choice: List[MultipleChoiceQuestion] = Field(..., title="Multiple Choice Questions")
    short_answer: List[ShortAnswerQuestion] = Field(default=[], title="Short Answer Questions")

class TopicQuiz(BaseModel):
    topic: str
    quizzes: Quiz

    class Config:
        json_schema_extra = {
            "type": "object",
            "properties": {
                "topic": {"type": "string"},
                "quizzes": {
                    "type": "object",
                    "properties": {
                        "multiple_choice": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "question": {"type": "string"},
                                    "choices": {
                                        "type": "object",
                                        "properties": {
                                            "A": {"type": "string"},
                                            "B": {"type": "string"},
                                            "C": {"type": "string"},
                                            "D": {"type": "string"}
                                        },
                                        "required": ["A", "B", "C", "D"]
                                    },
                                    "correct": {"type": "string", "enum": ["A", "B", "C", "D"]},
                                    "explanation": {"type": "string"},
                                    "source_page": {"type": "integer"},
                                    "source_text": {"type": "string"}
                                },
                                "required": ["question", "choices", "correct", "explanation", "source_page", "source_text"]
                            }
                        },
                        "short_answer": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "question": {"type": "string"},
                                    "ideal_answer": {"type": "string"},
                                    "source_page": {"type": "integer"},
                                    "source_text": {"type": "string"}
                                },
                                "required": ["question", "ideal_answer", "source_page", "source_text"]
                            }
                        }
                    },
                    "required": ["multiple_choice"]
                }
            },
            "required": ["topic", "quizzes"]
        }

def extract_text_from_slides(collection_name, document_name):
    """Extract structured study material from slides using Colivara and GPT-4o."""
    
    # Fetch document from RAG
    doc = rag_client.get_document(
        document_name=document_name,
        collection_name=collection_name,
        expand="pages"
    )
    
    if not doc or not hasattr(doc, 'pages') or not doc.pages:
        print(f"No pages found in document {document_name}")
        return None
    
    try:
        # First, detect the main language of the content
        language_detection_prompt = {
            "type": "text",
            "text": """Analyze the following slide images and determine the primary language used.
Return ONLY a single word response: either "English" or "Vietnamese" based on which language appears more frequently.
If both languages are present, choose the one that appears in the main content and headings.
"""
        }
        
        # Add first few pages for language detection
        content = [language_detection_prompt]
        for page in doc.pages[:3]:  # Use first 3 pages for language detection
            base64_img = f"data:image/png;base64,{page.img_base64}"
            content.append({
                "type": "image_url",
                "image_url": {"url": base64_img}
            })
        
        # Detect language
        language_response = llm_client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": "You are a language detection expert. Respond with ONLY 'English' or 'Vietnamese'."},
                {"role": "user", "content": content}
            ],
            temperature=0.1
        )
        
        detected_language = language_response.choices[0].message.content.strip()
        print(f"Detected primary language: {detected_language}")
        
        # Create a structured extraction template that matches our StudyMaterialExtractionSlides model
        extraction_template = {
            "title": "",  # Overall title of the lecture
            "topics": [
                {
                    "title": "",  # Topic title
                    "key_points": [],  # Key points as bullet points
                    "explanation": "",  # Brief explanation of the topic
                    "source_pages": [],  # List of relevant page numbers
                    "source_texts": []  # List of relevant text snippets
                }
            ]
        }
        
        # Following Colivara's recommended extraction pattern
        content = [
            {
                "type": "text",
                "text": f"""Extract structured topics from these slide images. 
                
The content MUST follow this EXACT structure:
{{
  "title": "The main title of the lecture/document",
  "topics": [
    {{
      "title": "Title of the first major topic/concept",
      "key_points": [
        "Key point 1 about this topic",
        "Key point 2 about this topic",
        "Additional key points as needed"
      ],
      "explanation": "A paragraph explaining this topic in detail",
      "source_pages": [1, 2, 3],  // List of page numbers where this topic appears
      "source_texts": [
        "Relevant text from page 1",
        "Relevant text from page 2",
        "Relevant text from page 3"
      ]
    }}
  ]
}}

IMPORTANT LANGUAGE REQUIREMENTS:
1. Use ONLY {detected_language} for all content
2. Maintain consistent language throughout the entire extraction
3. Do not mix languages - if the source is in {detected_language}, keep everything in {detected_language}
4. If you detect any text in a different language, translate it to {detected_language}

It is CRITICAL that:
1. You identify the MAIN TITLE of the entire lecture/document
2. You extract DISTINCT TOPICS from the content (not just slide titles)
3. Each topic MUST have a title, at least 2 key points, and an explanation paragraph
4. For each topic, identify the specific pages where it appears and extract relevant text snippets
5. Organize conceptually related materials together, even if they appear on different slides

The result MUST be valid JSON matching the structure above.
"""
            }
        ]
        
        # Add all page images to the content array
        for page in doc.pages:
            base64_img = f"data:image/png;base64,{page.img_base64}"
            content.append({
                "type": "image_url",
                "image_url": {"url": base64_img}
            })
        
        # Make a single API call with all images
        completion = llm_client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": f"You are an expert at analyzing educational content and extracting structured information from lecture slides. You MUST use ONLY {detected_language} for all content. Maintain language consistency throughout."},
                {"role": "user", "content": content}
            ],
            response_format={"type": "json_object"},
            temperature=0.3
        )
        
        # Debug print
        extracted_content = completion.choices[0].message.content
        print("API Response JSON:")
        print(extracted_content)
        
        # Validate the response using Pydantic
        try:
            structured_data = StudyMaterialExtractionSlides.model_validate_json(extracted_content)
            print("✅ Validation successful")
            return {"structured_data": structured_data, "raw_extraction": extracted_content, "language": detected_language}
        except ValidationError as ve:
            print(f"Schema validation error during parsing: {ve}")
            return {"error": str(ve), "raw_extraction": extracted_content, "language": detected_language}
    
    except Exception as e:
        print(f"Error extracting structured content: {e}")
        return {"error": str(e), "raw_extraction": "", "language": None}

def generate_quizzes_for_topics(topic_data):
    """
    Generate source-grounded quizzes for topics based on key points and source material.
    
    Args:
        topic_data: A dictionary with topic title, key_points, source_pages, and source_texts
    
    Returns:
        A TopicQuiz object with questions related to the key points and source material
    """
    topic_title = topic_data.get("title", "")
    key_points = topic_data.get("key_points", [])
    explanation = topic_data.get("explanation", "")
    source_pages = topic_data.get("source_pages", [])
    source_texts = topic_data.get("source_texts", [])
    detected_language = topic_data.get("language", "English")
    
    # Create a better context-rich prompt that includes source material
    quiz_prompt = f"""
Generate educational quiz questions about "{topic_title}" based on the following source material.

Key points to cover:
{json.dumps(key_points, indent=2)}

Source material (with page numbers):
{json.dumps([{"page": page, "text": text} for page, text in zip(source_pages, source_texts)], indent=2)}

Additional context:
{explanation}

IMPORTANT LANGUAGE REQUIREMENTS:
1. Use ONLY {detected_language} for all content
2. Maintain consistent language throughout all questions and answers
3. Do not mix languages - keep everything in {detected_language}
4. If you detect any text in a different language, translate it to {detected_language}

The response MUST be returned as JSON with the EXACT structure shown below:

{{
  "topic": "{topic_title}",
  "quizzes": {{
    "multiple_choice": [
      {{
        "question": "Câu hỏi về một trong các điểm chính",
        "choices": {{
          "A": "Lựa chọn A",
          "B": "Lựa chọn B",
          "C": "Lựa chọn C",
          "D": "Lựa chọn D"
        }},
        "correct": "A",
        "explanation": "Giải thích chi tiết về câu trả lời đúng, tham chiếu đến tài liệu nguồn",
        "source_page": 1,
        "source_text": "Đoạn văn bản liên quan từ tài liệu nguồn"
      }}
    ],
    "short_answer": [
      {{
        "question": "Câu hỏi tự luận về một trong các điểm chính",
        "ideal_answer": "Câu trả lời mẫu thể hiện sự hiểu biết về khái niệm",
        "source_page": 1,
        "source_text": "Đoạn văn bản liên quan từ tài liệu nguồn"
      }}
    ]
  }}
}}

CRITICAL REQUIREMENTS:
1. ALL content MUST be in {detected_language} - questions, choices, explanations, and answers
2. The JSON structure MUST be exactly as shown above
3. For multiple choice questions:
   - The "choices" object MUST have exactly 4 options (A, B, C, D)
   - The "correct" field MUST be one of: "A", "B", "C", or "D"
   - The "explanation" field MUST be present and explain why the answer is correct
   - The "source_page" field MUST be an integer
   - The "source_text" field MUST be a string
4. For short answer questions:
   - The "question" field MUST be in {detected_language}
   - The "ideal_answer" field MUST be in {detected_language}
   - The "source_page" field MUST be an integer
   - The "source_text" field MUST be a string
5. Each question MUST reference specific source material
6. The "multiple_choice" and "short_answer" sections MUST be separate arrays
7. ALL fields shown in the example structure MUST be present in your response
8. The response MUST be valid JSON with no missing brackets or commas

Return valid JSON that strictly follows this structure.
"""

    try:
        # Call the API with the structured prompt
        response = llm_client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": f"""You are an expert at creating educational quizzes that assess understanding of key concepts. 
You MUST:
1. Use ONLY {detected_language} for ALL content
2. Return valid JSON that matches the exact structure requested
3. Include ALL required fields in the response
4. Ensure proper formatting of the JSON structure
5. Reference source material in explanations and answers"""},
                {"role": "user", "content": quiz_prompt}
            ],
            response_format={"type": "json_object"},
            temperature=0.2
        )
        
        # Debug print
        quiz_content = response.choices[0].message.content
        print(f"Quiz API Response for '{topic_title}':")
        print(quiz_content)
        
        # Parse and validate the response
        try:
            quiz_data = json.loads(quiz_content)
            
            # Ensure the quiz data has the correct structure
            if "topic" not in quiz_data:
                quiz_data["topic"] = topic_title
            
            if "quizzes" not in quiz_data:
                raise ValueError("Missing 'quizzes' section in response")
            
            # Validate the structure using Pydantic
            topic_quiz = TopicQuiz(
                topic=topic_title,
                quizzes=Quiz.model_validate(quiz_data["quizzes"])
            )
            print(f"✅ Quiz validation successful for '{topic_title}'")
            return topic_quiz
            
        except (json.JSONDecodeError, ValidationError) as e:
            print(f"Quiz validation error for '{topic_title}': {e}")
            return None
            
    except Exception as e:
        print(f"Error generating quizzes for '{topic_title}': {e}")
        return None

def generate_quiz_from_slides(file_name, collection_name, output_format="json"):
    """
    Extract structured text from slides and generate quizzes.
    
    Args:
        file_name: The name of the PDF file
        collection_name: The name of the collection in Colivara
        output_format: 'json' or 'markdown' for the output format
    
    Returns:
        Dictionary with quiz structure or formatted markdown
    """
    # First, ensure the document exists
    document_name = get_existing_document(collection_name, file_name)
    if not document_name:
        print(f"Could not find document {file_name} in collection {collection_name}")
        return {"error": f"Document not found: {file_name}"}

    # Extract text from slides
    extraction_result = extract_text_from_slides(collection_name, document_name)

    if not extraction_result or "structured_data" not in extraction_result:
        error_msg = "No structured data found. Returning raw extraction."
        print(error_msg)
        return {"error": error_msg, "raw_extraction": extraction_result.get("raw_extraction", "")}

    # Build quiz structure from extracted content
    structured_data = extraction_result["structured_data"]
    quiz_structure = {
        "title": structured_data.title,
        "topics": []
    }

    # Generate quizzes for each topic
    for topic in structured_data.topics:
        topic_data = {
            "title": topic.title,
            "key_points": topic.key_points,
            "explanation": topic.explanation,
            "source_pages": topic.source_pages,
            "source_texts": topic.source_texts,
            "quizzes": []
        }

        # Generate quiz based on topic data
        quiz_result = generate_quizzes_for_topics(topic.model_dump())
        if quiz_result:
            topic_data["quizzes"].append(quiz_result.model_dump())

        quiz_structure["topics"].append(topic_data)
    
    return quiz_structure



if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate study guide and quizzes from PDF slides")
    parser.add_argument("--file", default="6. Decision Tree.pdf", help="PDF file name")
    parser.add_argument("--collection", default="ML", help="Colivara collection name")
    parser.add_argument("--output", default="json", choices=["json", "markdown"], help="Output format")
    parser.add_argument("--save", action="store_true", help="Save output to file")
    
    args = parser.parse_args()
    
    print(f"Generating study guide and quizzes for {args.file} from collection {args.collection}...")
    
    quiz_output = generate_quiz_from_slides(args.file, args.collection, args.output)
    
    if args.save:
        output_file = f"{Path(args.file).stem}_study_guide.{'md' if args.output == 'markdown' else 'json'}"
        with open(output_file, "w", encoding="utf-8") as f:
            if args.output == "markdown":
                f.write(quiz_output.get("markdown", ""))
            else:
                json.dump(quiz_output, f, indent=2, ensure_ascii=False)
        print(f"Output saved to {output_file}")
    else:
        if args.output == "markdown":
            print(quiz_output.get("markdown", ""))
        else:
            print(json.dumps(quiz_output, indent=4, ensure_ascii=False)) 