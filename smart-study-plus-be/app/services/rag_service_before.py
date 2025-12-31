import os
import json
from datetime import datetime, timezone
from colivara_py import ColiVara
from openai import OpenAI
from app.database.connection import db  
from app.schemas.rag_schema import StudyGuideContext
import traceback
import langdetect  # Add language detection
import tiktoken  # Add tiktoken for accurate token counting
from bson import ObjectId

# Initialize RAG client (ColiVara) & LLM client (GPT-4o)
rag_client = ColiVara(api_key=os.environ.get("COLIVARA_API_KEY"))
llm_client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))


######################### Common Functions #########################

# Count tokens for a text using tiktoken
def count_tokens(text, model="gpt-4o"):
    """Count tokens for a string using tiktoken"""
    try:
        encoder = tiktoken.encoding_for_model(model)
        return len(encoder.encode(text))
    except Exception as e:
        print(f"Error counting tokens: {e}")
        # Fallback to simple approximation
        return len(text) // 4  # Rough approximation (4 chars per token)

# Transform user query into structured RAG query
def transform_query(messages):
    prompt = """ 
    You are given a conversation between a user and an assistant. We need to transform the last message into a well-formed, detailed question suitable for retrieval from academic documents in Mathematical Statistics, adding any necessary context.
    
    Do not remove any important references regarding exercise, theorem, or any other important metadata as it can help the RAG identify correct references.
    Given the nature and flow of conversation. 

    Example #1:
    User: What is the dot product?
    Assistant: The dot product (also called the scalar product or inner product) is an algebraic operation that takes two equal-length vectors and returns a scalar (a single number)
    User: How about cross product?
    RAG Query: What is the cross product?
    <reasoning> 
    Somewhat related query, however, if we simply use "how about dot product?" without any transformation, the RAG pipeline will not be able to provide a meaningful response.
    The transformation took the previous question (what the cross product?) as a strong hint about the user intention
    </reasoning>

    Example #2:
    User: What is the implementation of LSTM? 
    Assistant: <policy details>
    User: What are the limitations of KNN?
    RAG Query: What are the limitations of KNN?
    <reasoning>
    The user is asking for the limitations of KNN algorithm, the transformation is straightforward, we just need to slightly adjust. 
    The previous question was about a completely different topic, so it has no influence on the transformation.
    </reasoning>

    Example #3:
    User: What are the components of LSTM network?
    Assistant: <Describe architecture details>
    User: Is there any different variant of LSTM?
    RAG Query: What are the variant of LSTM and how are they different from original components of LSTM network?
    <reasoning>
    The user queries are very related and a continuation of the same question. He is asking for more details about the same topic.
    The transformation needs to take into account the previous question and the current one.
    </reasoning>

    Example #4:
    User: Hello!
    RAQ Query: Not applicable
    <reasoning>
    The user is simply greeting the assistant, there is no question to transform. This applies to any non-question message,
    </reasoning>
    
    Example #5:
    User: Do you think my girlfriend love me?
    RAQ Query: Not applicable
    <reasoning>
    The user is asking a question outside the scope of tutoring system, there is nothing to retrieve. This applies to any irrelevant message,
    </reasoning>
   
    Coversation:
    # """
    for message in messages:
        prompt += f"{message['role']}: {message['content']}\n"

    response = llm_client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "assistant", "content": prompt}],
        stream=False
    )
    return response.choices[0].message.content

# Retrieve context from RAG (ColiVara)
def run_rag_pipeline(user_query, collection_name="Stat"):
    structured_query = transform_query([{"role": "user", "content": user_query}])

    if "not applicable" in structured_query.lower():
        return []

    if "rag query:" in structured_query.lower():
        structured_query = structured_query.lower().split("rag query:")[1].strip()
    else:
        # Handle the case where no valid RAG Query is returned
        print(f"❌ No RAG Query found in the transformed query: {structured_query}")
        return []

    results = rag_client.search(query=structured_query, collection_name=collection_name)

    context = []
    for result in results.results:
        base64_img = result.img_base64
        if "data:image" not in base64_img:
            base64_img = f"data:image/png;base64,{base64_img}"
        
        context.append({
            "metadata": f"{result.document_name} - Page {result.page_number}",
            "base64": base64_img
        })

    return context

# Retrieve specific page content from Colivara
def get_page_content_from_colivara(document_name, page_number, collection_name="ML"):
    """
    Retrieve specific page content from Colivara based on document name and page number
    """
    try:
        print(f"Getting page content for {document_name} - Page {page_number} from collection {collection_name}")
        
        # Get the document from Colivara
        document = rag_client.get_document(
            document_name=document_name,
            collection_name=collection_name, 
            expand="pages"
        )
        
        if not document or not hasattr(document, 'pages'):
            print(f"❌ Document {document_name} not found or has no pages")
            return None
            
        # Find the specific page
        target_page = None
        for page in document.pages:
            if page.page_number == page_number:
                target_page = page
                break
                
        if not target_page:
            print(f"❌ Page {page_number} not found in document {document_name}")
            return None
            
        # Get the page image
        base64_img = target_page.img_base64
        if "data:image" not in base64_img:
            base64_img = f"data:image/png;base64,{base64_img}"
            
        return {
            "metadata": f"{document_name} - Page {page_number}",
            "base64": base64_img
        }
    except Exception as e:
        print(f"❌ Error retrieving page content from Colivara: {e}")
        return None
##################################################

