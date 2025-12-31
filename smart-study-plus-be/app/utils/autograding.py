import os
import json
import logging
import time
import requests
from openai import OpenAI
import base64
import mimetypes
import io
from PIL import Image

# Set up logging
logger = logging.getLogger(__name__)

# Initialize OpenAI client
# Ensure OPENAI_API_KEY is set in your environment variables
llm_client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

# Check if OpenAI API is available
def is_openai_available():
    """Check if the OpenAI API is available by making a simple request"""
    if not os.environ.get("OPENAI_API_KEY"):
        logger.error("OPENAI_API_KEY environment variable not set.")
        return False
    try:
        start_time = time.time()
        llm_client.models.list(timeout=5)  # 5 second timeout
        elapsed_time = time.time() - start_time
        logger.info(f"OpenAI API check successful in {elapsed_time:.2f} seconds")
        return True
    except requests.exceptions.Timeout:
        logger.error("OpenAI API check timed out after 5 seconds")
        return False
    except requests.exceptions.ConnectionError:
        logger.error("OpenAI API check failed: Connection error")
        return False
    except Exception as e:
        logger.error(f"OpenAI API check failed: {str(e)}")
        return False

PROMPT_TEMPLATE = """
You are an expert grader tasked with evaluating answers to a given question. Your goal is to analyze the student's answer (which might be text, an image, or both) and assign a score between 0.0 and 1.0 according to these rules:

- 1.0: correct — if the student's answer is a complete paraphrase of the reference answer and answers the question correctly, OR if the student gives a rough idea and intuition to the correct answer.
- 0.0: incorrect — if the student's answer is contradictory, irrelevant to the question, or out of the domain.
- 0.5: partially_correct — if the student's intuition and ideas are correct but might not have used correct terminology or lack details. Award partial credit (e.g., 0.5) if the answer shows some understanding but is incomplete or contains minor errors.

Your comment should directly address the student. If the score is 1.0, return "Great job!" as the comment, and leave "reference_part" and "student_part" empty. If the score is less than 1.0, your comment should clearly describe the specific problem with the student's answer. "reference_part" should closely match the correct part from the reference answer, and "student_part" should exactly reflect what the student wrote incorrectly or is missing.

Return your result ONLY as a JSON object in the following format:
{{ "score": float, "comment": string, "reference_part": string, "student_part": string }}

Question:
<question>
{question}
</question>

Reference answer:
<reference_answer>
{reference_answer}
</reference_answer>

Student answer:
<student_answer>
{student_answer}
</student_answer>
{image_prompt_part}

Respond with only the JSON object and nothing else.
"""

SUPPORTED_IMAGE_FORMATS = ["jpeg", "png", "gif", "webp"]

def convert_image_to_supported_format(image_data: bytes, original_mime_type: str, output_format="JPEG") -> tuple[bytes, str]:
    """Converts image data bytes to a supported format if necessary."""
    img = Image.open(io.BytesIO(image_data))
    if img.format.lower() in SUPPORTED_IMAGE_FORMATS and img.mode == "RGB":
        return image_data, original_mime_type # No conversion needed

    if img.mode != "RGB":
        img = img.convert("RGB")

    output_buffer = io.BytesIO()
    img.save(output_buffer, format=output_format)
    output_mime_type = f"image/{output_format.lower()}"
    logger.info(f"Converted image from {original_mime_type} to {output_mime_type}")
    return output_buffer.getvalue(), output_mime_type


