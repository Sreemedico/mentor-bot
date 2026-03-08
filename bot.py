import sys
import io
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from datetime import datetime, timedelta, time
import random
import os
import json
import asyncio
from pypdf import PdfReader
from google import genai
from pdf_pipeline import init_qdrant, generate_quiz, difficulty_badge
from exam_manager import (
    parse_exam_text, parse_exam_photo,
    get_upcoming_exams, save_exams, mark_exam_done,
    get_active_mode, build_morning_header, format_exams_list,
    MODE_NORMAL, MODE_EXAM, MODE_CRUNCH, MODE_RECOVERY,
    MODE_REST, MODE_INTENSIVE, MODE_REVISION, MODE_EMOJI, MODE_DESC,
)
from gamification import (
    check_badges, format_badge_message, get_level, get_next_level,
    get_weekly_leaderboard, BADGES,
)
from report_generator import (
    generate_timetable_pdf, generate_weekly_stats, build_timetable_plan,
)

# Reconfigure stdout for Windows console Unicode support
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

from dotenv import load_dotenv
from telegram import Update, Poll, InputFile
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    PollAnswerHandler,
    filters,
    ContextTypes,
    ConversationHandler,
    CallbackQueryHandler,
)
import apscheduler
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from gemini_manager import key_manager

# ---------------- LOAD TOKEN ---------------- #

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")

# Gemini model
GEMINI_MODEL = "gemini-2.0-flash"

# In-memory quiz sessions
quiz_sessions = {}

# In-memory manual mode overrides: user_id -> mode string
manual_modes = {}

# ConversationHandler states for /addexam
ADDEXAM_INPUT, ADDEXAM_CONFIRM = range(10, 12)

print("Initializing Qdrant...")
qdrant_ready = False
try:
    _qc = init_qdrant()
    qdrant_ready = _qc is not None
    print("[OK] Qdrant check complete.")
except Exception as _e:
    print(f"[WARN] Qdrant init skipped: {_e}")

print("Connecting to Google Sheets...")
# ---------------- GOOGLE SHEETS CONNECTION ---------------- #

def safe_load_sheets(creds, max_retries=5):
    for attempt in range(max_retries):
        try:
            client = gspread.authorize(creds)
            print("[OK] Google Sheets authorized.")
            
            db = client.open("LearningMentorDB")
            s_log = db.worksheet("StudyLog")
            s_students = db.worksheet("Students")
            s_topics = db.worksheet("Topics")
            s_revisions = db.worksheet("Revisions")
            print("[OK] All sheets loaded.")
            return s_log, s_students, s_topics, s_revisions
        except Exception as e:
            wait_time = (attempt + 1) * 5
            print(f"[WARN] Sheets connection failed (Attempt {attempt+1}/{max_retries}): {e}")
            if attempt < max_retries - 1:
                print(f"Retrying in {wait_time}s...")
                import time as t
                t.sleep(wait_time)
            else:
                raise e

scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive",
]

creds = ServiceAccountCredentials.from_json_keyfile_name(
    "credentials.json", scope
)

try:
    studylog_sheet, students_sheet, topics_sheet, revisions_sheet = safe_load_sheets(creds)
except Exception as final_e:
    print(f"[ERROR] Could not connect to Google Sheets after retries: {final_e}")
    sys.exit(1)

# Load Exams sheet (Phase 3)
try:
    _db = gspread.authorize(creds).open("LearningMentorDB")
    exams_sheet = _db.worksheet("Exams")
    print("[OK] Exams sheet loaded.")
except Exception as _ex:
    exams_sheet = None
    print(f"[WARN] Exams sheet not found — create a sheet tab called 'Exams'. Error: {_ex}")

# ---------------- PERSISTENCE HELPERS ---------------- #

def _get_val(row, key):
    """Robustly get a value from a sheet row dict, handling trailing spaces or newlines in headers."""
    if key in row: return row[key]
    key_low = key.lower().strip()
    for k, v in row.items():
        if k.lower().strip() == key_low:
            return v
    # StudyLog specific fallbacks
    if key == "TopicName":
        for alt in ["Topic", "Rating", "TopicName or Rating"]:
            val = _get_val(row, alt)
            if val is not None: return val
    return None

def _tid(row):
    """Safely extract TelegramID from a sheet row as int. Returns None on failure."""
    val = _get_val(row, "TelegramID")
    if val is None: return None
    try:
        s_val = str(val).strip().split('\n')[0].strip() # Handle possible newlines in values too
        return int(s_val) if s_val.lstrip('-').isdigit() else None
    except (ValueError, TypeError):
        return None


def get_last_log(user_id):
    """Retrieve the most recent log entry for a user today."""
    today_str = datetime.now().strftime("%Y-%m-%d")
    logs = studylog_sheet.get_all_records()
    user_logs = [
        row for row in logs 
        if _tid(row) == user_id and _get_val(row, "Date") == today_str
    ]
    return user_logs[-1] if user_logs else None

def get_current_topic_name(user_id):
    """Find the topic currently assigned or being studied by the user today."""
    today_str = datetime.now().strftime("%Y-%m-%d")
    logs = studylog_sheet.get_all_records()
    # Search backwards for the most recent assignment/start
    for row in reversed(logs):
        if _tid(row) == user_id and _get_val(row, "Date") == today_str:
            status = _get_val(row, "Status")
            if status in ["Assigned", "Started"]:
                return _get_val(row, "TopicName")
    return None

def is_studying(user_id):
    """Check if the user is currently in a 'Started' session."""
    last_log = get_last_log(user_id)
    if not last_log: return False
    return _get_val(last_log, "Status") == "Started"

# ---------------- REGISTRATION STATES ---------------- #

NAME, YEAR, HOURS, POST_SUBJECT, POST_TIME, SPEED, WEAK = range(7)

# ---------------- START ---------------- #

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Welcome to <b>Learning Mentor AI</b>!\n\n"
        "I will help you stay on track with your medical studies.\n\n"
        "<b>Commands:</b>\n"
        "/register - Set up your profile\n"
        "/today - Get your topic for today\n"
        "/streak - Check your study streak\n"
        "/score - Check your latest mastery score\n"
        "/retest - Retake MCQ quiz for revision\n\n"
        "<i>You can also chat with me anytime as your AI mentor!</i>",
        parse_mode="HTML"
    )

# ---------------- REGISTRATION ---------------- #