########################## Study Guide Context Functions ##########################
def get_study_guide_context(test_id, question_id, question_text=None):
    """Get study guide context for a specific question, including ALL text content"""
    # First try regular study guides
    test = db.practice_tests.find_one({"practice_test_id": test_id})
    if not test:
        print(f"❌ Test not found with ID: {test_id}")
        return None
        
    study_guide_id = test.get("study_guide_id")
    if not study_guide_id:
        print(f"❌ Study guide ID not found in test: {test_id}")
        return None
        
    print(f"ℹ️ Looking for question {question_id} in test {test_id} (study guide: {study_guide_id})")
        
    # Try both collections with proper ObjectId handling
    study_guide = None
    try:
        if isinstance(study_guide_id, str) and len(study_guide_id) == 24:
            object_id = ObjectId(study_guide_id)
            study_guide = db.study_guides.find_one({"_id": object_id})
            if not study_guide:
                study_guide = db.study_guides_slides.find_one({"_id": object_id})
        else:
            study_guide = db.study_guides.find_one({"_id": study_guide_id})
        if not study_guide:
            study_guide = db.study_guides_slides.find_one({"_id": study_guide_id})
    except:
        # If conversion fails, try with the original ID
        study_guide = db.study_guides.find_one({"_id": study_guide_id})
        if not study_guide:
            study_guide = db.study_guides_slides.find_one({"_id": study_guide_id})
                 
    if not study_guide:
        print(f"❌ Study guide not found with ID: {study_guide_id}")
        return None
    
    # Get document name from study guide metadata for Colivara lookup
    document_name = study_guide.get("source_document", None)
    collection_name = study_guide.get("collection_name", "ML")  # Default to ML collection
    
    # First find the question in the test
    question_obj = None
    test_questions = test.get("questions", [])
    try:
        # Try as a numeric index
        idx = int(question_id) 
        print(f"ℹ️ Checking {len(test_questions)} multiple choice questions in test document")
        if idx < len(test_questions):
            question_obj = test_questions[idx]
            print(f"Found question at index {idx} in test document (multiple choice)")
    except (ValueError, TypeError):
        # Check if it's a short answer format like "sa_0"
        if question_id.startswith("sa_"):
            try:
                sa_idx = int(question_id.split("_")[1])
                sa_questions = test.get("short_answer", [])
                if sa_idx < len(sa_questions):
                    question_obj = sa_questions[sa_idx]
                    print(f"Found question at index {sa_idx} in test document (short answer)")
            except (ValueError, IndexError):
                pass
    
    # If we have question text from the parameter, use it directly
    if question_text:
        # We have the question text directly, no need to extract from test
        pass
    # Otherwise try to get it from the question object
    elif question_obj:
        question_text = question_obj.get("question", "")
    
    # Initialize source page
    source_page = None
    
    # Find the matching topic for the question or query
    matching_topic = None
    matching_page = None
    full_context_text = ""
    
    if test.get("guide_type") == "slides":
        # Handle slides-based study guides
        if "section_title" in test:
            # Match by section title (topic title in slides)
            topic_title = test.get("section_title")
    for topic in study_guide.get("topics", []):
                if topic.get("title") == topic_title:
                    matching_topic = topic
                    source_page = test.get("source_page")
                    print(f"Found matching topic by section title: {topic_title}, page: {source_page}")
                    break
    else:
        # Handle standard study guides
        for topic in study_guide.get("topics", []):
            # First check if the topic matches the section title of the test
            if "section_title" in test and topic.get("title") == test.get("section_title"):
                matching_topic = topic
                if "source_page" in test:
                    matching_page = test.get("source_page")
                elif "source_pages" in topic and topic["source_pages"]:
                    matching_page = topic["source_pages"][0]  # Use first page as default
                print(f"Found matching topic by section title: {topic.get('title')}, page: {matching_page}")
                break
                
            # Check in quizzes array
            if not matching_topic:
                for quiz_item in topic.get("quizzes", []):
                                                            # Format 1: quiz_item has quizzes object with types
                    if isinstance(quiz_item, dict) and "quizzes" in quiz_item:
                        quizzes_obj = quiz_item.get("quizzes", {})
                        # Check multiple_choice questions
                        if "multiple_choice" in quizzes_obj:
                                for q in quizzes_obj["multiple_choice"]:
                                    # Match by exact question text or fuzzy match
                                    if question_text and (q.get("question") == question_text or 
                                                        (len(question_text) > 10 and q.get("question") and 
                                                        question_text in q.get("question"))):
                                        matching_topic = topic
                                        matching_page = q.get("source_page") or topic.get("source_page")
                                        if not matching_page and "source_pages" in topic and topic["source_pages"]:
                                            matching_page = topic["source_pages"][0]
                                        print(f"Found matching topic by multiple choice question: {topic.get('title')}, page: {matching_page}")
                                        break
                
                # Check short_answer questions
                    if not matching_topic and "short_answer" in quizzes_obj:
                            for q in quizzes_obj["short_answer"]:
                                if question_text and (q.get("question") == question_text or 
                                                    (len(question_text) > 10 and q.get("question") and 
                                                     question_text in q.get("question"))):
                                    matching_topic = topic
                                    matching_page = q.get("source_page") or topic.get("source_page")
                                    if not matching_page and "source_pages" in topic and topic["source_pages"]:
                                        matching_page = topic["source_pages"][0]
                                    print(f"Found matching topic by short answer question: {topic.get('title')}, page: {matching_page}")
                                    break
    
    # Final check - if we didn't find a matching topic, use the first one
    if not matching_topic and study_guide.get("topics"):
        matching_topic = study_guide["topics"][0]
        if "source_pages" in matching_topic and matching_topic["source_pages"]:
            matching_page = matching_topic["source_pages"][0]
        elif "source_page" in matching_topic:
            matching_page = matching_topic["source_page"]
        print(f"No exact match found, using first topic: {matching_topic.get('title')}, page: {matching_page}")
    
    # If we found a topic, collect ALL text from it
    if matching_topic:
        # Collect topic title and other metadata
        topic_title = matching_topic.get("title", "Unknown Topic")
        key_points = matching_topic.get("key_points", [])
        
        # Use the source page from our matching logic
        source_page = matching_page
        
        # BUILD COMPREHENSIVE CONTEXT TEXT from ALL available sources
        # 1. Start with topic explanation
        if matching_topic.get("explanation"):
            full_context_text += matching_topic["explanation"] + "\n\n"
            
        # 2. Add all source texts from the topic
        if isinstance(matching_topic.get("source_texts"), list):
            for source_text in matching_topic["source_texts"]:
                full_context_text += source_text + "\n\n"
        elif matching_topic.get("source_text"):
            full_context_text += matching_topic["source_text"] + "\n\n"
            
        # 3. Add content from all quizzes
        for quiz_item in matching_topic.get("quizzes", []):
            # Handle different quiz structures
            if isinstance(quiz_item, dict):
                # Check if it's the new structure with a nested quizzes object
                if "quizzes" in quiz_item:
                    quiz_content = quiz_item["quizzes"]
                    
                    # Add source_text from multiple choice questions
                    if "multiple_choice" in quiz_content:
                        for q in quiz_content["multiple_choice"]:
                            if q.get("source_text"):
                                full_context_text += q["source_text"] + "\n\n"
                    
                    # Add source_text from short answer questions
                    if "short_answer" in quiz_content:
                        for q in quiz_content["short_answer"]:
                            if q.get("source_text"):
                                full_context_text += q["source_text"] + "\n\n"
                            # Also include ideal answers as they often contain important info
                            if q.get("ideal_answer"):
                                full_context_text += q["ideal_answer"] + "\n\n"
                
                # Check if it has source_text directly
                elif quiz_item.get("source_text"):
                    full_context_text += quiz_item["source_text"] + "\n\n"
        
        # Log what we've found for debugging
        print(f"Using study guide context for answer generation (topic: {topic_title}, page: {source_page})")
        
        # Create the context object with full text
        context = StudyGuideContext(
            topic=topic_title,
            key_points=key_points,
            source_page=source_page,
                    document_name=document_name,
            full_text=full_context_text  # Add full text to the context
        )
        
        # Log the first and last part of the context
        if full_context_text:
            preview_length = min(100, len(full_context_text))
            print(f"Context preview (first {preview_length} chars): {full_context_text[:preview_length]}...")
            print(f"Context preview (last {preview_length} chars): ...{full_context_text[-preview_length:]}")
        
        # Debug what fields are actually available
        print(f"Available fields in StudyGuideContext: {[attr for attr in dir(context) if not attr.startswith('_')]}")
        
        # Detect language and adjust prompts
        try:
            if full_context_text:
                detected_lang = langdetect.detect(full_context_text)
                print(f"Detected context language: {detected_lang}")
        except Exception as e:
            print(f"Error detecting language: {e}")
        
        return context
    
    # If we couldn't find a matching topic
    return None

