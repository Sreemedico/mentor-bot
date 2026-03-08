"""
exam_manager.py
Handles exam scheduling, mode detection, photo/text parsing, and post-exam logic.
"""
import os
import io
import base64
from datetime import datetime, timedelta
import google.generativeai as genai
from gemini_manager import key_manager

# Study mode constants
MODE_NORMAL    = "Normal"
MODE_EXAM      = "Exam"
MODE_CRUNCH    = "Crunch"
MODE_RECOVERY  = "Recovery"
MODE_REST      = "Rest"
MODE_INTENSIVE = "Intensive"
MODE_REVISION  = "RevisionWeek"

MODE_EMOJI = {
    MODE_NORMAL:    "🟢",
    MODE_EXAM:      "🟡",
    MODE_CRUNCH:    "🔴",
    MODE_RECOVERY:  "💤",
    MODE_REST:      "🧘",
    MODE_INTENSIVE: "⚡",
    MODE_REVISION:  "🔁",
}

MODE_DESC = {
    MODE_NORMAL:    "Balanced new topics + revisions",
    MODE_EXAM:      "Exam in 3–14 days — revisions + weak topics only",
    MODE_CRUNCH:    "Exam in 1–3 days — critical weak topics only",
    MODE_RECOVERY:  "Day after exam — light study + check-in",
    MODE_REST:      "Rest day — no assignments",
    MODE_INTENSIVE: "Double topics + extra revisions",
    MODE_REVISION:  "Full revision sweep — no new topics",
}


# ──────────────────────────────────────────────
# PARSING HELPERS
# ──────────────────────────────────────────────

def _gemini_parse(prompt: str) -> str:
    """Call Gemini text model with a prompt, return response text."""
    if not key_manager.keys:
        return ""
    genai.configure(api_key=key_manager.keys[key_manager.current_index])
    model = genai.GenerativeModel("gemini-2.0-flash")
    try:
        r = model.generate_content(prompt)
        return r.text.strip()
    except Exception as e:
        print(f"[exam_manager] Gemini parse error: {e}")
        return ""


def parse_exam_text(text: str) -> list:
    """
    Parse a free-text exam timetable and return a list of dicts:
    [{subject, exam_date (YYYY-MM-DD)}]
    """
    today = datetime.now().strftime("%Y-%m-%d")
    prompt = (
        f"Today's date is {today}.\n"
        "Extract all exam entries from the following timetable text.\n"
        "For each exam, return ONLY a Python list of dicts like:\n"
        "[{\"subject\": \"ENT\", \"exam_date\": \"2026-03-15\"}, ...]\n"
        "Use YYYY-MM-DD date format. If year is missing, assume 2026.\n"
        "Return ONLY the Python list, no other text.\n\n"
        f"Timetable:\n{text}"
    )
    raw = _gemini_parse(prompt)
    try:
        # safely evaluate the list
        import ast
        result = ast.literal_eval(raw)
        if isinstance(result, list):
            return result
    except Exception as e:
        print(f"[exam_manager] Parse eval error: {e}\nRaw: {raw}")
    return []


def parse_exam_photo(image_bytes: bytes) -> list:
    """
    Parse an exam timetable photo using Gemini Vision.
    Returns [{subject, exam_date}]
    """
    if not key_manager.keys:
        return []
    genai.configure(api_key=key_manager.keys[key_manager.current_index])
    model = genai.GenerativeModel("gemini-2.0-flash")
    today = datetime.now().strftime("%Y-%m-%d")
    prompt = (
        f"Today's date is {today}.\n"
        "This image shows an exam timetable. Extract all exam entries.\n"
        "Return ONLY a Python list of dicts:\n"
        "[{\"subject\": \"ENT\", \"exam_date\": \"2026-03-15\"}, ...]\n"
        "Use YYYY-MM-DD format. If year is missing, assume 2026.\n"
        "Return ONLY the list."
    )
    try:
        import PIL.Image
        img = PIL.Image.open(io.BytesIO(image_bytes))
        response = model.generate_content([prompt, img])
        raw = response.text.strip()
        import ast
        result = ast.literal_eval(raw)
        if isinstance(result, list):
            return result
    except Exception as e:
        print(f"[exam_manager] Vision parse error: {e}")
    return []


# ──────────────────────────────────────────────
# SHEET OPERATIONS (sheet passed in from bot.py)
# ──────────────────────────────────────────────

