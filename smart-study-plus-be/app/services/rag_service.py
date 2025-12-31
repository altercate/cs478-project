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
        
        # Extract text content - assuming 'result.text' is the correct attribute
        text_content = getattr(result, 'text', None) # Safely get text attribute
        if text_content is None:
             print(f"⚠️ Note: result object for page {result.page_number} of {result.document_name} did not contain expected 'text' attribute.")

        context.append({
            "metadata": f"{result.document_name} - Page {result.page_number}",
            "base64": base64_img,
            "text": text_content  # Add text content to the dictionary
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
    test = db.practice_tests.find_one({"practice_test_id": test_id})
    if not test:
        print(f"❌ Test not found with ID: {test_id}")
        return None
        
    study_guide_id = test.get("study_guide_id")
    study_guide_title = test.get("study_guide_title") # Get title as well
    if not study_guide_id and not study_guide_title:
        print(f"❌ Neither study_guide_id nor study_guide_title found in test: {test_id}")
        return None

    print(f"ℹ️ Found test details - ID: {study_guide_id}, Title: '{study_guide_title}'")

    # Try both collections with proper ObjectId handling or title lookup
    study_guide = None
    guide_type = None

    # --- Try lookup by ID first (preferred) ---
    if study_guide_id:
        print(f"ℹ️ Attempting lookup using study_guide_id: {study_guide_id}")
        try:
            # Try converting to ObjectId if it's a valid string representation
            if isinstance(study_guide_id, str) and len(study_guide_id) == 24:
                try:
                    object_id = ObjectId(study_guide_id)
                    study_guide = db.study_guides.find_one({"_id": object_id})
                    if study_guide:
                        guide_type = "standard"
                    else:
                        study_guide = db.study_guides_slides.find_one({"_id": object_id})
                        if study_guide:
                            guide_type = "slides"
                except Exception:
                     # If ObjectId conversion fails, try as string ID
                     print(f"⚠️ Could not convert {study_guide_id} to ObjectId, trying as string.")
                     study_guide = db.study_guides.find_one({"_id": study_guide_id})
                     if study_guide:
                         guide_type = "standard"
                     else:
                         study_guide = db.study_guides_slides.find_one({"_id": study_guide_id})
                         if study_guide:
                             guide_type = "slides"
            else:
                 # If not a valid ObjectId string, treat as potential custom string ID
                 study_guide = db.study_guides.find_one({"_id": study_guide_id})
                 if study_guide:
                     guide_type = "standard"
                 else:
                     study_guide = db.study_guides_slides.find_one({"_id": study_guide_id})
                     if study_guide:
                         guide_type = "slides"

            if study_guide:
                 print(f"✅ Found study guide by ID: {study_guide_id} (Type: {guide_type})")

        except Exception as e:
            print(f"⚠️ Error during ID lookup for {study_guide_id}: {e}")
            study_guide = None # Ensure study_guide is None if ID lookup fails

    # --- If ID lookup failed or ID was missing, try by Title ---
    if not study_guide and study_guide_title:
        print(f"ℹ️ Study guide ID missing or lookup failed. Attempting lookup using study_guide_title: '{study_guide_title}'")
        try:
            # Case-insensitive title match might be more robust, but requires index/can be slow
            # Using exact match for now
            study_guide = db.study_guides.find_one({"title": study_guide_title})
            if study_guide:
                guide_type = "standard"
            else:
                study_guide = db.study_guides_slides.find_one({"title": study_guide_title})
                if study_guide:
                    guide_type = "slides"

            if study_guide:
                 print(f"✅ Found study guide by title: '{study_guide_title}' (Type: {guide_type})")
                 # Optionally update study_guide_id if found by title for consistency downstream?
                 # study_guide_id = study_guide.get('_id')
            else:
                 print(f"❌ Could not find study guide by title: '{study_guide_title}'")
        except Exception as e:
            print(f"⚠️ Error during title lookup for '{study_guide_title}': {e}")
            study_guide = None # Ensure study_guide is None if title lookup fails

    # --- Final check ---
    if not study_guide:
        # Log error based on whether ID or title was attempted
        if study_guide_id:
             print(f"❌ Study guide not found with ID: {study_guide_id} (and title lookup failed or title was missing)")
        elif study_guide_title:
             print(f"❌ Study guide not found with title: '{study_guide_title}' (ID was missing)")
        # This case is already handled at the top
        # else:
        #      print(f"❌ Neither study_guide_id nor study_guide_title found in test: {test_id}")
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
    
    # Find the matching section for the question or query
    matching_section = None
    matching_page = None
    full_context_text = ""

    guide_type = test.get("guide_type") # Check guide type early
    test_section_title = test.get("section_title")

    # Ensure guide_type is determined if not already set (e.g., found by title)
    if not guide_type and study_guide:
        if "chapters" in study_guide:
            guide_type = "standard"
        elif "topics" in study_guide:
            guide_type = "slides"
        else:
             # Fallback if structure is unclear - check collection name?
             # This part might need refinement based on how guides are stored
             guide_type = "standard" # Default guess
             print(f"⚠️ Could not definitively determine guide type for title '{study_guide_title}'. Assuming '{guide_type}'.")

    test_section_title = test.get("section_title") # Title from the test document
    print(f"ℹ️ Attempting to match section/topic title from test: '{test_section_title}' against guide type '{guide_type}'")

    # --- Conditional Logic based on Guide Type ---
    if guide_type == "standard":
        print(f"Processing standard guide structure...")
        # Iterate through chapters and sections (Existing Logic)
        for chapter in study_guide.get("chapters", []):
            for section in chapter.get("sections", []):
                # --- Matching Logic for Standard Guides ---
                # 1. Match section title directly
                if test_section_title and section.get("title") == test_section_title:
                    matching_section = section
                    # Get page number: Priority: test -> section.source_pages[0] -> section.source_page
                    if "source_page" in test:
                        matching_page = test.get("source_page")
                    elif "source_pages" in section and section["source_pages"]:
                        matching_page = section["source_pages"][0]
                    elif "source_page" in section:
                        matching_page = section.get("source_page")
                    print(f"✅ [Standard] Found matching section by title: '{section.get('title')}', page: {matching_page}")
                    break # Found match by title, exit section loop

                # 2. Match by question text within the section's quizzes (if no title match yet)
                if not matching_section:
                     current_question_text = question_text or (question_obj.get("question") if question_obj else None)
                     if current_question_text:
                         for quiz_item in section.get("quizzes", []):
                             if isinstance(quiz_item, dict) and "quizzes" in quiz_item:
                                 quizzes_obj = quiz_item.get("quizzes", {})
                                 # Check multiple_choice
                                 for q in quizzes_obj.get("multiple_choice", []):
                                     q_text = q.get("question")
                                     if q_text and (current_question_text == q_text or current_question_text in q_text):
                                         matching_section = section
                                         matching_page = q.get("source_page")
                                         if not matching_page:
                                              if "source_pages" in section and section["source_pages"]:
                                                   matching_page = section["source_pages"][0]
                                              elif "source_page" in section:
                                                   matching_page = section.get("source_page")
                                         print(f"✅ [Standard] Found matching section by MC question: '{section.get('title')}', page: {matching_page}")
                                         break
                                 if matching_section: break
                                 # Check short_answer
                                 if not matching_section:
                                      for q in quizzes_obj.get("short_answer", []):
                                           q_text = q.get("question")
                                           if q_text and (current_question_text == q_text or current_question_text in q_text):
                                                matching_section = section
                                                matching_page = q.get("source_page")
                                                if not matching_page:
                                                     if "source_pages" in section and section["source_pages"]:
                                                          matching_page = section["source_pages"][0]
                                                     elif "source_page" in section:
                                                          matching_page = section.get("source_page")
                                                print(f"✅ [Standard] Found matching section by SA question: '{section.get('title')}', page: {matching_page}")
                                                break
                                      if matching_section: break
                             if matching_section: break

                if matching_section: break # Found match, exit section loop
            if matching_section: break # Found match, exit chapter loop

    elif guide_type == "slides":
        print(f"Processing slides guide structure...")
        # Iterate through topics (New Logic for Slides)
        for topic in study_guide.get("topics", []):
            # --- Matching Logic for Slides Guides ---
            # 1. Match topic title directly
            if test_section_title and topic.get("title") == test_section_title:
                matching_section = topic # Assign matched topic to the same variable
                # Get page number: Priority: test -> topic.source_pages[0] -> topic.source_page
                if "source_page" in test:
                    matching_page = test.get("source_page")
                elif "source_pages" in topic and topic["source_pages"]:
                    matching_page = topic["source_pages"][0]
                elif "source_page" in topic:
                    matching_page = topic.get("source_page")
                print(f"✅ [Slides] Found matching topic by title: '{topic.get('title')}', page: {matching_page}")
                break # Found match by title, exit topic loop

            # 2. Match by question text within the topic's quizzes (if no title match yet)
            if not matching_section:
                 current_question_text = question_text or (question_obj.get("question") if question_obj else None)
                 if current_question_text:
                     for quiz_item in topic.get("quizzes", []): # Look in topic quizzes
                         if isinstance(quiz_item, dict) and "quizzes" in quiz_item:
                             quizzes_obj = quiz_item.get("quizzes", {})
                             # Check multiple_choice
                             for q in quizzes_obj.get("multiple_choice", []):
                                 q_text = q.get("question")
                                 if q_text and (current_question_text == q_text or current_question_text in q_text):
                                     matching_section = topic # Assign matched topic
                                     matching_page = q.get("source_page")
                                     if not matching_page:
                                          if "source_pages" in topic and topic["source_pages"]:
                                               matching_page = topic["source_pages"][0]
                                          elif "source_page" in topic:
                                               matching_page = topic.get("source_page")
                                     print(f"✅ [Slides] Found matching topic by MC question: '{topic.get('title')}', page: {matching_page}")
                                     break
                             if matching_section: break
                             # Check short_answer
                             if not matching_section:
                                  for q in quizzes_obj.get("short_answer", []):
                                       q_text = q.get("question")
                                       if q_text and (current_question_text == q_text or current_question_text in q_text):
                                            matching_section = topic # Assign matched topic
                                            matching_page = q.get("source_page")
                                            if not matching_page:
                                                 if "source_pages" in topic and topic["source_pages"]:
                                                      matching_page = topic["source_pages"][0]
                                                 elif "source_page" in topic:
                                                      matching_page = topic.get("source_page")
                                            print(f"✅ [Slides] Found matching topic by SA question: '{topic.get('title')}', page: {matching_page}")
                                            break
                                  if matching_section: break
                         if matching_section: break

            if matching_section: break # Found match, exit topic loop
    else:
         print(f"⚠️ Unknown or undetermined guide type: '{guide_type}'. Cannot perform context matching.")

    # --- Fallback - removed the 'use first topic' fallback as it's less reliable ---
    # If after checking all sections, no match is found, we proceed without specific section context.
    # RAG fallback in draft_ans will handle this.

    if not matching_section:
         print(f"⚠️ Could not find a specific matching section in the study guide for question_id '{question_id}'. Will rely on RAG fallback if needed.")
         return None # Return None if no section is explicitly matched

    # If we found a matching section, collect ALL text from it
    print(f"ℹ️ Using context from matched section: '{matching_section.get('title', 'Unknown Section')}'")

    # Collect topic title and other metadata from the SECTION
    topic_title = matching_section.get("title", "Unknown Topic") # Use section title as topic title
    key_points = matching_section.get("key_concepts", []) # Use key_concepts
    
    # Use the source page from our matching logic
    source_page = matching_page
    
    # BUILD COMPREHENSIVE CONTEXT TEXT from ALL available sources within the SECTION
    # 1. Start with section explanation (if available, adapt field name if needed)
    # Assuming 'explanation' might be a field directly under section, otherwise remove/adapt
    if matching_section.get("explanation"): 
        full_context_text += matching_section["explanation"] + "\n\n"
        
    # 2. Add all source texts from the section
    if isinstance(matching_section.get("source_texts"), list):
        for text in matching_section["source_texts"]: # Renamed loop variable
            full_context_text += text + "\n\n"
    # Remove the singular 'source_text' check if structure only has 'source_texts' list
    # elif matching_section.get("source_text"):
    #     full_context_text += matching_section["source_text"] + "\n\n"
        
    # 3. Add content from all quizzes within the section
    for quiz_item in matching_section.get("quizzes", []):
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
            
            # Check if the quiz_item itself has source_text directly (old format?)
            elif quiz_item.get("source_text"):
                full_context_text += quiz_item["source_text"] + "\n\n"
    
    # Log what we've found for debugging
    print(f"Using study guide context for answer generation (topic/section: {topic_title}, page: {source_page})")
    
    # Create the context object with full text
    context = StudyGuideContext(
        topic=topic_title,
        key_points=key_points,
        source_page=source_page,
                document_name=document_name, # Keep using document_name from top level
        full_text=full_context_text.strip() # Add full text to the context, strip whitespace
    )
    
    # Log the first and last part of the context
    if full_context_text:
        preview_length = min(100, len(full_context_text))
        print(f"Context preview (first {preview_length} chars): {full_context_text[:preview_length]}...")
        print(f"Context preview (last {preview_length} chars): ...{full_context_text[-preview_length:]}")
    else:
         print("⚠️ Warning: Matching section found, but no text content extracted for context.")
    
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
    
# If we couldn't find a matching section (this part is now reached if loop completes without match)
# return None # Already handled by explicit return None above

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
    detected_language = "vi"
    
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

def draft_ans(user_message, conversation_history=[], study_guide_context=None, max_tokens=300, original_question=None, student_answer=None, is_correct=None):
    """Draft an answer using the LLM with the provided context and history."""
    # DETAILED DEBUG: Log all parameters in full detail
    print(f"================================")
    print(f"[DETAILED DEBUG] draft_ans FULL PARAMETERS:")
    print(f"[DETAILED DEBUG] user_message: '{user_message}'")
    print(f"[DETAILED DEBUG] original_question type: {type(original_question).__name__}")
    print(f"[DETAILED DEBUG] original_question value: '{original_question}'")
    print(f"[DETAILED DEBUG] student_answer type: {type(student_answer).__name__}")
    print(f"[DETAILED DEBUG] student_answer value: '{student_answer}'")
    print(f"[DETAILED DEBUG] is_correct type: {type(is_correct).__name__}")
    print(f"[DETAILED DEBUG] is_correct value: {is_correct}")
    print(f"[DETAILED DEBUG] conversation history length: {len(conversation_history)} messages")
    print(f"================================")
    
    # DEBUG: Log the incoming test parameters to help diagnose issues
    print(f"[DEBUG] draft_ans received: user_message={user_message[:50]}...")
    print(f"[DEBUG] original_question={original_question[:50] if original_question else None}...")
    print(f"[DEBUG] student_answer={student_answer}")
    print(f"[DEBUG] is_correct={is_correct}")

    # Helper function to chunk text by paragraphs - defined early
    def chunk_by_paragraphs(text, surrounding_paragraphs=2):
        if not text:
            return []
        
        paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
        
        if len(paragraphs) <= 10: # Increased from 7 to 10 for better coverage
            return [text]
            
        # Otherwise, extract relevant paragraphs based on keyword matching
        chunks = []
        # Corrected: use 'text' parameter for query_keywords, not user_message from outer scope
        query_keywords = [kw.lower() for kw in text.lower().split() if len(kw) > 3] 
        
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
            requirement_keywords = ["version", "requirement", "need", "must", "requires", "use"]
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
        if len(paragraphs) > 0 and len(paragraphs) - 1 not in processed_indices : # Ensure paragraphs is not empty
            last_para = paragraphs[-1]
            chunks.append(last_para)
        
        # If no chunks were created, fall back to the entire text
        if not chunks and text: # if no chunks but text exists, return the original text as one chunk
            chunks = [text]
            
        return chunks

    # --- Initialize variables for context and source ---
    raw_context_text_for_lang_detect = "" # Unchunked text for language detection
    source_text_for_prompt = ""         # Chunked text for LLM prompt
    source_page = None
    
    if study_guide_context:
        source_page = study_guide_context.source_page
        
        # Attempt to get raw text from study guide for language detection and chunking
        temp_context_text = ""
        if hasattr(study_guide_context, 'full_text') and study_guide_context.full_text:
            temp_context_text = study_guide_context.full_text
        elif hasattr(study_guide_context, 'text'):
            temp_context_text = study_guide_context.text
        elif hasattr(study_guide_context, 'source_text'):
            temp_context_text = study_guide_context.source_text
        elif hasattr(study_guide_context, 'content_text'): # Another potential field
            temp_context_text = study_guide_context.content_text
        
        # If direct fields fail, try get_context_from_study_guide which might call Colivara
        if not temp_context_text:
            print("No direct text in study_guide_context, trying get_context_from_study_guide...")
            context_from_colivara_call = get_context_from_study_guide(study_guide_context)
            if context_from_colivara_call: # This returns a list of dicts
                for item in context_from_colivara_call:
                    if item.get('text'):
                        temp_context_text += item.get('text') + "\n\n"
        
        raw_context_text_for_lang_detect = temp_context_text.strip() # Store unchunked for lang detect
        
        if raw_context_text_for_lang_detect:
            context_chunks = chunk_by_paragraphs(raw_context_text_for_lang_detect)
            source_text_for_prompt = "\n\n".join(context_chunks)
            print(f"Prepared source_text_for_prompt from study guide ({len(source_text_for_prompt)} chars)")
        else:
            print("❌ No context text available from study guide fields or Colivara call.")
    
    # --- Language Detection ---
    detected_language = "vi"  # Default to English
    text_for_detection_parts = [user_message]
    if conversation_history:
        for msg in conversation_history[-2:]: # Last two messages
            if msg.get("content"): # Ensure content exists
                text_for_detection_parts.append(msg["content"])
    if raw_context_text_for_lang_detect: # Use the (potentially long) raw context
        text_for_detection_parts.append(raw_context_text_for_lang_detect[:1000]) # Snippet of raw context

    full_text_for_detection = " ".join(filter(None, text_for_detection_parts)).strip()

    if len(full_text_for_detection) > 10: # Need some text to detect
        try:
            lang = langdetect.detect(full_text_for_detection)
            if lang == "vi":
                detected_language = "vi"
            print(f"ℹ️ Detected language: {detected_language} from text snippet: '{full_text_for_detection[:100]}...'")
        except Exception as e:
            print(f"⚠️ Language detection failed: {e}. Defaulting to English. Text snippet: '{full_text_for_detection[:100]}...'")
    else:
        print(f"ℹ️ Not enough text for language detection (length: {len(full_text_for_detection)}). Defaulting to English.")
    # --- End Language Detection ---

    # --- System Prompt and Localized Instructions (defined based on detected_language) ---
    page_citation_instruction_template = "" # Will be set below

    if detected_language == "vi":
        system_prompt = """Bạn là một trợ lý giáo dục hữu ích, cung cấp câu trả lời chính xác dựa trên tài liệu khóa học. Luôn trả lời bằng tiếng Việt.
Khi trả lời câu hỏi, luôn xem xét:
1. Câu hỏi kiểm tra gốc mà học sinh gặp phải
2. Câu trả lời của học sinh (ví dụ: A, B, C, D)
3. Liệu câu trả lời của họ có đúng hay không
Sử dụng ngữ cảnh kiểm tra này cho tất cả các phản hồi, không chỉ khi được hỏi trực tiếp về thông tin kiểm tra. Tích hợp kiến thức này vào giải thích của bạn để cung cấp sự hỗ trợ phù hợp, cá nhân hóa hơn nhằm giải quyết những quan niệm sai lầm tiềm ẩn thể hiện trong câu trả lời của họ.
Nếu học sinh hỏi trực tiếp về câu trả lời của họ, câu hỏi gốc, hoặc liệu họ có đúng hay không, hãy cung cấp thông tin này một cách rõ ràng và trực tiếp."""
        requirement_check_instruction = "QUAN TRỌNG: Đọc kỹ toàn bộ văn bản để tìm thông tin quan trọng. Đặc biệt chú ý đến các yêu cầu, giới hạn sử dụng, phiên bản hoặc điều kiện tiên quyết được đề cập trong tài liệu."
        # page_citation_text = f"trang {source_page}" if source_page else "trang không xác định" # For logging/internal if needed
        prompt_start = "Sử dụng tài liệu nguồn được cung cấp, hãy trả lời câu hỏi của học sinh. Đảm bảo câu trả lời của bạn chính xác và dựa trên tài liệu khóa học."
        page_citation_instruction_template = " Bạn PHẢI bắt đầu câu trả lời của mình bằng 'Dựa trên trang {source_page},' và sau đó tiếp tục với phản hồi của bạn."
        final_lang_instruction = "QUAN TRỌNG: Luôn trả lời bằng tiếng Việt."
        test_info_labels = {
            "context": "BỐI CẢNH KIỂM TRA QUAN TRỌNG (tham khảo điều này trong câu trả lời của bạn khi có liên quan):", "no_info": "Không có thông tin kiểm tra.",
            "topic": "Chủ đề", "key_points": "Các điểm chính", "source_page_bg": "Trang nguồn", "not_specified": "Không xác định", "none": "Không có",
            "source_text_label": "Văn bản nguồn sau đây được trích trực tiếp từ tài liệu khóa học. Hãy dựa vào nội dung này để trả lời.",
            "student_prefix": "Học sinh: ", "ai_prefix": "AI: "
        }
    else: # English (default)
        system_prompt = """You are a helpful educational assistant, providing accurate answers based on course materials. Always respond in English.
When answering questions, always consider:
1. The original test question the student faced
2. The student's answer (e.g., A, B, C, D)
3. Whether their answer was correct or not
Use this test context for all responses, not just when directly asked about test information. Integrate this knowledge into your explanations to provide more relevant, personalized assistance that addresses potential misconceptions shown in their answer.
If the student asks directly about their answer, the original question, or whether they were correct, provide this information clearly and directly."""
        requirement_check_instruction = "IMPORTANT: Read the full text carefully to find important information. Pay special attention to requirements, usage limits, versions, or prerequisites mentioned throughout the document."
        # page_citation_text = f"page {source_page}" if source_page else "unknown page" # For logging/internal if needed
        prompt_start = "Using the provided source material, answer the student's question. Ensure your answer is accurate and based on the course materials."
        page_citation_instruction_template = " You MUST start your answer with 'Based on page {source_page},' and then continue with your response."
        final_lang_instruction = "IMPORTANT: Always respond in English."
        test_info_labels = {
            "context": "IMPORTANT TEST CONTEXT (refer to this in your answer when relevant):", "no_info": "No test information available.",
            "topic": "Topic", "key_points": "Key points", "source_page_bg": "Source page", "not_specified": "Not specified", "none": "None",
            "source_text_label": "The following source text is extracted directly from the course materials. Base your answer on this content.",
            "student_prefix": "Student: ", "ai_prefix": "AI: "
        }
    
    page_citation_instruction = page_citation_instruction_template.format(source_page=source_page) if source_page else ""
    
    # --- FALLBACK TO RAG if no study guide context OR if source_text_for_prompt is empty ---
    if not source_text_for_prompt:
        print("ℹ️ No study guide context text found or it was empty. Attempting RAG fallback.")
        collection_name = "Stat" # Default, can be refined based on typical content
        if study_guide_context and hasattr(study_guide_context, 'collection_name') and study_guide_context.collection_name:
            collection_name = study_guide_context.collection_name
        
        context_rag = run_rag_pipeline(user_message, collection_name=collection_name) # Assumes run_rag_pipeline is defined
        if context_rag: # RAG typically returns a list of dicts
            if not source_page: # Try to get source_page from RAG if not already set from study guide
                for ctx_item in context_rag:
                    if ctx_item.get('metadata') and ' - Page ' in ctx_item.get('metadata'):
                        try:
                            rag_page_num_str = ctx_item.get('metadata').split(' - Page ')[1]
                            # Potentially validate rag_page_num_str if it can be non-numeric
                            source_page = rag_page_num_str 
                            # Update localized citation instructions if source_page was found now
                            page_citation_instruction = page_citation_instruction_template.format(source_page=source_page)
                            print(f"ℹ️ Using source page {source_page} found via RAG.")
                            break # Use the first page found
                        except IndexError: # Handle cases where split doesn't return enough parts
                            print(f"⚠️ Could not parse page number from RAG metadata: {ctx_item.get('metadata')}")
                        except Exception as e_parse:
                             print(f"⚠️ Error parsing page from RAG metadata: {e_parse}")
            
            rag_text_parts = [ctx_item['text'] for ctx_item in context_rag if ctx_item.get('text')]
            source_text_for_prompt = "\n\n".join(rag_text_parts) # Combine text snippets
            if source_text_for_prompt:
                 print(f"ℹ️ Using context retrieved from RAG pipeline ({len(source_text_for_prompt)} chars).")
            else:
                 print("⚠️ RAG pipeline returned context but no extractable text.")
        else:
            print("❌ RAG pipeline also returned no context.")

    # --- Build conversation context ---
    conversation_prompt = ""
    if conversation_history:
        for message in conversation_history:
            role = message["role"]
            content = message.get("content", "") # Ensure content exists
            prefix = test_info_labels['student_prefix'] if role == "user" else test_info_labels['ai_prefix']
            conversation_prompt += f"{prefix}{content}\n"
    
    # --- Prepare Test Information string (labels are in English, LLM will translate if needed based on overall language instruction) ---
    test_info_for_prompt = ""
    if original_question:
        test_info_for_prompt += f"ORIGINAL TEST QUESTION: {original_question}\n"
        if student_answer:
            test_info_for_prompt += f"STUDENT'S ANSWER: {student_answer}\n"
            if is_correct is not None:
                test_info_for_prompt += f"ANSWER CORRECTNESS: {'Correct' if is_correct else 'Incorrect'}\n"

    # --- Build the complete prompt ---
    include_requirements_check = True # Always include this check for now

    current_prompt_source_text = source_text_for_prompt # Use a mutable var for truncation loop

    # Construct the prompt initially
    def build_prompt_string(src_text):
        return f"""{prompt_start}{page_citation_instruction}

{test_info_labels['context']}
{test_info_for_prompt if test_info_for_prompt else test_info_labels['no_info']}

{test_info_labels['topic']}: {study_guide_context.topic if study_guide_context and hasattr(study_guide_context, 'topic') else test_info_labels['not_specified']}
{test_info_labels['key_points']}: {study_guide_context.key_points if study_guide_context and hasattr(study_guide_context, 'key_points') else test_info_labels['none']}
{test_info_labels['source_page_bg']}: {source_page if source_page else test_info_labels['not_specified']}

{test_info_labels['source_text_label']}
Source text: {src_text}

{requirement_check_instruction if include_requirements_check else ""}

{final_lang_instruction}

{conversation_prompt}"""

    prompt = build_prompt_string(current_prompt_source_text)
    
    # Ensure we're within token limits by truncating source text if necessary
    max_prompt_tokens = 3000 # Leave room for the response
    while count_tokens(prompt) > max_prompt_tokens and len(current_prompt_source_text) > 200: # Min length for source text
        reduction_factor = 0.75
        # Ensure we make meaningful reduction, at least 50 chars if possible
        new_length = max(0, int(len(current_prompt_source_text) * reduction_factor))
        if len(current_prompt_source_text) - new_length < 50 and new_length > 50: # Avoid tiny trims if not near end
             new_length = len(current_prompt_source_text) - 50
        
        current_prompt_source_text = current_prompt_source_text[:new_length]
        prompt = build_prompt_string(current_prompt_source_text) # Rebuild prompt with shortened source_text
        print(f"Reduced prompt size. New source text length: {len(current_prompt_source_text)}, Token count: {count_tokens(prompt)}")
        
        if len(current_prompt_source_text) <= 200 and count_tokens(prompt) > max_prompt_tokens:
             print("⚠️ Prompt still too large after significant source text reduction. Proceeding with heavily truncated prompt.")
             break # Exit loop if source text is minimal but prompt still too big

    print(f"Sending prompt to LLM. Source text length: {len(current_prompt_source_text)} chars. Total prompt tokens: {count_tokens(prompt)}")
    if len(current_prompt_source_text) < 500: # Log short source texts fully for easier debug
        print(f"Source text for prompt: {current_prompt_source_text}")
    else:
        print(f"Source text excerpt (first 100 chars): {current_prompt_source_text[:100]}...")
    
    # --- Generate response ---
    try:
        # Check if this is directly asking about test information
        is_test_info_question = False
        if user_message and original_question and student_answer is not None and is_correct is not None:
            # print(f"[DEBUG] Checking if '{user_message}' is a test info question (context available)") # Verbose
            strict_test_patterns = [ # Keywords indicating a question about the test performance itself
                "what was my answer", "what did i answer", "which answer did i give",
                "my answer", "option i chose", "option i selected", "the answer i gave",
                "was i correct", "was i right", "did i get it right", "was my answer correct",
                "was i wrong", "did i get it wrong", "was my answer incorrect",
                "original question", "the test question", "what was the question"
            ]
            lower_message = user_message.lower().strip().rstrip('?') # Normalize query
            matched_pattern = None
            for pattern in strict_test_patterns:
                # Check for exact match or starting phrase
                if lower_message == pattern or lower_message.startswith(pattern + " ") or lower_message.startswith(pattern + "?"):
                    matched_pattern = pattern; break
                # Check for phrases like "tell me about my answer", "explain why my answer was wrong"
                if (("my answer" in lower_message or "the answer i gave" in lower_message) and
                    ("tell me" in lower_message or "explain" in lower_message or "why" in lower_message)):
                     matched_pattern = "explain my answer"; break
                if (("original question" in lower_message or "test question" in lower_message) and
                    ("what was" in lower_message or "show me" in lower_message or "repeat" in lower_message)):
                     matched_pattern = "repeat original question"; break
            
            if matched_pattern:
                is_test_info_question = True
                print(f"[DEBUG] ✅ Matched STRICT test pattern: '{matched_pattern}' in '{lower_message}'")
            # else: # Too verbose for normal operation
            #      print(f"[DEBUG] ❌ No strict test pattern matched for: '{lower_message}'")

        # Special handling for test info questions
        if is_test_info_question:
            print(f"[DEBUG] Generating direct test info response in {detected_language}...")
            if detected_language == "vi":
                test_info_response = "Liên quan đến câu hỏi kiểm tra của bạn:\n\n"
                if original_question: test_info_response += f"Câu hỏi gốc là: \"{original_question}\"\n\n"
                else: test_info_response += "Tôi không có thông tin về câu hỏi gốc.\n\n"
                if student_answer:
                    if is_correct is not None:
                        correctness_vi = "đúng" if is_correct else "không đúng"
                        test_info_response += f"Câu trả lời của bạn là: {student_answer}, là {correctness_vi}."
                    else: test_info_response += f"Câu trả lời của bạn là: {student_answer}. Tôi không có thông tin về việc nó có đúng hay không."
                else: test_info_response += "Tôi không có thông tin về câu trả lời bạn đã cung cấp."
            else: # English
                test_info_response = "Regarding your test question:\n\n"
                if original_question: test_info_response += f"The original question was: \"{original_question}\"\n\n"
                else: test_info_response += "I don't have information about the original question.\n\n"
                if student_answer:
                    if is_correct is not None:
                        correctness = "correct" if is_correct else "incorrect"
                        test_info_response += f"Your answer was: {student_answer}, which was {correctness}."
                    else: test_info_response += f"Your answer was: {student_answer}. I don't have information about whether it was correct."
                else: test_info_response += "I don't have information about what answer you provided."
            
            print(f"[DEBUG] Final test info response: {test_info_response}")
            return test_info_response, source_page # Return source_page for consistency

        # If not a strict test info question, proceed with normal LLM generation
        print(f"[DEBUG] Proceeding with standard LLM generation for: '{user_message}' in {detected_language}")
        response = llm_client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}, 
                # {"role": "user", "content": user_message} # User message is already part of conversation_prompt
            ],
            max_tokens=max_tokens,
            temperature=0.3, 
        )
        answer = response.choices[0].message.content
        
        # Ensure page citation is present and correctly formatted if source_page exists
        if source_page:
            if detected_language == "vi":
                citation_prefix_vi_check = f"dựa trên trang {source_page}"
                # More robust check for pre-existing citation to avoid duplication
                if not answer.lower().strip().startswith(citation_prefix_vi_check):
                    answer = f"Dựa trên trang {source_page}, {answer.strip()}"
                    print(f"Added study guide page {source_page} citation to answer text in Vietnamese")
            else: # English
                citation_prefix_en_check = f"based on page {source_page}"
                if not answer.lower().strip().startswith(citation_prefix_en_check):
                    answer = f"Based on page {source_page}, {answer.strip()}"
                    print(f"Added study guide page {source_page} citation to answer text in English")
        elif answer.lower().strip().startswith("based on page") or answer.lower().strip().startswith("dựa trên trang"):
            # Attempt to remove citation if source_page is None but LLM hallucinated it
            print(f"Attempting to remove hallucinated page citation from: {answer[:100]}...")
            # Simple removal: find first comma or period after "page X" or "trang X"
            temp_ans_lower = answer.lower().strip()
            removed = False
            for prefix_keyword in ["based on page", "dựa trên trang"]:
                if temp_ans_lower.startswith(prefix_keyword):
                    # Find end of page number (if any)
                    idx = len(prefix_keyword)
                    while idx < len(temp_ans_lower) and (temp_ans_lower[idx].isdigit() or temp_ans_lower[idx].isspace()):
                        idx +=1
                    # Check for common separators or if it's the only thing
                    if idx < len(temp_ans_lower) and temp_ans_lower[idx] in [',', '.']:
                        answer = answer[idx+1:].strip()
                        print(f"Removed hallucinated citation prefix. New answer: {answer[:100]}...")
                        removed = True; break
                    elif idx == len(temp_ans_lower): # Prefix was the whole answer
                        answer = "I'm sorry, I couldn't find specific information for that." if detected_language == "en" else "Xin lỗi, tôi không tìm thấy thông tin cụ thể cho việc đó."
                        print(f"Replaced hallucinated citation (was whole answer).")
                        removed = True; break
            if removed:
                 print(f"Cleaned answer: {answer[:100]}...")
            else:
                 print(f"Could not confidently remove hallucinated citation.")


        return answer, source_page
    except Exception as e:
        error_msg_en = f"Sorry, I couldn't answer your question at this time. Error: {str(e)}"
        error_msg_vi = f"Xin lỗi, tôi không thể trả lời câu hỏi của bạn vào lúc này. Lỗi: {str(e)}"
        
        current_error_msg = error_msg_en # Default to English error
        # Check 'detected_language' which should be defined in this scope from earlier
        if detected_language == "vi":
            current_error_msg = error_msg_vi
        
        print(f"❌ Error in draft_ans: {str(e)}")
        traceback.print_exc()
        return current_error_msg, None