def get_context_from_study_guide(study_guide_context):
    """Get context from study guide context object, ensuring ALL text is included"""
    if not study_guide_context:
        return []
        
    # Prepare result array
    result = []
    
    # First, check if full_text is available (our new comprehensive field)
    if hasattr(study_guide_context, 'full_text') and study_guide_context.full_text:
        # Use the pre-collected full text directly
        result.append({
            "text": study_guide_context.full_text,
            "metadata": f"Document - Page {study_guide_context.source_page}" if study_guide_context.source_page else "Unknown page"
        })
        print(f"Using pre-collected full text from study guide context ({len(study_guide_context.full_text)} chars)")
        
        # If the context is from Colivara, log it
        if study_guide_context.source_page:
            print(f"Colivara returned page {study_guide_context.source_page}, but we'll use study guide page {study_guide_context.source_page} in the answer")
        
        return result
    
    # Fallback: If no full_text field, use Colivara to fetch context
    if study_guide_context.document_name and study_guide_context.source_page:
        try:
            # Call Colivara API to get page content
            collection_name = "ML"  # Default collection
            page_content = get_page_content_from_colivara(
                                    study_guide_context.document_name,
                                    study_guide_context.source_page,
                                    collection_name
                                )
                                
                                # Add to result if content found
            if page_content:
                for content in page_content:
                    result.append(content)
            
            # Log that we're using Colivara
                print(f"Colivara returned page {study_guide_context.source_page}, but we'll use study guide page {study_guide_context.source_page} in the answer")
        except Exception as e:
            print(f"❌ Error getting context from Colivara: {e}")
    
    return result
##################################################

######################### Hint Functions #########################