def evaluate_student_answer(question, reference_answer, student_answer=None, image_data_uri=None):
    """
    Evaluate a student's short answer response (text and/or image) against a reference answer using GPT-4o.

    Args:
        question (str): The original question text.
        reference_answer (str): The reference/ideal answer.
        student_answer (str, optional): The student's submitted text answer.
        image_data_uri (str, optional): Base64 encoded image data URI (e.g., "data:image/jpeg;base64,...").

    Returns:
        tuple: (score, comment, reference_part, student_part)
    """
    # Default values for failed evaluation
    default_return = (-1.0, "Evaluation failed.", "", "")
    
    try:
        if not question or not reference_answer:
             logger.warning("Missing question or reference_answer for auto-grading.")
             return default_return
        if not student_answer and not image_data_uri:
             logger.warning("Missing student answer (both text and image) for auto-grading.")
             # Return 0 score if no answer provided, but indicate no answer
             return (0.0, "No answer provided by student.", "", "") 

        # Log inputs
        logger.info(f"Starting evaluation for question: '{question[:50]}...'")
        logger.info(f"Student text: '{student_answer[:50] if student_answer else 'N/A'}'")
        logger.info(f"Image provided: {bool(image_data_uri)}")

        # Prepare content for OpenAI API call
        content = []
        image_prompt_part = ""

        # Handle image data
        processed_image_data_uri = None
        if image_data_uri:
            try:
                # Extract mime type and base64 data
                header, base64_data = image_data_uri.split(',', 1)
                mime_type = header.split(';')[0].split(':')[1]
                image_bytes = base64.b64decode(base64_data)

                # Convert if necessary
                img_format = mime_type.split('/')[1]
                if img_format not in SUPPORTED_IMAGE_FORMATS:
                     image_bytes, mime_type = convert_image_to_supported_format(image_bytes, mime_type)
                     base64_data = base64.b64encode(image_bytes).decode('utf-8')
                     processed_image_data_uri = f"data:{mime_type};base64,{base64_data}"
                else:
                     processed_image_data_uri = image_data_uri

                # Add image to content
                if processed_image_data_uri:
                    content.append({
                        "type": "image_url",
                        "image_url": {"url": processed_image_data_uri}
                    })
                    image_prompt_part = "\n\n(Student also provided an image - analyze it as part of their answer)"
            except Exception as e:
                logger.error(f"Failed to decode or process image data URI: {e}")
                return (-1.0, "There was an issue processing the image data.", "", "")

        # Prepare the text prompt
        student_answer_for_prompt = student_answer if student_answer else "(See attached image for student's answer)"
        prompt = PROMPT_TEMPLATE.format(
            question=question,
            reference_answer=reference_answer,
            student_answer=student_answer_for_prompt,
            image_prompt_part=image_prompt_part
        )
        content.insert(0, {"type": "text", "text": prompt}) # Text always comes first

        # Call OpenAI API
        logger.info(f"Sending evaluation request to OpenAI (text: {bool(student_answer)}, image: {bool(processed_image_data_uri)})")
        try:
            completion = llm_client.chat.completions.create(
                model="gpt-4o",
                messages=[{"role": "user", "content": content}],
                response_format={"type": "json_object"},
                temperature=0.3,
                timeout=30
            )
            json_response = completion.choices[0].message.content.strip()
            logger.info(f"Received OpenAI response: {json_response[:100]}...")

            # Parse and validate response
            result = json.loads(json_response)
            score = result.get("score", -1.0) # Get score, default to -1.0 on error
            # Validate score is float between 0.0 and 1.0
            try:
                score = float(score)
                if not (0.0 <= score <= 1.0):
                    logger.warning(f"Unexpected score value: {score}. Clamping to [0.0, 1.0].")
                    score = max(0.0, min(1.0, score)) # Clamp score to valid range
            except (ValueError, TypeError):
                logger.error(f"Invalid score format received: {score}. Defaulting to 0.0.")
                score = 0.0 # Default to 0 if format is wrong
                
            comment = result.get("comment", "")
            reference_part = result.get("reference_part", "")
            student_part = result.get("student_part", "")

            # Default comment for perfect score
            if score == 1.0 and not comment:
                comment = "Great job!"

            logger.info(f"Evaluation complete. Score: {score}")
            return score, comment, reference_part, student_part

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON response: {e}. Response: {json_response[:100]}...")
            return default_return
        except Exception as api_err:
            logger.error(f"Error calling OpenAI API: {str(api_err)}")
            return (-1.0, "Could not evaluate the answer due to an API error.", "", "")

    except Exception as e:
        logger.exception(f"Unexpected error during evaluation: {str(e)}")
        return default_return 