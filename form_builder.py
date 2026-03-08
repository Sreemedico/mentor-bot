"""
form_builder.py
Google Forms API wrapper for Learning Mentor Bot.
Creates a Google Form from MCQ data and returns the shareable link.
"""

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
import os


SCOPES = [
    "https://www.googleapis.com/auth/forms.body",
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/spreadsheets",
]

CREDENTIALS_FILE = os.path.join(os.path.dirname(__file__), "credentials.json")


def get_forms_service():
    creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=SCOPES)
    return build("forms", "v1", credentials=creds)


def get_drive_service():
    creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=SCOPES)
    return build("drive", "v3", credentials=creds)


def create_mcq_form(title: str, topic_name: str, mcqs: list, student_email: str = None, explanations: list = None) -> dict:
    """
    Creates a Google Form with MCQs.

    Args:
        title: Form title (include difficulty e.g. "MCQ Quiz [Medium] - ENT Nose")
        topic_name: Medical topic name
        mcqs: List of dicts [{question, options:[A,B,C,D], answer, ai_generated}]
        student_email: Optional – share the form with student (if personal account)
        explanations: Optional list of 1-line explanations per MCQ (shown as descriptions)

    Returns:
        dict with 'form_url', 'form_id', 'correct_answers'
    """
    service = get_forms_service()
    drive_service = get_drive_service()

    # 1. Create the blank form
    form_body = {
        "info": {
            "title": f"{title}"
        }
    }
    print(f"DEBUG: Starting form creation for '{topic_name}'...")
    form = service.forms().create(body=form_body).execute()
    form_id = form["formId"]
    print(f"DEBUG: Form created with ID: {form_id}")

    # 2. Build the questions batch update
    requests = []
    correct_answers = {}

    for i, mcq in enumerate(mcqs):
        question_text = mcq["question"]
        if mcq.get("ai_generated"):
            question_text += "\n\u26a0\ufe0f (AI-Generated)"

        # Append explanation as a note in the question text if available
        if explanations and i < len(explanations) and explanations[i]:
            question_text += f"\n\n\ud83d\udca1 {explanations[i]}"

        options = [{"value": str(opt)} for opt in mcq["options"]]

        requests.append({
            "createItem": {
                "item": {
                    "title": question_text,
                    "questionItem": {
                        "question": {
                            "required": True,
                            "choiceQuestion": {
                                "type": "RADIO",
                                "options": options,
                                "shuffle": False
                            }
                        }
                    }
                },
                "location": {"index": i}
            }
        })

        # Store correct answer for scoring later
        correct_answers[i] = mcq["answer"]

    # Apply questions to form
    print(f"DEBUG: Applying {len(requests)} questions to form...")
    service.forms().batchUpdate(
        formId=form_id,
        body={"requests": requests}
    ).execute()

    # 3. Make the form publicly accessible (anyone with link can fill)
    print("DEBUG: Setting form permissions to 'anyone'...")
    drive_service.permissions().create(
        fileId=form_id,
        body={"type": "anyone", "role": "writer"}
    ).execute()

    # 4. Enable response collection
    print("DEBUG: Enabling quiz settings...")
    service.forms().batchUpdate(
        formId=form_id,
        body={
            "requests": [{
                "updateSettings": {
                    "settings": {
                        "quizSettings": {"isQuiz": False}
                    },
                    "updateMask": "quizSettings.isQuiz"
                }
            }]
        }
    ).execute()
    print("DEBUG: Form creation successful.")

    form_url = f"https://docs.google.com/forms/d/{form_id}/viewform"

    return {
        "form_id": form_id,
        "form_url": form_url,
        "correct_answers": correct_answers
    }


def get_form_responses(form_id: str) -> list:
    """
    Retrieve all responses from a Google Form.

    Returns:
        List of response dicts [{question_index: selected_answer}]
    """
    service = get_forms_service()
    try:
        result = service.forms().responses().list(formId=form_id).execute()
        responses = result.get("responses", [])
        return responses
    except Exception as e:
        print(f"Error fetching responses: {e}")
        return []


def calculate_score(form_id: str, correct_answers: dict) -> dict:
    """
    Computes a mastery score from form responses.

    Returns:
        dict with 'score' (0-10), 'correct', 'total', 'latest_response_timestamp'
    """
    responses = get_form_responses(form_id)
    if not responses:
        return {"score": None, "correct": 0, "total": len(correct_answers)}

    # Use the latest response
    latest = responses[-1]
    answers = latest.get("answers", {})

    # Map question indices to answers
    question_keys = list(answers.keys())
    correct = 0
    total = len(correct_answers)

    for i, (q_key, answer_data) in enumerate(answers.items()):
        selected = answer_data.get("textAnswers", {}).get("answers", [{}])[0].get("value", "")
        expected = correct_answers.get(i, "")
        if selected.strip().lower() == str(expected).strip().lower():
            correct += 1

    score_10 = round((correct / total) * 10, 1) if total > 0 else 0

    return {
        "score": score_10,
        "correct": correct,
        "total": total,
        "latest_response_timestamp": latest.get("lastSubmittedTime", "")
    }