# Generate a hint with retrieved context
def draft_hint(user_query, study_guide_context=None, max_tokens=300):
    """
    Generate hints for solving a given problem using retrieved context.
    Detects the language of the context and ensures the response is in the same language.
    Respects the max_tokens limit for the generated hint.
    """
    # Check if we have study guide context
    has_study_guide = study_guide_context is not None
    colivara_source_page = None
    
    # Get the source page from study guide if available (this is what we'll use in the hint text)
    study_guide_page = None
    if has_study_guide and study_guide_context.source_page:
        study_guide_page = study_guide_context.source_page
    
    # Get context either from study guide or RAG
    if has_study_guide:
        # Use study guide context to get actual page content from Colivara
        context = get_context_from_study_guide(study_guide_context)
        
        # Track the source page from Colivara (for logging and metadata)
        if context and any(ctx.get('metadata') for ctx in context):
            # Extract page number from metadata (format: "Document - Page X")
            for ctx in context:
                if ctx.get('metadata') and ' - Page ' in ctx.get('metadata'):
                    colivara_source_page = ctx.get('metadata').split(' - Page ')[1]
                    print(f"Colivara returned page {colivara_source_page}, but we'll use study guide page {study_guide_page} in the hint")
                    break
        
        # Fallback to RAG if no context from study guide
        if not context:
            print("⚠️ No direct source page found, falling back to RAG pipeline")
            context = run_rag_pipeline(user_query)
            # Try to extract page from RAG results
            if context and any(ctx.get('metadata') for ctx in context):
                for ctx in context:
                    if ctx.get('metadata') and ' - Page ' in ctx.get('metadata'):
                        colivara_source_page = ctx.get('metadata').split(' - Page ')[1]
                        break
            # Use Colivara page if no study guide page was found
            if not study_guide_page:
                study_guide_page = colivara_source_page
    else:
        # No study guide context, use RAG pipeline
        context = run_rag_pipeline(user_query)
        # Try to extract page from RAG results
        if context and any(ctx.get('metadata') for ctx in context):
            for ctx in context:
                if ctx.get('metadata') and ' - Page ' in ctx.get('metadata'):
                    colivara_source_page = ctx.get('metadata').split(' - Page ')[1]
                    # Use Colivara page as the study guide page since we don't have a study guide
                    study_guide_page = colivara_source_page
                    break

    if not context:
        return "No relevant hints available.", []

    # Detect the language from the context
    context_text = ""
    for ctx in context:
        if ctx.get('text'):
            context_text += ctx.get('text') + " "
    
    # Default language is English
    detected_language = "en"
    
    # If we have enough context text (at least 50 characters), detect the language
    if len(context_text.strip()) > 50:
        try:
            detected_language = langdetect.detect(context_text)
            print(f"Detected context language: {detected_language}")
        except Exception as e:
            print(f"⚠️ Language detection failed: {e}. Defaulting to English.")
    else:
        # If not enough context text, try to detect from user query
        try:
            detected_language = langdetect.detect(user_query)
            print(f"Detected query language: {detected_language}")
        except Exception as e:
            print(f"⚠️ Language detection failed for query: {e}. Defaulting to English.")

    # Build the content for the API call
    # Adjust instruction based on detected language
    if detected_language == "vi":
        instruction = f"Sử dụng tài liệu được cung cấp, tạo ra một gợi ý hữu ích để giải quyết câu hỏi này: {user_query}. Tập trung vào việc đưa ra gợi ý, không phải đáp án đầy đủ. HÃY TRẢ LỜI BẰNG TIẾNG VIỆT."
        # Add source page citation instruction
        page_for_prompt = study_guide_page if study_guide_page else colivara_source_page
        if page_for_prompt:
            instruction += f" Bạn PHẢI bắt đầu câu trả lời với 'Dựa trên trang {page_for_prompt},' và sau đó tiếp tục với gợi ý của bạn."
    else:
        instruction = f"Using the provided source material, generate a helpful hint for solving this question: {user_query}. Focus only on giving a hint, not the full answer."
        # Add source page citation instruction
        page_for_prompt = study_guide_page if study_guide_page else colivara_source_page
        if page_for_prompt:
            instruction += f" You MUST start your response with 'Based on page {page_for_prompt},' and then continue with your hint."
    
    content = [{"type": "text", "text": instruction}]
    
    # Add study guide context as background info in the appropriate language
    if has_study_guide:
        if detected_language == "vi":
            study_guide_info = f"""
Thông tin nền:
- Chủ đề: {study_guide_context.topic if study_guide_context and hasattr(study_guide_context, 'topic') else "Không xác định"}
- Các điểm chính: {study_guide_context.key_points if study_guide_context and hasattr(study_guide_context, 'key_points') else "Không có"}
- Trang nguồn: {study_guide_page if study_guide_page else "Không rõ"}

Tài liệu nguồn sau đây được trích trực tiếp từ tài liệu khóa học. Sử dụng nó để đưa ra một gợi ý chính xác, có cơ sở.
"""
        else:
            study_guide_info = f"""
Background information:
- Topic: {study_guide_context.topic if study_guide_context and hasattr(study_guide_context, 'topic') else "Not specified"}
- Key Points: {study_guide_context.key_points if study_guide_context and hasattr(study_guide_context, 'key_points') else "None"}
- Source Page: {study_guide_page if study_guide_page else "Unknown"}

The following source material is directly from the course materials. Use it to provide an accurate, grounded hint.
"""
        content.append({"type": "text", "text": study_guide_info})
    
    # Add images from context
    for ctx in context:
        if ctx.get('base64'):
            content.append({"type": "image_url", "image_url": {"url": ctx['base64']}})
        elif ctx.get('text'):
            content.append({"type": "text", "text": f"Source text: {ctx['text']}"})
    
    # Add explicit language instruction to ensure response matches detected language
    if detected_language == "vi":
        content.append({"type": "text", "text": "QUAN TRỌNG: Phải trả lời bằng tiếng Việt."})
    elif detected_language != "en":
        # For other languages, add a specific instruction
        language_map = {
            "fr": "French",
            "de": "German",
            "es": "Spanish",
            "zh-cn": "Chinese",
            "ja": "Japanese",
            "ko": "Korean"
        }
        language_name = language_map.get(detected_language, detected_language)
        content.append({"type": "text", "text": f"IMPORTANT: You must respond in {language_name}."})
    
    response = llm_client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "user", "content": content}],
        stream=False
    )
    
    hint_text = response.choices[0].message.content
    
    # CRITICAL FIX: Ensure the response starts with "Based on page X" using the STUDY GUIDE page
    # This corrects any mismatch where OpenAI used the Colivara page
    if study_guide_page:
        if detected_language == "vi":
            # Vietnamese page citation
            # Replace any existing page citation with the correct study guide page
            if colivara_source_page and hint_text.startswith(f"Dựa trên {colivara_source_page}"):
                hint_text = hint_text.replace(f"Dựa trên {colivara_source_page}", f"Dựa trên {study_guide_page}")
                print(f"Fixed hint text: replaced Colivara page {colivara_source_page} with study guide page {study_guide_page}")
            # Add citation if missing entirely
            elif not hint_text.startswith(f"Dựa trên {study_guide_page}"):
                hint_text = f"Dựa trên trang {study_guide_page}, {hint_text}"
                print(f"Added study guide page {study_guide_page} citation to hint text in Vietnamese")
        else:
            # English (default) page citation
            # Replace any existing page citation with the correct study guide page
            if colivara_source_page and hint_text.startswith(f"Based on page {colivara_source_page}"):
                hint_text = hint_text.replace(f"Based on page {colivara_source_page}", f"Based on page {study_guide_page}")
                print(f"Fixed hint text: replaced Colivara page {colivara_source_page} with study guide page {study_guide_page}")
            # Add citation if missing entirely
            elif not hint_text.startswith(f"Based on page {study_guide_page}"):
                hint_text = f"Based on page {study_guide_page}, {hint_text}"
                print(f"Added study guide page {study_guide_page} citation to hint text")
    
    # Return both the hint text and context, plus the Colivara page for metadata
    return hint_text, context, colivara_source_page