def save_exams(exams_sheet, user_id: int, student_name: str, exams: list):
    """Write parsed exams to the Exams sheet. Each exam = one row."""
    # First delete existing upcoming exams for this user
    rows = exams_sheet.get_all_records()
    for i, row in enumerate(rows):
        if str(row.get("TelegramID", "")).strip() == str(user_id) and row.get("Status", "") == "Upcoming":
            exams_sheet.delete_rows(i + 2)  # +2 = header offset

    for exam in exams:
        exams_sheet.append_row([
            user_id,
            student_name,
            exam.get("subject", ""),
            exam.get("exam_date", ""),
            "Upcoming",
            ""   # Confidence (filled post-exam)
        ])


def get_upcoming_exams(exams_sheet, user_id: int) -> list:
    """Return sorted list of upcoming exams for this user."""
    rows = exams_sheet.get_all_records()
    today = datetime.now().date()
    upcoming = []
    for row in rows:
        if str(row.get("TelegramID", "")).strip() != str(user_id):
            continue
        if str(row.get("Status", "")).strip() != "Upcoming":
            continue
        try:
            exam_date = datetime.strptime(str(row.get("ExamDate", "")), "%Y-%m-%d").date()
            if exam_date >= today:
                days_left = (exam_date - today).days
                upcoming.append({
                    "subject":   row.get("Subject", ""),
                    "exam_date": str(row.get("ExamDate", "")),
                    "days_left": days_left,
                })
        except Exception:
            continue
    upcoming.sort(key=lambda x: x["days_left"])
    return upcoming


def mark_exam_done(exams_sheet, user_id: int, subject: str, confidence: str):
    """Mark a specific exam as Done and record confidence."""
    rows = exams_sheet.get_all_records()
    for i, row in enumerate(rows):
        if (str(row.get("TelegramID", "")).strip() == str(user_id)
                and row.get("Subject", "").strip().lower() == subject.strip().lower()
                and row.get("Status", "").strip() == "Upcoming"):
            row_num = i + 2
            exams_sheet.update_cell(row_num, 5, "Done")
            exams_sheet.update_cell(row_num, 6, confidence)
            return True
    return False


# ──────────────────────────────────────────────
# MODE DETECTION
# ──────────────────────────────────────────────

def get_active_mode(exams_sheet, user_id: int, manual_mode: str = None) -> str:
    """
    Derive the current study mode for a user.
    Manual override (Rest / Intensive / RevisionWeek) takes priority.
    """
    if manual_mode and manual_mode in [MODE_REST, MODE_INTENSIVE, MODE_REVISION]:
        return manual_mode

    upcoming = get_upcoming_exams(exams_sheet, user_id)
    if not upcoming:
        return MODE_NORMAL

    nearest = upcoming[0]
    days = nearest["days_left"]

    # Check if yesterday had an exam (Recovery)
    yesterday = (datetime.now().date() - timedelta(days=1)).strftime("%Y-%m-%d")
    rows = exams_sheet.get_all_records()
    for row in rows:
        if (str(row.get("TelegramID", "")).strip() == str(user_id)
                and row.get("ExamDate", "") == yesterday
                and row.get("Status", "") == "Done"):
            return MODE_RECOVERY

    if days == 0:
        return MODE_RECOVERY
    elif days <= 3:
        return MODE_CRUNCH
    elif days <= 14:
        return MODE_EXAM
    else:
        return MODE_NORMAL


def build_morning_header(exams_sheet, user_id: int, student_name: str, streak: int, manual_mode: str = None) -> str:
    """Build the mode-aware morning message header with exam countdowns."""
    mode = get_active_mode(exams_sheet, user_id, manual_mode)
    upcoming = get_upcoming_exams(exams_sheet, user_id)
    emoji = MODE_EMOJI.get(mode, "🟢")

    lines = [f"🌅 <b>Good Morning, {student_name}!</b>"]
    if streak > 0:
        lines.append(f"🔥 Streak: <b>{streak} days</b>")

    if upcoming:
        lines.append("\n📅 <b>Exam Countdown:</b>")
        for e in upcoming[:3]:
            lines.append(f"  • {e['subject']} → <b>{e['days_left']} days</b> ({e['exam_date']})")

    lines.append(f"\n{emoji} <b>Mode:</b> {mode} — {MODE_DESC.get(mode, '')}")
    return "\n".join(lines)


def format_exams_list(exams: list) -> str:
    """Format upcoming exams for display."""
    if not exams:
        return "No upcoming exams recorded."
    lines = ["📅 <b>Your Upcoming Exams:</b>\n"]
    for e in exams:
        days = e["days_left"]
        urgency = "🔴" if days <= 3 else "🟡" if days <= 7 else "🟢"
        lines.append(f"{urgency} <b>{e['subject']}</b> — {e['exam_date']} ({days} days away)")
    return "\n".join(lines)
