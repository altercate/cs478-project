import os
import json
from openai import OpenAI

# Initialize OpenAI client
llm_client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

PROMPT_TEMPLATE = """
You are an expert grader tasked with evaluating answers to a given question. Your goal is to analyze the student's answer and assign an integer label according to these rules:

- 0: correct — if the student's answer is a complete paraphrase of the reference answer and answers the question correctly.
- 1: incorrect — if the student's answer is partially correct, contradictory, irrelevant to the question, or out of the domain.

Your comment should directly address the student. If the judgment is 0, return "Great job!" as the comment, and leave "reference_part" and "student_part" empty. If the judgment is 1, your comment should clearly describe the specific problem with the student's answer. "reference_part" should closely match the correct part from the reference answer, and "student_part" should exactly reflect what the student wrote incorrectly.

Return your result ONLY as a JSON object in the following format:
{{ "judgment": integer, "comment": string, "reference_part": string, "student_part": string }}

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

Respond with only the JSON object and nothing else.
"""

def evaluate_student_answer(question, reference_answer, student_answer):
    prompt = PROMPT_TEMPLATE.format(
        question=question,
        reference_answer=reference_answer,
        student_answer=student_answer
    )

    try:
        completion = llm_client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.3
        )

        json_response = completion.choices[0].message.content.strip()
        result = json.loads(json_response)

        judgment = result.get("judgment", -1)
        comment = result.get("comment", "")
        reference_part = result.get("reference_part", "")
        student_part = result.get("student_part", "")

    except Exception as e:
        judgment = -1
        comment = f"An error occurred: {str(e)}"
        reference_part = ""
        student_part = ""

    return judgment, comment, reference_part, student_part