def generate_hint(user_id, test_id, question_id, question_text, study_guide_id=None, max_tokens=300):
    try:
        # First, try to get study guide context
        study_guide_context = get_study_guide_context(test_id, question_id, question_text)
        
        # Log whether we're using study guide context
        if study_guide_context:
            source_page = study_guide_context.source_page if study_guide_context.source_page else "Unknown"
            print(f"Using study guide context for hint generation (topic: {study_guide_context.topic}, page: {source_page})")
        else:
            print(f"ℹ️ No study guide context found, using RAG pipeline")
            
            # As a fallback, try to directly get the source page from the practice test
            # This is useful for tests that don't have structured study guides
            test = db.practice_tests.find_one({"practice_test_id": test_id})
            if test:
                # Check if we can find the question directly
                try:
                    # Try to parse question_id as an index
                    questions = test.get("questions", [])
                    
                    # If question_id is a numeric index
                    try:
                        idx = int(question_id)
                        if idx < len(questions):
                            question = questions[idx]
                            if question.get("source_page"):
                                print(f"Found source page {question['source_page']} directly in practice test")
                                # Create a minimal context with just the source page
                                study_guide_context = StudyGuideContext(
                                    topic=question.get("topic_name", test.get("section_title", "Unknown Topic")),
                                    explanation=question.get("explanation", ""),
                                    source_text=question.get("source_text", ""),
                                    source_page=question.get("source_page"),
                                    document_name=None,  # We don't have document name here
                                    collection_name="ML"  # Default collection
                                )
                    except ValueError:
                        # Not a numeric index, try other formats
                        pass
                        
                    # If it's a short answer question (format: "sa_0")
                    if question_id.startswith("sa_") and test.get("short_answer"):
                        try:
                            idx = int(question_id.split("_")[1])
                            if idx < len(test["short_answer"]):
                                question = test["short_answer"][idx]
                                if question.get("source_page"):
                                    print(f"Found source page {question['source_page']} directly in short answer question")
                                    # Create a minimal context with just the source page
                                    study_guide_context = StudyGuideContext(
                                        topic=question.get("topic_name", test.get("section_title", "Unknown Topic")),
                                        explanation=question.get("explanation", ""),
                                        source_text=question.get("source_text", ""),
                                        source_page=question.get("source_page"),
                                        document_name=None,  # We don't have document name here
                                        collection_name="ML"  # Default collection
                                    )
                        except (ValueError, IndexError):
                            pass
                            
                    # If we still haven't found it, try to match by question text
                    if question_text and not study_guide_context:
                        for i, q in enumerate(questions):
                            if q.get("question") == question_text:
                                if q.get("source_page"):
                                    print(f"Found source page {q['source_page']} by matching question text")
                                    study_guide_context = StudyGuideContext(
                                        topic=q.get("topic_name", test.get("section_title", "Unknown Topic")),
                                        explanation=q.get("explanation", ""),
                                        source_text=q.get("source_text", ""),
                                        source_page=q.get("source_page"),
                                        document_name=None,
                                        collection_name="ML"
                                    )
                                    break
                except Exception as e:
                    print(f"❌ Error trying to find source page in practice test: {e}")
        
        # Generate hint with study guide context and respect token limit
        hint, context, colivara_source_page = draft_hint(question_text, study_guide_context, max_tokens=max_tokens)
        print(f"Generated hint: {hint[:500] if hint else 'None'}")  # Log first 500 characters
        
        # Store hint with source context if available
        hint_data = {
            "user_id": user_id,
            "test_id": test_id,
            "question_id": question_id,
            "hint": hint,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        
        # Add source context if available
        if study_guide_context:
            source_context = study_guide_context.dict()
            
            # CRITICAL FIX: Ensure source_page is included (this is what will be displayed to users)
            # Always include the source_page in the source_context for display to users
            source_context["source_page"] = study_guide_context.source_page
            
            # Update with Colivara source page if available (for internal tracking)
            if colivara_source_page:
                source_context["colivara_source_page"] = colivara_source_page
                
            hint_data["source_context"] = source_context
            print(f"Saved hint with source context - study guide page: {source_context.get('source_page')}, colivara page: {colivara_source_page}")
        elif colivara_source_page:
            # If no study guide context but we have Colivara source
            hint_data["source_context"] = {
                "colivara_source_page": colivara_source_page,
                "source_page": colivara_source_page  # Use Colivara page as source page if that's all we have
            }
            print(f"Saved hint with Colivara source page: {colivara_source_page}")
        
        result = db.hints.insert_one(hint_data)
        print(f"Inserted hint with ID: {result.inserted_id}")
        
        return hint
    except Exception as e:
        print(f"❌ Error in generate_hint: {e}")
        traceback.print_exc()
        raise e

def get_hint(user_id, test_id, question_id):
    """
    Retrieve the saved hint for a specific question.
    """
    hint_record = db.hints.find_one({
        "user_id": user_id,
        "test_id": test_id,
        "question_id": question_id
    })
    return hint_record["hint"] if hint_record else None

######################### Hint Functions #########################

######################### Answer Functions #########################

# Store and retrieve chat history
def get_chat_history(user_id, test_id, question_id):
    history = db.question_chat_histories.find_one({
        "user_id": user_id,
        "test_id": test_id,
        "question_id": question_id
    })
    return history["history"] if history else []

def save_chat_history(user_id, test_id, question_id, messages):
    db.question_chat_histories.update_one(
        {"user_id": user_id, "test_id": test_id, "question_id": question_id},
        {
            "$set": {
                "history": messages,
                "updated_at": datetime.now(timezone.utc).isoformat()
            },
            "$setOnInsert": {
                "created_at": datetime.now(timezone.utc).isoformat()
            }
        },
        upsert=True
    )

def draft_ans(user_message, conversation_history=[], study_guide_context=None, max_tokens=300):
    """Draft an answer using the LLM with the provided context and history."""
    # System prompt to guide the assistant behavior
    system_prompt = "Bạn là trợ lý giáo dục hữu ích, cung cấp câu trả lời chính xác, dựa trên nguồn tài liệu khóa học."
    
    # General instruction to check requirements in the document
    requirement_check_instruction = "QUAN TRỌNG: Đọc kỹ toàn bộ văn bản từ đầu đến cuối để tìm thông tin quan trọng. Đặc biệt chú ý đến các yêu cầu, giới hạn sử dụng, phiên bản, hoặc điều kiện tiên quyết đề cập trong toàn bộ tài liệu."
    
    # Initialize variables
    context_text = ""
    source_text = ""
    page_citation = ""
    source_page = None
    detected_lang = "en"
    
    # --- Prepare context using paragraph-level chunking ---
    context_text = ""
    source_text = ""
    page_citation = ""
    
    # Helper function to chunk text by paragraphs
    def chunk_by_paragraphs(text, surrounding_paragraphs=2):
        if not text:
            return []
        
        # Split text into paragraphs
        paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
        
        # Return all paragraphs if there aren't many
        if len(paragraphs) <= 10:  # Increased from 7 to 10 for better coverage
            return [text]
            
        # Otherwise, extract relevant paragraphs based on keyword matching
        chunks = []
        query_keywords = [kw.lower() for kw in user_message.lower().split() if len(kw) > 3]
        
        # Score each paragraph
        scored_paragraphs = []
        for i, para in enumerate(paragraphs):
            score = 1  # Base score
            
            # Boost score for paragraphs at the beginning or end of a section
            if i == 0 or i == len(paragraphs) - 1 or paragraphs[i].startswith('#') or paragraphs[i].startswith('*'):
                score += 3  # Boost score for paragraphs that start/end sections
                
            for keyword in query_keywords:
                if keyword in para.lower():
                    score += 5  # Boost score for keyword matches
            
            # Give higher scores to paragraphs that might contain requirements
            requirement_keywords = ["phiên bản", "version", "yêu cầu", "cần", "phải", "requires", "sử dụng"]
            for kw in requirement_keywords:
                if kw in para.lower():
                    score += 7  # Higher boost for requirement-related paragraphs
                    
            scored_paragraphs.append((i, para, score))
        
        # Sort by score (highest first)
        scored_paragraphs.sort(key=lambda x: x[2], reverse=True)
        
        # Take top 5 matches (increased from 3) and include surrounding paragraphs
        processed_indices = set()
        for i, para, _ in scored_paragraphs[:5]:
            # Get surrounding paragraphs
            start_idx = max(0, i - surrounding_paragraphs)
            end_idx = min(len(paragraphs), i + surrounding_paragraphs + 1)
            
            # Add to chunks if not processed yet
            if i not in processed_indices:
                chunk = '\n\n'.join(paragraphs[start_idx:end_idx])
                chunks.append(chunk)
                processed_indices.update(range(start_idx, end_idx))
        
        # Always include the last paragraph of the content as it often contains requirements
        if len(paragraphs) - 1 not in processed_indices:
            last_para = paragraphs[-1]
            chunks.append(last_para)
        
        # If no chunks were created, fall back to the entire text
        if not chunks:
            chunks = [text]
            
        return chunks
    
    if study_guide_context:
        # Extract source page if available
        source_page = study_guide_context.source_page
        if source_page:
            page_citation = f"trang {source_page}"
        
        # Get context text from study guide content - CRITICAL FIX: check for full_text attribute first
        if hasattr(study_guide_context, 'full_text') and study_guide_context.full_text:
            # Use our comprehensive collected text
            context_text = study_guide_context.full_text
            print(f"Found full_text in StudyGuideContext ({len(context_text)} chars)")
        elif hasattr(study_guide_context, 'text'):
            context_text = study_guide_context.text
        elif hasattr(study_guide_context, 'source_text'):
            context_text = study_guide_context.source_text
        elif hasattr(study_guide_context, 'content_text'):
            context_text = study_guide_context.content_text
        
        # If we still don't have context_text, try getting it from source document
        if not context_text:
            # Get context from source document if available
            context = get_context_from_study_guide(study_guide_context)
            if context:
                for ctx in context:
                    if ctx.get('text'):
                        context_text += ctx.get('text') + "\n\n"
                            
            # If we still don't have content, log an error
            if not context_text:
                print("❌ ERROR: Failed to retrieve any context text from StudyGuideContext")
                
            # Debug what fields are actually available
            print(f"Available fields in StudyGuideContext: {[attr for attr in dir(study_guide_context) if not attr.startswith('_')]}")
        
        # Detect language and adjust prompts
        try:
            if context_text:
                detected_lang = langdetect.detect(context_text)
                print(f"Detected context language: {detected_lang}")
        except Exception as e:
            print(f"Error detecting language: {e}")
        
        # Process context text using paragraph chunking - only if we have content
        if context_text:
            context_chunks = chunk_by_paragraphs(context_text)
            # Use the entire chunked content (we're prioritizing completeness over length)
            source_text = "\n\n".join(context_chunks)
        else:
            # If we still don't have context, return a clear error
            print("❌ No context text available for prompt generation")
    
    # --- Build conversation context ---
    # Format conversation history
    conversation_prompt = ""
    if conversation_history:
        for message in conversation_history:
            role = message["role"]
            content = message["content"]
            if role == "user":
                conversation_prompt += f"Học viên: {content}\n"
            else:
                conversation_prompt += f"AI: {content}\n"
    
    # --- Define instructions and queries ---
    user_query = user_message

    # General requirements check for all queries, not specific to M10
    include_requirements_check = True  # Always include this check

    # Build the complete prompt
    if detected_lang == "vi":
        # Vietnamese prompt
        prompt = f"""Sử dụng tài liệu nguồn được cung cấp, trả lời câu hỏi của học viên. Đảm bảo câu trả lời của bạn chính xác và dựa trên tài liệu khóa học. Bạn PHẢI bắt đầu câu trả lời với 'Dựa trên {page_citation},' và sau đó tiếp tục với câu trả lời của bạn.

Thông tin nền:
- Chủ đề: {study_guide_context.topic if study_guide_context and hasattr(study_guide_context, 'topic') else "Không xác định"}
- Các điểm chính: {study_guide_context.key_points if study_guide_context and hasattr(study_guide_context, 'key_points') else "Không có"}
- Trang nguồn: {source_page if source_page else "Không xác định"}

Tài liệu nguồn sau đây được trích trực tiếp từ tài liệu khóa học. Dựa vào nội dung này để trả lời.

Source text: {source_text}

{requirement_check_instruction if include_requirements_check else ""}

QUAN TRỌNG: Phải trả lời bằng tiếng Việt.

{conversation_prompt}"""
    else:
        # English prompt
        prompt = f"""Using the provided source material, answer the student's question. Ensure your answer is accurate and based on the course materials. You MUST start your answer with 'Based on {page_citation},' and then continue with your response.

Background information:
- Topic: {study_guide_context.topic if study_guide_context and hasattr(study_guide_context, 'topic') else "Not specified"}
- Key points: {study_guide_context.key_points if study_guide_context and hasattr(study_guide_context, 'key_points') else "None"}
- Source page: {source_page if source_page else "Not specified"}

The following source text is extracted directly from the course materials. Base your answer on this content.

Source text: {source_text}

{requirement_check_instruction if include_requirements_check else ""}

{conversation_prompt}"""
    
    # Ensure we're within token limits
    max_prompt_tokens = 3000  # Leave room for the response
    while count_tokens(prompt) > max_prompt_tokens:
        # Shorten the context while preserving critical information
        source_lines = source_text.split('\n')
        if len(source_lines) > 6:
            # Remove some middle lines, keeping beginning and end
            half_length = len(source_lines) // 2
            quarter_length = half_length // 2
            # Keep more at the end for requirement information
            source_text = '\n'.join(source_lines[:quarter_length] + ['...'] + source_lines[-quarter_length-2:])
        else:
            # If only a few lines, just trim overall length
            source_text = source_text[:len(source_text) * 3 // 4]
        
        # Rebuild prompt with shortened source_text
        prompt = prompt.replace(source_text, source_text)
    
    # Log the actual prompt being sent to the LLM
    print(f"Sending prompt to LLM with source text length: {len(source_text)} characters")
    print(f"Source text excerpt (first 100 chars): {source_text[:100]}..." if source_text else "Source text is empty!")
    print(f"Source text excerpt (last 100 chars): ...{source_text[-100:]}" if source_text and len(source_text) > 100 else "")
    
    # --- Generate response ---
    try:
        # Call OpenAI API with the formatted prompt
        response = llm_client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
                {"role": "user", "content": user_query}
            ],
            max_tokens=max_tokens,
            temperature=0.3,  # Lower temperature for more factual responses
        )
        
        answer = response.choices[0].message.content
        
        # If page citation exists, ensure it's in the answer
        if page_citation and not answer.startswith(f"Dựa trên {page_citation}"):
            # Add citation at the beginning
            answer = f"Dựa trên {page_citation}, {answer}"
            print(f"Added study guide page {source_page} citation to answer text in Vietnamese")
        
        return answer, source_page
    except Exception as e:
        error_msg = f"Error in draft_ans: {str(e)}"
        print(error_msg)
        traceback.print_exc()
        return f"Xin lỗi, tôi không thể trả lời câu hỏi của bạn lúc này. Lỗi: {str(e)}", None