# Generate answer with chat history and study guide context
def generate_answer_with_history(user_id, test_id, question_id, user_message, study_guide_id=None, max_tokens=300, original_question=None, student_answer=None, is_correct=None):
    """
    Handle AI tutoring chat for a question in result page with study guide context.
    Respects the max_tokens limit for responses.
    
    Parameters:
    - user_id: ID of the user asking the question
    - test_id: ID of the test
    - question_id: ID of the question being discussed
    - user_message: Current message from the user
    - study_guide_id: Optional ID of the study guide
    - max_tokens: Maximum tokens for the response
    - original_question: The original test question text
    - student_answer: The student's answer (A, B, C, D)
    - is_correct: Whether the student's answer was correct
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
    
    # Check if this is a question about the test itself
    is_test_info_question = False
    if user_message and student_answer:
        test_related_patterns = [
            "what was my answer", "what did i answer", "which option did i choose",
            "was my answer correct", "did i get it right", "was i right",
            "what was the original question", "what question did i answer",
            "what was the correct answer", "what should i have answered"
        ]
        
        lower_message = user_message.lower()
        for pattern in test_related_patterns:
            if pattern in lower_message:
                is_test_info_question = True
                print(f"✅ Detected test information question: '{user_message}'")
                break
    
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
    answer, api_colivara_page = draft_ans(
        user_message, 
        conversation_history=history, 
        study_guide_context=study_guide_context, 
        max_tokens=max_tokens,
        original_question=original_question,
        student_answer=student_answer,
        is_correct=is_correct
    )
    
    # Use the colivara page from the API if we didn't already find one
    if not colivara_source_page and api_colivara_page:
        colivara_source_page = api_colivara_page

    # Check if this is a test info question and remove citation if necessary
    if is_test_info_question and answer.lower().startswith("based on page"):
        # If it's a test info question, remove the citation as it's not needed
        # More robust splitting
        prefix_end = -1
        if answer.lower().startswith("based on page,"):
             prefix_end = answer.lower().find(",")
        elif answer.lower().startswith("based on page"):
             # Check if the next char is a space or the end of the string
             page_part_end = len("based on page")
             while page_part_end < len(answer) and answer[page_part_end].isdigit():
                 page_part_end += 1
             # Ensure there's a separator (space, comma, period) or it's the end
             if page_part_end == len(answer) or answer[page_part_end] in [' ', ',', '.']:
                 prefix_end = page_part_end 
        
        if prefix_end != -1:
            answer = answer[prefix_end+1:].strip()
            print(f"Removed citation from test info question response")
        else:
             # Fallback if parsing is tricky, just log
             print(f"WARN: Could not confidently remove citation prefix from test info question: {answer[:50]}...")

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