async def register(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Enter your full name:")
    return NAME

async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["name"] = update.message.text.strip()
    await update.message.reply_text("Which year? (2 or 3)")
    return YEAR

async def get_year(update: Update, context: ContextTypes.DEFAULT_TYPE):
    year = update.message.text.strip()
    if year not in ["2", "3"]:
        await update.message.reply_text("Invalid year. Please enter 2 or 3:")
        return YEAR
    context.user_data["year"] = year
    await update.message.reply_text("How many study hours per day? (e.g., 4)")
    return HOURS

async def get_hours(update: Update, context: ContextTypes.DEFAULT_TYPE):
    hours = update.message.text.strip()
    if not hours.isdigit():
        await update.message.reply_text("Please enter a number for study hours:")
        return HOURS
    context.user_data["hours"] = hours
    await update.message.reply_text("Current clinical posting subject?")
    return POST_SUBJECT

async def get_post_subject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["post_subject"] = update.message.text.strip()
    await update.message.reply_text("Clinical posting time?")
    return POST_TIME

async def get_post_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["post_time"] = update.message.text.strip()
    await update.message.reply_text("Study speed? (slow/medium/fast)")
    return SPEED

async def get_speed(update: Update, context: ContextTypes.DEFAULT_TYPE):
    speed = update.message.text.lower().strip()
    if speed not in ["slow", "medium", "fast"]:
        await update.message.reply_text("Invalid speed. Please enter slow, medium, or fast:")
        return SPEED
    context.user_data["speed"] = speed
    await update.message.reply_text("Weak subjects? (comma separated, e.g., Pathology, Surgery)")
    return WEAK

async def get_weak(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["weak"] = update.message.text.strip()
    user = update.effective_user

    students_sheet.append_row([
        user.id,
        context.user_data["name"],
        context.user_data["year"],
        context.user_data["hours"],
        context.user_data["post_subject"],
        context.user_data["post_time"],
        context.user_data["speed"],
        context.user_data["weak"],
        "Yes"
    ])

    await update.message.reply_text("Registration completed! Use /today to get your first topic.")
    return ConversationHandler.END

# ---------------- AI INTEGRATION - GEMINI (PHASE 2) ---------------- #

PDF_DIR = os.path.dirname(__file__)

def extract_text_from_pdf(pdf_path):
    """Extract all text from a PDF file."""
    if not os.path.exists(pdf_path):
        return ""
    try:
        reader = PdfReader(pdf_path)
        return "".join(page.extract_text() or "" for page in reader.pages)
    except Exception as e:
        print(f"Error extracting PDF: {e}")
        return ""

def get_pdf_context(topic_name: str) -> str:
    """Find the most relevant PDF and extract text around the topic."""
    pdf_files = [f for f in os.listdir(PDF_DIR) if f.lower().endswith(".pdf")]
    if not pdf_files:
        return ""
    full_text = extract_text_from_pdf(os.path.join(PDF_DIR, pdf_files[0]))
    # Try to find a relevant section (±3000 chars around topic mention)
    idx = full_text.lower().find(topic_name.lower())
    if idx != -1:
        return full_text[max(0, idx - 500): idx + 3000]
    # Return first 4000 chars as general context
    return full_text[:4000]

async def extract_mcqs_for_topic(topic_name: str) -> list:
    """
    Extract MCQs from PDF for a given topic, or generate via Gemini.
    Returns list of dicts: [{question, options, answer, ai_generated}]
    """
    if not key_manager.keys:
        return []

    pdf_context = get_pdf_context(topic_name)
    source_label = "from the provided text" if pdf_context else "based on your medical knowledge"
    ai_generated = not bool(pdf_context)

    prompt = f"""You are a medical exam question expert.

Topic: {topic_name}
{f'Context from PDF:{chr(10)}{pdf_context}' if pdf_context else 'No PDF content found for this topic.'}

Task: Generate exactly 5 high-quality MCQs {source_label} about "{topic_name}".
- Each question must have 4 options (A, B, C, D)
- Mark the correct answer clearly
- If using PDF content, extract real questions from it
- If no PDF content, generate clinically relevant questions (mark as AI-generated)

Respond ONLY with a valid JSON array, no extra text:
[
  {{"question": "...", "options": ["A. ...", "B. ...", "C. ...", "D. ..."], "answer": "A. ...", "ai_generated": {str(ai_generated).lower()}}},
  ...
]"""

    for attempt in range(3):
        try:
            client = key_manager.get_client()
            response = client.models.generate_content(model=GEMINI_MODEL, contents=prompt)
            text = response.text.strip()
            # Strip markdown code blocks if present
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            mcqs = json.loads(text)
            return mcqs
        except Exception as e:
            err_str = str(e).lower()
            if ('resource_exhausted' in err_str or '429' in err_str or 'quota' in err_str) and attempt < 2:
                wait_time = (attempt + 1) * 15
                print(f"MCQ Rate limit hit, retrying in {wait_time}s...")
                await asyncio.sleep(wait_time)
                continue
            
            print(f"MCQ extraction error on attempt {attempt+1}: {e}")
            if attempt == 2:
                # Fallback simple questions
                return [
                    {
                        "question": f"Which of the following best describes {topic_name}?",
                        "options": ["A. Option 1", "B. Option 2", "C. Option 3", "D. Option 4"],
                        "answer": "A. Option 1",
                        "ai_generated": True
                    }
                ]

async def mentor_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AI Mentor chat interface powered by Gemini."""
    user = update.effective_user
    user_id = user.id
    user_msg = update.message.text

    # 1. Keyword-based command redirection & Subject detection
    msg_low = user_msg.lower()

    # Greetings — respond instantly, no API call needed
    greeting_words = {"hi", "hello", "hey", "hii", "helo", "good morning", "good evening", "good afternoon", "hai"}
    if msg_low.strip() in greeting_words or msg_low.strip().rstrip("!").strip() in greeting_words:
        await update.message.reply_text(
            "👋 Hello! I'm your AI Medical Mentor.\n\n"
            "Ask me any medical question, or use:\n"
            "/today — get your topic for today\n"
            "/score — check your mastery score\n"
            "/retest — retake your quiz"
        )
        return

    # Progress / sheet requests — no API call needed
    if any(k in msg_low for k in ["progress sheet", "progress report", "my progress", "study sheet", "my sheet", "study report"]):
        await update.message.reply_text(
            "📊 Here's what you can check:\n\n"
            "/score — your latest mastery score\n"
            "/streak — your current study streak\n\n"
            "Your full study log is recorded in Google Sheets. Ask your admin for the sheet link!"
        )
        return

    # Check if user wants to study a specific subject
    # Map shorthand keywords → full subject names used in Topics sheet
    subject_aliases = {
        "ent": "ENT Ear",       # default ENT section; user can specify further
        "obg": "OBG",
        "obs": "OBG",
        "obstetrics": "OBG",
        "gynaecology": "OBG",
        "gynecology": "OBG",
        "ear": "ENT Ear",
        "nose": "ENT Nose",
        "pharynx": "ENT Pharynx",
        "larynx": "ENT Larynx",
        "thyroid": "ENT Thyroid",
        "oesophagus": "ENT Oesophagus",
        "esophagus": "ENT Oesophagus",
    }

    subjects = [
        "ENT Ear", "ENT Nose", "ENT Pharynx", "ENT Larynx",
        "ENT Oral Cavity", "ENT Thyroid", "ENT Oesophagus",
        "ENT Recent Advances", "ENT Clinical Methods", "ENT Operative Surgery",
        "OBG"
    ]

    detected_subject = None
    # First try alias matching (e.g. bare "ent", "obg")
    for alias, full_name in subject_aliases.items():
        if alias in msg_low.split():   # whole-word match to avoid false positives
            detected_subject = full_name
            break
    # Then try full subject name matching
    if not detected_subject:
        for s in subjects:
            if s.lower() in msg_low:
                detected_subject = s
                break

    if detected_subject and any(k in msg_low for k in ["study", "assign", "topic", "allot", "need to", "like to", "want to", "give me"]):
        await update.message.reply_text(f"🎯 <b>Allotting a topic from {detected_subject}...</b>", parse_mode="HTML")

        students = students_sheet.get_all_records()
        student = next((s for s in students if _tid(s) == user_id), None)
        if not student:
            await update.message.reply_text("Not registered. Use /register first.")
            return

        topic = generate_topic(student, preferred_subject=detected_subject)
        if not topic:
            await update.message.reply_text(f"No more available topics for <b>{detected_subject}</b> in the database.", parse_mode="HTML")
            return

        topic_name = topic["TopicName"]
        today_str = datetime.now().strftime("%Y-%m-%d")
        studylog_sheet.append_row([user_id, student["Name"], today_str, "Assigned", topic_name, "", "", ""])

        keyboard = [[InlineKeyboardButton("🚀 START STUDY", callback_data="start_study")]]
        await update.message.reply_text(
            f"📚 Assigned: <b>{topic_name}</b>\nSection: {detected_subject}\n\nReady to begin?",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    if any(k in msg_low for k in ["topic", "plan", "what to study", "give me study"]):
        await update.message.reply_text(
            "📚 Looking for your study plan? You can use /today to see your assigned topic and start your session.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🎯 Get Today's Topic", callback_data="today_cmd")]])
        )
        return
    elif any(k in msg_low for k in ["score", "result", "how did i do"]):
        await update.message.reply_text("📊 You can check your latest mastery score using the /score command.")
        return
    elif any(k in msg_low for k in ["retest", "quiz again", "retake"]):
        await update.message.reply_text("🔄 Want to retake the quiz? Use /retest to generate a fresh one.")
        return


    if not key_manager.keys:
        await update.message.reply_text(
            "⚠️ My AI brain isn't connected yet. Please add GEMINI_API_KEY to .env."
        )
        return

    # 2. Proceed to AI Chat
    thinking_msg = await update.message.reply_text("🧠 Thinking...", parse_mode="HTML")
    
    try:
        students = students_sheet.get_all_records()
        student = next((s for s in students if _tid(s) == user_id), None)
        
        logs = studylog_sheet.get_all_records()
        user_logs = [row for row in logs if _tid(row) == user_id][-15:]

        streak_days = 0
        if user_logs:
            completed = sorted({_get_val(r, "Date") for r in user_logs if _get_val(r, "Status") == "Completed"})
            if completed:
                today_dt = datetime.now().date()
                check_dt = today_dt
                for d in reversed(completed):
                    if datetime.strptime(d, "%Y-%m-%d").date() == check_dt:
                        streak_days += 1
                        check_dt -= timedelta(days=1)
                    else:
                        break

        context_data = (
            f"Student: {_get_val(student, 'Name') if student else 'Unknown'}\n"
            f"Year: {_get_val(student, 'Year') if student else 'N/A'}\n"
            f"Current Posting (Subject): {_get_val(student, 'PostingSubject') if student else 'N/A'}\n"
            f"Weak Subjects: {_get_val(student, 'WeakSubjects') if student else 'N/A'}\n"
            f"Streak: {streak_days} days\n"
        )

        system_prompt = (
            "You are a Senior Resident Doctor mentoring a junior medical student. "
            "Your tone is professional, direct, and technically accurate. "
            "DO NOT use conversational fillers like 'Hey', 'Good to hear from you', or 'How are you feeling'. "
            "If the student asks a medical question, answer it straight away with clinical depth. "
            "If they express feeling overwhelmed, be encouraging but maintain a clinical mentoring tone.\n\n"
            f"--- Student Context ---\n{context_data}\n---"
        )

        prompt = f"{system_prompt}\n\nStudent message: {user_msg}"
        
        max_chat_attempts = max(6, len(key_manager.keys) * 3)

        for attempt in range(max_chat_attempts):
            try:
                client = key_manager.get_client()
                response = client.models.generate_content(model=GEMINI_MODEL, contents=prompt)
                await thinking_msg.edit_text(response.text, parse_mode="HTML")
                return
            except Exception as e:
                err = str(e).lower()
                if ("resource_exhausted" in err or "429" in err or "quota" in err):
                    print(f"Mentor chat rate limit hit on key {key_manager.current_index + 1}. Rotating...")
                    if key_manager.rotate_key():
                        # Rotated successfully — try next key immediately
                        continue
                    else:
                        # All keys exhausted — wait, then reset to key 1 for next cycle
                        wait = 30
                        await thinking_msg.edit_text(f"⏳ All API keys busy. Retrying in {wait}s...")
                        print(f"All keys exhausted. Waiting {wait}s then resetting to key 1...")
                        await asyncio.sleep(wait)
                        key_manager.reset_keys()  # restart cycle from key 1
                        await thinking_msg.edit_text("🧠 Reconnecting AI brain...")
                        continue

                print(f"Chat error: {e}")
                await thinking_msg.edit_text("I'm having a little trouble thinking right now. Please try again soon!")
                return
        await thinking_msg.edit_text("⚠️ My AI brain is currently resting due to high usage. Please try chatting again in a minute!")
        
    except Exception as e:
        import traceback
        print(f"Mentor chat error: {e}")
        traceback.print_exc()
        try:
            await thinking_msg.edit_text("⚠️ My AI brain encountered an error. Please try again!")
        except:
            await update.message.reply_text("⚠️ My AI brain encountered an error. Please try again!")

# ---------------- REVISION SCHEDULER ---------------- #

def schedule_revisions(user_id, name, topic_name, mastery_score=5, suggested_days=None):
    """Schedule revisions with intervals based on mastery score or AI-suggested days."""
    today = datetime.now().date()

    if suggested_days is not None:
        # AI-suggested: use suggested_days as the first interval, then double up
        d = int(suggested_days)
        intervals = [d, d * 2, d * 4, d * 8]
    elif mastery_score <= 3:      # Weak - review more frequently
        intervals = [1, 2, 5, 14]
    elif mastery_score <= 6:      # Moderate - standard intervals
        intervals = [1, 3, 7, 21]
    else:                         # Strong - extended intervals
        intervals = [2, 7, 21, 60]

    for days in intervals:
        revision_date = today + timedelta(days=days)
        revisions_sheet.append_row([
            user_id,
            name,
            topic_name,
            revision_date.strftime("%Y-%m-%d"),
            "Pending"
        ])

# ---------------- TOPIC ENGINE ---------------- #

def generate_topic(student, preferred_subject=None):
    topics = topics_sheet.get_all_records()
    
    if preferred_subject:
        # Filter strictly for the preferred subject (case-insensitive)
        eligible = [
            t for t in topics
            if str(_get_val(t, "Subject")).strip().lower() == preferred_subject.lower()
            and str(_get_val(t, "Active")).strip().lower() == "yes"
        ]
    else:
        posting_subject = str(_get_val(student, "PostingSubject")).strip().lower()
        weak_raw = _get_val(student, "WeakSubjects") or ""
        weak_subjects = [w.strip().lower() for w in weak_raw.split(",")]

        active_topics = [
            t for t in topics
            if str(_get_val(t, "Active")).strip().lower() == "yes"
        ]

        posting_topics = [
            t for t in active_topics
            if posting_subject in str(_get_val(t, "Subject")).strip().lower()
        ]

        weak_topics = [
            t for t in active_topics
            if any(ws in str(_get_val(t, "Subject")).strip().lower() for ws in weak_subjects)
        ]

        use_weak = False
        if weak_topics and posting_subject not in weak_subjects:
            use_weak = random.choice([True, False])

        eligible = weak_topics if use_weak else posting_topics

    if not eligible:
        return None

    eligible.sort(key=lambda x: _get_val(x, "LastAssigned") or "1900-01-01")
    topic = eligible[0]

    all_rows = topics_sheet.get_all_values()
    topic_name = _get_val(topic, "TopicName")
    for i, row in enumerate(all_rows):
        if i == 0: continue
        # Row values are list indices
        if len(row) > 1 and row[1] == topic_name:
            topics_sheet.update_cell(i + 1, 7, datetime.now().strftime("%Y-%m-%d"))
            break

    return topic

# ---------------- TELEGRAM QUIZ POLLS ---------------- #

def _answer_to_index(answer: str, options: list) -> int:
    """Convert answer string like 'A. ...' to 0-based index into options list."""
    letter = answer.strip()[0].upper()  # 'A', 'B', 'C', or 'D'
    for i, opt in enumerate(options):
        if opt.strip().upper().startswith(letter + "."):
            return i
    return 0  # fallback to first option


async def send_telegram_quiz(
    user_id: int,
    user_name: str,
    chat_id: int,
    topic_name: str,
    mcqs: list,
    explanations: list,
    difficulty: str,
    rev_days: int,
    context: ContextTypes.DEFAULT_TYPE
):
    """Send MCQs as Telegram native quiz polls and register the quiz session."""
    poll_ids = []
    correct_map = {}  # poll_id -> bool (True if option selected is correct)

    for i, mcq in enumerate(mcqs):
        question_text = mcq.get("question", f"Question {i+1}")
        options      = mcq.get("options", [])
        answer       = mcq.get("answer", options[0] if options else "A.")
        explanation  = explanations[i] if i < len(explanations) else ""
        correct_idx  = _answer_to_index(answer, options)

        # Telegram quiz poll option texts must be ≤100 chars
        safe_options = [opt[:100] for opt in options]

        try:
            msg = await context.bot.send_poll(
                chat_id=chat_id,
                question=question_text[:300],
                options=safe_options,
                type="quiz",
                correct_option_id=correct_idx,
                explanation=explanation[:200] if explanation else None,
                is_anonymous=False,
            )
            poll_id = msg.poll.id
            poll_ids.append(poll_id)
            correct_map[poll_id] = correct_idx
        except Exception as e:
            print(f"[WARN] Could not send poll {i+1}: {e}")

    if poll_ids:
        quiz_sessions[user_id] = {
            "poll_ids": poll_ids,
            "correct_map": correct_map,       # poll_id -> correct_option_id
            "answers": {},                     # poll_id -> chosen_option_id
            "topic": topic_name,
            "difficulty": difficulty,
            "user_name": user_name,
            "chat_id": chat_id,
            "total": len(poll_ids),
            "rev_days": rev_days,
        }
        print(f"[OK] Quiz session started for user {user_id}: {len(poll_ids)} polls")
    else:
        await context.bot.send_message(
            chat_id=chat_id,
            text="❌ Couldn't send quiz questions. Please try /retest."
        )


async def handle_poll_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fires when a user answers any quiz poll. Tallies score when all answered."""
    answer     = update.poll_answer
    user_id    = answer.user.id
    poll_id    = answer.poll_id
    chosen_ids = answer.option_ids  # list of chosen indices

    session = quiz_sessions.get(user_id)
    if not session or poll_id not in session["correct_map"]:
        return  # Not our quiz or unknown poll

    chosen = chosen_ids[0] if chosen_ids else -1
    session["answers"][poll_id] = chosen

    # Check if all polls answered
    if len(session["answers"]) < session["total"]:
        return  # Still waiting for more answers

    # All answered — calculate score
    correct = sum(
        1 for pid, chosen_opt in session["answers"].items()
        if chosen_opt == session["correct_map"][pid]
    )
    total   = session["total"]
    score   = round((correct / total) * 10, 1) if total > 0 else 0
    topic   = session["topic"]
    diff    = session["difficulty"]
    name    = session["user_name"]
    chat_id = session["chat_id"]
    today_str = datetime.now().strftime("%Y-%m-%d")

    # Write to Google Sheets
    schedule_revisions(user_id, name, topic, mastery_score=score)
    studylog_sheet.append_row([user_id, name, today_str, "MasteryScore", topic, str(score), diff, ""])

    if score >= 7:
        label = "🌟 Strong"
    elif score >= 4:
        label = "🟡 Moderate"
    else:
        label = "🔴 Weak — extra revisions scheduled"

    keyboard = [[InlineKeyboardButton("🔄 Retest", callback_data="retest")]]
    await context.bot.send_message(
        chat_id=chat_id,
        text=(
            f"🏆 <b>Quiz Complete!</b>\n"
            f"Mastery Score: <b>{score}/10</b> {label}\n"
            f"✅ {correct}/{total} correct\n\n"
            f"Revision schedule updated for <b>{topic}</b>."
        ),
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="HTML"
    )

    # Clear session
    del quiz_sessions[user_id]


# ---------------- STUDY HANDLER ---------------- #

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_id = user.id
    text = update.message.text.lower().strip()
    today_str = datetime.now().strftime("%Y-%m-%d")

    if text == "start study":
        if is_studying(user_id):
            await update.message.reply_text("You are already studying!")
            return
        
        topic_name = get_current_topic_name(user_id)
        if not topic_name:
            await update.message.reply_text("No topic assigned for today yet. Use /today.")
            return

        studylog_sheet.append_row([user_id, user.first_name, today_str, "Started", topic_name, "", "", ""])
        
        # SCHEDULE 90 MINUTE REMINDER
        context.job_queue.run_once(
            check_progress_job, 
            when=timedelta(minutes=90), 
            chat_id=update.message.chat_id, 
            user_id=user_id,
            data=topic_name
        )

        keyboard = [[InlineKeyboardButton("✅ DONE", callback_data="done")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            f"Study started: {topic_name}\n\n<i>I'll check back in 90 minutes!</i>", 
            reply_markup=reply_markup,
            parse_mode="HTML"
        )

    elif text == "done":
        topic_name = get_current_topic_name(user_id)
        last_log = get_last_log(user_id)
        if not last_log or _get_val(last_log, "Status") != "Started":
            await update.message.reply_text("No active 'Started' session. Did you forget to click START STUDY?")
            return
        studylog_sheet.append_row([user_id, user.first_name, today_str, "Completed", topic_name, "", "", ""])

        await update.message.reply_text(
            f"✅ <b>Session logged!</b>\n\nGenerating your MCQ quiz for <b>{topic_name}</b>... ⏳",
            parse_mode="HTML"
        )

        quiz = await generate_quiz(topic_name)
        mcqs = quiz.get("mcqs", [])
        explanations = quiz.get("explanations", [])
        diff_label = difficulty_badge(quiz.get("difficulty", "Medium"))
        rev_days = quiz.get("suggested_revision_days", 7)
        schedule_revisions(user_id, user.first_name, topic_name, suggested_days=rev_days)

        if mcqs:
            await update.message.reply_text(
                f"📝 <b>Quiz time!</b> Difficulty: {diff_label}\n\n"
                f"Answer all {len(mcqs)} questions below — Telegram will show ✅/❌ instantly!",
                parse_mode="HTML"
            )
            await send_telegram_quiz(user_id, user.first_name, update.message.chat_id,
                                     topic_name, mcqs, explanations,
                                     quiz.get("difficulty", "Medium"), rev_days, context)
        else:
            await update.message.reply_text("✅ Session complete! Revisions have been scheduled.")

# ---------------- CALLBACK HANDLERS ---------------- #

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    data = query.data
    today_str = datetime.now().strftime("%Y-%m-%d")

    await query.answer()

    if data == "start_study":
        if is_studying(user_id):
            await query.edit_message_text("You are already studying!")
            return
        
        topic_name = get_current_topic_name(user_id)
        studylog_sheet.append_row([user_id, query.from_user.first_name, today_str, "Started", topic_name, "", "", ""])
        
        # SCHEDULE 90 MINUTE REMINDER
        context.job_queue.run_once(
            check_progress_job, 
            when=timedelta(minutes=90), 
            chat_id=query.message.chat_id, 
            user_id=user_id,
            data=topic_name
        )

        keyboard = [[InlineKeyboardButton("✅ DONE", callback_data="done")]]
        await query.edit_message_text(
            f"Study started: <b>{topic_name}</b>\n\n<i>I'll check back in 90 minutes if you're not done by then!</i>", 
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="HTML"
        )

    elif data == "done":
        topic_name = get_current_topic_name(user_id)
        last_log = get_last_log(user_id)
        if not last_log or _get_val(last_log, "Status") != "Started":
            await query.edit_message_text("No active 'Started' session found. Please click 'START STUDY' first.")
            return
        studylog_sheet.append_row([user_id, query.from_user.first_name, today_str, "Completed", topic_name, "", "", ""])

        await query.edit_message_text(
            f"✅ <b>Session logged!</b>\nGenerating MCQ quiz for <b>{topic_name}</b>... ⏳",
            parse_mode="HTML"
        )

        quiz = await generate_quiz(topic_name)
        mcqs = quiz.get("mcqs", [])
        explanations = quiz.get("explanations", [])
        diff_label = difficulty_badge(quiz.get("difficulty", "Medium"))
        rev_days = quiz.get("suggested_revision_days", 7)
        schedule_revisions(user_id, query.from_user.first_name, topic_name, suggested_days=rev_days)

        if mcqs:
            await context.bot.send_message(
                chat_id=query.message.chat_id,
                text=(
                    f"📝 <b>Quiz time!</b> Difficulty: {diff_label}\n\n"
                    f"Answer all {len(mcqs)} questions below — Telegram will show ✅/❌ instantly!"
                ),
                parse_mode="HTML"
            )
            await send_telegram_quiz(user_id, query.from_user.first_name, query.message.chat_id,
                                     topic_name, mcqs, explanations,
                                     quiz.get("difficulty", "Medium"), rev_days, context)
        else:
            await context.bot.send_message(
                chat_id=query.message.chat_id,
                text="✅ Session complete! Revisions have been scheduled."
            )

    elif data == "retest":
        topic_name = get_current_topic_name(user_id)
        if not topic_name:
            await query.edit_message_text("No topic found for retest. Use /today first.")
            return
        await query.edit_message_text(
            f"🔄 Generating a fresh quiz for <b>{topic_name}</b>...",
            parse_mode="HTML"
        )
        mcqs = await extract_mcqs_for_topic(topic_name)
        if mcqs:
            await context.bot.send_message(
                chat_id=query.message.chat_id,
                text=f"📝 <b>Retest Quiz for {topic_name}</b>\nAnswer all questions below!",
                parse_mode="HTML"
            )
            await send_telegram_quiz(user_id, query.from_user.first_name, query.message.chat_id,
                                     topic_name, mcqs, [], "Medium", 7, context)
        else:
            await context.bot.send_message(
                chat_id=query.message.chat_id,
                text="❌ Couldn't generate questions. Please try again."
            )

    elif data.startswith("rate_"):
        rating = data.split("_")[1]
        topic_name = get_current_topic_name(user_id)
        studylog_sheet.append_row([user_id, query.from_user.first_name, today_str, "Rated", topic_name, rating, "", ""])
        await query.edit_message_text(f"Rating {rating} saved for {topic_name}. Keep it up!")

    elif data == "today_cmd":
        await today(update, context)

# ---------------- PROGRESS REMINDER JOB ---------------- #

async def check_progress_job(context: ContextTypes.DEFAULT_TYPE):
    job = context.job
    user_id = job.user_id
    topic_name = job.data

    if is_studying(user_id):
        keyboard = [[InlineKeyboardButton("✅ I'M DONE NOW", callback_data="done")]]
        await context.bot.send_message(
            chat_id=job.chat_id,
            text=f"⏰ <b>Progress Check!</b>\n\nIt's been 90 minutes since you started <b>{topic_name}</b>. How are you doing? Are you finished or do you need more time?",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="HTML"
        )

# ---------------- TODAY ---------------- #

async def today(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    telegram_id = user.id
    today_str = datetime.now().strftime("%Y-%m-%d")

    students = students_sheet.get_all_records()
    student = next((s for s in students if _tid(s) == telegram_id), None)

    if not student:
        await update.effective_message.reply_text("Not registered. Use /register first.")
        return

    # CHECK if topic already assigned today
    topic_name = get_current_topic_name(telegram_id)

    if topic_name:
        keyboard = [[InlineKeyboardButton("🚀 START STUDY", callback_data="start_study")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.effective_message.reply_text(
            f"📚 Today's Topic (Already Assigned):\n\n"
            f"<b>{topic_name}</b>\n\n"
            "Ready to begin?",
            parse_mode="HTML",
            reply_markup=reply_markup
        )
        return

    # Generate new topic
    topic = generate_topic(student)
    if not topic:
        await update.effective_message.reply_text("No new topics available in your current posting/weak subjects.")
        return

    topic_name = _get_val(topic, "TopicName")

    # Log assignment
    studylog_sheet.append_row([
        telegram_id,
        _get_val(student, "Name"),
        today_str,
        "Assigned",
        topic_name,
        "", "", ""
    ])

    keyboard = [[InlineKeyboardButton("🚀 START STUDY", callback_data="start_study")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.effective_message.reply_text(
        f"📚 Today's Topic:\n\n"
        f"<b>{topic_name}</b>\n"
        f"📁 Subject: {_get_val(topic, 'Subject')}\n"
        f"⏳ Est. Hours: {_get_val(topic, 'EstHours')}\n\n"
        "Ready to begin?",
        parse_mode="HTML",
        reply_markup=reply_markup
    )

# ---------------- STREAK ---------------- #

async def streak(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    logs = studylog_sheet.get_all_records()

    completed = sorted({
        _get_val(row, "Date")
        for row in logs
        if _tid(row) == user.id
        and _get_val(row, "Status") == "Completed"
    })

    if not completed:
        await update.message.reply_text("No study history.")
        return

    today_date = datetime.now().date()
    completed_dates = {datetime.strptime(d,"%Y-%m-%d").date() for d in completed}

    streak_count = 0
    current = today_date

    while current in completed_dates:
        streak_count += 1
        current -= timedelta(days=1)

    await update.message.reply_text(f"🔥 Streak: {streak_count}")

# ---------------- /SCORE and /RETEST COMMANDS ---------------- #

async def score_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/score - show latest mastery score from studylog."""
    user_id = update.effective_user.id
    logs = studylog_sheet.get_all_records()
    score_rows = [
        row for row in logs
        if _tid(row) == user_id and _get_val(row, "Status") == "MasteryScore"
    ]
    if not score_rows:
        await update.message.reply_text(
            "No mastery scores yet. Complete a topic study session to get your first score!"
        )
        return
    last = score_rows[-1]
    score = _get_val(last, "TopicName") or "?"   # column 5 = score value (see append_row order)
    topic = _get_val(last, "Date") or "?"
    # Re-read correctly: StudyLog columns: user_id, name, date, status, topic, score, difficulty, explanation
    score_val = str(last.get("Score") or last.get("score") or "?")
    topic_name = _get_val(last, "TopicName") or "Unknown"
    date_val   = _get_val(last, "Date") or ""
    try:
        score_float = float(score_val)
        if score_float >= 7:
            label = "🌟 Strong"
        elif score_float >= 4:
            label = "🟡 Moderate"
        else:
            label = "🔴 Weak"
    except Exception:
        label = ""

    keyboard = [[InlineKeyboardButton("🔄 Retest", callback_data="retest")]]
    await update.message.reply_text(
        f"🏆 <b>Last Mastery Score: {score_val}/10</b> {label}\n"
        f"Topic: <b>{topic_name}</b>\nDate: {date_val}",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="HTML"
    )


async def retest_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/retest - generate a fresh MCQ quiz for the current topic via Telegram polls."""
    user_id = update.effective_user.id
    topic_name = get_current_topic_name(user_id)
    if not topic_name:
        await update.message.reply_text("No topic found. Use /today to get a topic first.")
        return

    await update.message.reply_text(
        f"🔄 Generating fresh MCQ quiz for <b>{topic_name}</b>...",
        parse_mode="HTML"
    )

    mcqs = await extract_mcqs_for_topic(topic_name)
    if not mcqs:
        await update.message.reply_text("❌ Couldn't generate questions. Please try again later.")
        return

    await update.message.reply_text(
        f"📝 <b>Retest Quiz for {topic_name}</b>\nAnswer all questions below!",
        parse_mode="HTML"
    )
    await send_telegram_quiz(user_id, update.effective_user.first_name,
                             update.message.chat_id, topic_name, mcqs, [], "Medium", 7, context)

# ---------------- DAILY 8AM JOB ---------------- #

async def daily_job(context: ContextTypes.DEFAULT_TYPE):
    students   = students_sheet.get_all_records()
    revisions  = revisions_sheet.get_all_records()
    log_rows   = studylog_sheet.get_all_records()
    today_str  = datetime.now().strftime("%Y-%m-%d")

    for student in students:
        if str(_get_val(student, "Active")).lower() != "yes":
            continue
        telegram_id = _tid(student)
        if not telegram_id:
            continue

        student_name = _get_val(student, "Name") or "Student"

        # ── Streak calc ─────────────────────────────────
        completed_dates = sorted({
            r.get("Date", "")
            for r in log_rows
            if _tid(r) == telegram_id and r.get("Status") == "Completed"
        })
        from gamification import _calc_streak
        streak_count = _calc_streak(completed_dates)

        # ── Morning header (mode-aware) ──────────────────
        if exams_sheet:
            header = build_morning_header(
                exams_sheet, telegram_id, student_name,
                streak_count, manual_modes.get(telegram_id)
            )
        else:
            header = f"🌅 <b>Good Morning, {student_name}!</b>\n🔥 Streak: <b>{streak_count} days</b>"

        # ── Revision due? ────────────────────────────────
        due = [
            r for r in revisions
            if _tid(r) == telegram_id
            and _get_val(r, "RevisionDate") == today_str
            and _get_val(r, "Status") == "Pending"
        ]

        if due:
            topic_name = _get_val(due[0], "TopicName")
            keyboard   = [[InlineKeyboardButton("🚀 START STUDY", callback_data="start_study")]]
            await context.bot.send_message(
                chat_id=telegram_id,
                text=(
                    f"{header}\n\n"
                    f"🔁 <b>Revision Due:</b> {topic_name}\n\nReady to start?"
                ),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
            continue

        # ── Assign new topic ─────────────────────────────
        mode = get_active_mode(exams_sheet, telegram_id, manual_modes.get(telegram_id)) \
               if exams_sheet else MODE_NORMAL

        if mode in (MODE_REST,):
            await context.bot.send_message(
                chat_id=telegram_id,
                text=f"{header}\n\n🧘 Rest day — take it easy! You've earned it.",
                parse_mode="HTML"
            )
            continue

        topic = generate_topic(student)
        if topic:
            topic_name = _get_val(topic, "TopicName")
            studylog_sheet.append_row([
                telegram_id, student_name, today_str, "Assigned", topic_name, "", "", ""
            ])
            keyboard = [[InlineKeyboardButton("🚀 START STUDY", callback_data="start_study")]]
            await context.bot.send_message(
                chat_id=telegram_id,
                text=(
                    f"{header}\n\n"
                    f"📚 <b>Today's Topic:</b> {topic_name}\n\nReady to start?"
                ),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )

# ---------------- WEEKLY SUNDAY REPORT JOB ---------------- #

async def weekly_job(context: ContextTypes.DEFAULT_TYPE):
    """Runs every Sunday 8AM — sends weekly report + PDF timetable to each student."""
    students     = students_sheet.get_all_records()
    log_rows     = studylog_sheet.get_all_records()
    topics_rows  = topics_sheet.get_all_records()
    rev_rows     = revisions_sheet.get_all_records()

    for student in students:
        if str(_get_val(student, "Active")).lower() != "yes":
            continue
        telegram_id  = _tid(student)
        student_name = _get_val(student, "Name") or "Student"
        if not telegram_id:
            continue

        stats  = generate_weekly_stats(log_rows, telegram_id)
        level  = get_level(sum(1 for r in log_rows if _tid(r) == telegram_id and r.get("Status") == "Completed"))
        upcoming = get_upcoming_exams(exams_sheet, telegram_id) if exams_sheet else []
        leaderboard = get_weekly_leaderboard(log_rows, students)

        avg_str = f"{stats['avg_mastery']}/10" if stats['avg_mastery'] is not None else "N/A"

        report_text = (
            f"📋 <b>Weekly Report — {student_name}</b>\n"
            f"Week ending {datetime.now().strftime('%d %b %Y')}\n\n"
            f"📚 Topics completed: <b>{stats['topics_this_week']}</b>\n"
            f"🧪 Quizzes taken: <b>{stats['quizzes_taken']}</b>\n"
            f"📊 Avg mastery: <b>{avg_str}</b>\n"
            f"🔥 Current streak: <b>{stats['streak']} days</b>\n"
            f"🎓 Level: <b>{level}</b>\n"
        )
        if upcoming:
            report_text += "\n📅 <b>Upcoming Exams:</b>\n"
            for e in upcoming[:3]:
                report_text += f"  • {e['subject']} → {e['days_left']} days ({e['exam_date']})\n"

        report_text += f"\n{leaderboard}"

        try:
            await context.bot.send_message(
                chat_id=telegram_id,
                text=report_text,
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"[WARN] weekly_job report send failed for {telegram_id}: {e}")

        # ── PDF Timetable ────────────────────────────────
        try:
            plan = build_timetable_plan(
                log_rows, topics_rows, rev_rows,
                telegram_id, student, upcoming, days=7
            )
            pdf_bytes = generate_timetable_pdf(
                student_name=student_name,
                days=7,
                plan=plan,
                upcoming_exams=upcoming,
                streak=stats["streak"],
                level=level,
            )
            await context.bot.send_document(
                chat_id=telegram_id,
                document=InputFile(io.BytesIO(pdf_bytes), filename=f"study_plan_{datetime.now().strftime('%Y%m%d')}.pdf"),
                caption="📄 Your 7-day study timetable is attached!"
            )
        except Exception as e:
            print(f"[WARN] weekly_job PDF failed for {telegram_id}: {e}")


# ---------------- ADDEXAM CONVERSATION ---------------- #

async def addexam_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Entry point for /addexam."""
    await update.message.reply_text(
        "📅 <b>Add Your Exam Timetable</b>\n\n"
        "Send your exam schedule as:\n"
        "• <b>Text</b> — e.g. \"ENT on 15 March, OBG on 20 March\"\n"
        "• <b>Photo</b> — photo of your printed/handwritten timetable\n\n"
        "I'll extract the dates and propose a study plan.",
        parse_mode="HTML"
    )
    return ADDEXAM_INPUT


async def addexam_receive_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle typed exam timetable."""
    text = update.message.text
    await update.message.reply_text("⏳ Parsing your timetable...")
    exams = parse_exam_text(text)
    if not exams:
        await update.message.reply_text(
            "❌ Couldn't extract any exam dates. Please try again with format:\n"
            "\"ENT on 15 March, OBG on 20 March, Surgery on 25 March\""
        )
        return ADDEXAM_INPUT
    context.user_data["pending_exams"] = exams
    return await _show_exam_confirmation(update, context, exams)


async def addexam_receive_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle photo of exam timetable."""
    await update.message.reply_text("📸 Reading your timetable photo...")
    photo = update.message.photo[-1]  # highest resolution
    file  = await context.bot.get_file(photo.file_id)
    image_bytes = bytes(await file.download_as_bytearray())
    exams = parse_exam_photo(image_bytes)
    if not exams:
        await update.message.reply_text(
            "❌ Couldn't read exam dates from the photo. "
            "Please try typing them instead (e.g. 'ENT on 15 March')."
        )
        return ADDEXAM_INPUT
    context.user_data["pending_exams"] = exams
    return await _show_exam_confirmation(update, context, exams)


async def _show_exam_confirmation(update, context, exams):
    lines = ["✅ <b>Found these exams:</b>\n"]
    for e in exams:
        lines.append(f"  • <b>{e['subject']}</b> — {e['exam_date']}")
    lines.append("\nReply <b>yes</b> to confirm, or type corrections (e.g. \"ENT on 2026-03-18\").")
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")
    return ADDEXAM_CONFIRM


async def addexam_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """User confirms or edits the parsed exams."""
    text = update.message.text.strip().lower()
    user = update.effective_user
    if text in ("yes", "y", "confirm", "ok", "correct"):
        exams = context.user_data.get("pending_exams", [])
        if exams_sheet:
            save_exams(exams_sheet, user.id, user.first_name, exams)

        # Show proposed mode
        upcoming = get_upcoming_exams(exams_sheet, user.id) if exams_sheet else []
        mode = get_active_mode(exams_sheet, user.id) if exams_sheet else MODE_NORMAL
        emoji = MODE_EMOJI.get(mode, "🟢")

        plan_lines = [f"\n{emoji} <b>Proposed Mode:</b> {mode} — {MODE_DESC.get(mode, '')}\n"]
        if upcoming:
            plan_lines.append("📅 <b>Your exams:</b>")
            for e in upcoming:
                plan_lines.append(f"  • {e['subject']} — {e['days_left']} days away")

        plan_lines.append("\nShall I activate this study mode? Reply <b>yes</b> to proceed or <b>no</b> to keep Normal mode.")
        await update.message.reply_text("\n".join(plan_lines), parse_mode="HTML")
        context.user_data["mode_to_set"] = mode
        context.user_data["awaiting_mode_approval"] = True
        return ADDEXAM_CONFIRM

    elif context.user_data.get("awaiting_mode_approval"):
        if text in ("yes", "y"):
            mode = context.user_data.get("mode_to_set", MODE_NORMAL)
            manual_modes[user.id] = mode
            await update.message.reply_text(
                f"{MODE_EMOJI.get(mode, '')} <b>{mode} Mode activated!</b>\n"
                "Your study plan has been adjusted. Good luck! 💪",
                parse_mode="HTML"
            )
        else:
            await update.message.reply_text("Keeping Normal mode. Your exams are saved. ✅")
        context.user_data.clear()
        return ConversationHandler.END
    else:
        # User is providing corrections — re-parse
        exams = parse_exam_text(update.message.text)
        if exams:
            context.user_data["pending_exams"] = exams
            return await _show_exam_confirmation(update, context, exams)
        await update.message.reply_text("Couldn't parse that. Reply 'yes' to confirm or retype corrections.")
        return ADDEXAM_CONFIRM


async def addexam_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("Exam entry cancelled.")
    return ConversationHandler.END


# ---------------- /MYEXAMS, /MODE, /BADGES ---------------- #

async def myexams_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show upcoming exams for this student."""
    user_id = update.effective_user.id
    if not exams_sheet:
        await update.message.reply_text("Exams sheet not set up yet.")
        return
    upcoming = get_upcoming_exams(exams_sheet, user_id)
    await update.message.reply_text(format_exams_list(upcoming), parse_mode="HTML")


async def mode_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show or change study mode."""
    user_id = update.effective_user.id
    current = get_active_mode(exams_sheet, user_id, manual_modes.get(user_id)) if exams_sheet else MODE_NORMAL
    emoji   = MODE_EMOJI.get(current, "")

    buttons = [
        [InlineKeyboardButton(f"{MODE_EMOJI[m]} {m}", callback_data=f"setmode_{m}")]
        for m in [MODE_REST, MODE_INTENSIVE, MODE_REVISION, MODE_NORMAL]
    ]
    await update.message.reply_text(
        f"{emoji} <b>Current Mode:</b> {current}\n{MODE_DESC.get(current, '')}\n\n"
        "Tap to switch:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(buttons)
    )


async def badges_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show student's earned badges and current level."""
    user_id = update.effective_user.id
    log_rows = studylog_sheet.get_all_records()

    completed_count = sum(
        1 for r in log_rows
        if _tid(r) == user_id and r.get("Status") == "Completed"
    )
    level = get_level(completed_count)
    next_level, topics_needed = get_next_level(completed_count)

    badge_keys = check_badges(log_rows, user_id)

    lines = [f"🎓 <b>Your Level:</b> {level}"]
    if next_level:
        lines.append(f"   Next: {next_level} (complete {topics_needed} more topics)")
    lines.append(f"\n📚 Topics completed: {completed_count}")

    if badge_keys:
        lines.append("\n🏅 <b>Your Badges:</b>")
        for key in badge_keys:
            if key in BADGES:
                name, desc = BADGES[key]
                lines.append(f"  {name} — <i>{desc}</i>")
    else:
        lines.append("\nNo badges yet — keep studying to earn them! 💪")

    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


# ---------------- TIMETABLE COMMAND ---------------- #

async def timetable_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/timetable — generate and send a 7-day PDF timetable on demand."""
    user_id      = update.effective_user.id
    student_name = update.effective_user.first_name
    await update.message.reply_text("📄 Generating your 7-day timetable PDF...")

    log_rows    = studylog_sheet.get_all_records()
    topics_rows = topics_sheet.get_all_records()
    rev_rows    = revisions_sheet.get_all_records()
    students    = students_sheet.get_all_records()
    student     = next((s for s in students if _tid(s) == user_id), {})
    upcoming    = get_upcoming_exams(exams_sheet, user_id) if exams_sheet else []

    completed_count = sum(1 for r in log_rows if _tid(r) == user_id and r.get("Status") == "Completed")
    level  = get_level(completed_count)
    stats  = generate_weekly_stats(log_rows, user_id)

    plan = build_timetable_plan(log_rows, topics_rows, rev_rows, user_id, student, upcoming)
    try:
        pdf_bytes = generate_timetable_pdf(
            student_name=student_name,
            days=7,
            plan=plan,
            upcoming_exams=upcoming,
            streak=stats["streak"],
            level=level,
        )
        await update.message.reply_document(
            document=InputFile(io.BytesIO(pdf_bytes), filename="my_study_timetable.pdf"),
            caption="📅 Your personalised 7-day study timetable!"
        )
    except Exception as e:
        print(f"[timetable_command] PDF error: {e}")
        await update.message.reply_text("❌ Couldn't generate PDF. Please try again later.")



app = ApplicationBuilder().token(TOKEN).build()

# /addexam conversation
exam_conv = ConversationHandler(
    entry_points=[CommandHandler("addexam", addexam_start)],
    states={
        ADDEXAM_INPUT: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, addexam_receive_text),
            MessageHandler(filters.PHOTO, addexam_receive_photo),
        ],
        ADDEXAM_CONFIRM: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, addexam_confirm),
        ],
    },
    fallbacks=[CommandHandler("cancel", addexam_cancel)],
    per_user=True,
)

# /register conversation
conv = ConversationHandler(
    entry_points=[CommandHandler("register", register)],
    states={
        NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
        YEAR: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_year)],
        HOURS: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_hours)],
        POST_SUBJECT: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_post_subject)],
        POST_TIME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_post_time)],
        SPEED: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_speed)],
        WEAK: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_weak)],
    },
    fallbacks=[]
)

# Core commands
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("today", today))
app.add_handler(CommandHandler("streak", streak))
app.add_handler(CommandHandler("score", score_command))
app.add_handler(CommandHandler("retest", retest_command))
# Phase 3 commands
app.add_handler(CommandHandler("myexams",   myexams_command))
app.add_handler(CommandHandler("mode",      mode_command))
app.add_handler(CommandHandler("badges",    badges_command))
app.add_handler(CommandHandler("timetable", timetable_command))
# Conversations
app.add_handler(exam_conv)
app.add_handler(conv)
# Callbacks & Polls
app.add_handler(CallbackQueryHandler(button_callback))
app.add_handler(PollAnswerHandler(handle_poll_answer))
# Text handlers
app.add_handler(MessageHandler(filters.Regex('(?i)^(start study|done)$'), handle_message))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, mentor_chat))

# Schedulers
if app.job_queue:
    app.job_queue.run_daily(daily_job,  time=time(hour=8, minute=0))
    app.job_queue.run_daily(weekly_job, time=time(hour=8, minute=0), days=(6,), job_kwargs={"misfire_grace_time": 3600})  # Sunday (day 6)
    print("[OK] JobQueue started.")
else:
    print("[WARN] JobQueue not initialized.")

print("[OK] Bot running...")
app.run_polling(read_timeout=60, connect_timeout=60)