# Generate answer with chat history and study guide context
def generate_answer_with_history(user_id, test_id, question_id, user_message, study_guide_id=None, max_tokens=300):
    """
    Handle AI tutoring chat for a question in result page with study guide context.
    Respects the max_tokens limit for responses.
    """
    # Get existing chat history
    history = get_chat_history(user_id, test_id, question_id)

    # Check if the current message is a duplicate of the last user message
    is_duplicate = False
    if history and len(history) >= 2:
        last_user_message_idx = -1
        # Find the last user message in history
        for i in range(len(history) - 1, -1, -1):
            if history[i]["role"] == "user":
                last_user_message_idx = i
                break
                
        if last_user_message_idx != -1:
            last_user_message = history[last_user_message_idx]["content"]
            # Check if current message is identical to the last user message
            if last_user_message.lower().strip() == user_message.lower().strip():
                is_duplicate = True
                print(f"⚠️ Detected duplicate user message: '{user_message}'")
    
    # First, try to get study guide context
    study_guide_context = get_study_guide_context(test_id, question_id, user_message)
    
    # Log whether we're using study guide context
    study_guide_page = None
    colivara_source_page = None
    
    if study_guide_context:
        study_guide_page = study_guide_context.source_page
        source_page = study_guide_context.source_page if study_guide_context.source_page else "Unknown"
        print(f"Using study guide context for answer generation (topic: {study_guide_context.topic}, page: {source_page})")
        
        # If we have Colivara page content, extract the actual page number
        context = get_context_from_study_guide(study_guide_context)
        if context and any(ctx.get('metadata') for ctx in context):
            for ctx in context:
                if ctx.get('metadata') and ' - Page ' in ctx.get('metadata'):
                    colivara_source_page = ctx.get('metadata').split(' - Page ')[1]
                    print(f"Colivara returned page {colivara_source_page}, but we'll use study guide page {study_guide_page} in the answer")
                    break
    else:
        print(f"ℹ️ No study guide context found, using RAG pipeline")

    # Generate answer based on prior history and context, respecting the token limit
    answer, api_colivara_page = draft_ans(user_message, conversation_history=history, study_guide_context=study_guide_context, max_tokens=max_tokens)
    
    # Use the colivara page from the API if we didn't already find one
    if not colivara_source_page and api_colivara_page:
        colivara_source_page = api_colivara_page

    # Check if the response already has the source page information
    has_source_citation = False
    if study_guide_page and answer.startswith(f"Based on page {study_guide_page}"):
        has_source_citation = True
        print(f"Answer includes source citation for page {study_guide_page}")

    # Update and save chat history, but avoid duplicates
    if not is_duplicate:
        # Only add to history if not a duplicate question
        history.append({"role": "user", "content": user_message})
        history.append({"role": "assistant", "content": answer})
        save_chat_history(user_id, test_id, question_id, history)
        print(f"Updated chat history with new message and response")
    else:
        # If duplicate, just replace the last assistant response
        # Find the last assistant message
        for i in range(len(history) - 1, -1, -1):
            if history[i]["role"] == "assistant":
                history[i]["content"] = answer
                break
                
        save_chat_history(user_id, test_id, question_id, history)
        print(f"⚠️ Detected duplicate question - replaced last assistant response instead of adding new entries")
    
    # Prepare the response with source page information
    response_data = {
        "answer": answer,
        "chat_history": history,
    }
    
    # Include source context data
    if study_guide_context:
        source_context = {
            "topic": study_guide_context.topic,
            "key_points": study_guide_context.key_points if study_guide_context.key_points else [],
            "source_page": study_guide_page,
        }
        
        # Add Colivara source page if available
        if colivara_source_page:
            source_context["colivara_source_page"] = colivara_source_page
            
        response_data["source_context"] = source_context
    elif colivara_source_page:
        # If no study guide context but we have colivara page
        response_data["source_context"] = {
            "colivara_source_page": colivara_source_page
        }
    
    return answer, colivara_source_page

##################################################