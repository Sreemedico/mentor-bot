"""
report_generator.py
Generates PDF study timetables and weekly text reports for Learning Mentor Bot.
"""
import io
from datetime import datetime, timedelta
from fpdf import FPDF


# ──────────────────────────────────────────────
# COLOUR PALETTE
# Weak topic   → red (220, 53, 69)
# Moderate     → amber (255, 193, 7)
# Strong       → green (40, 167, 69)
# Header row   → dark blue (30, 58, 95)
# Alternating  → light blue (235, 242, 250) / white
# ──────────────────────────────────────────────

def _score_colour(score):
    """Return (R, G, B) based on mastery score."""
    if score is None:
        return (100, 120, 160)      # neutral – no data
    if float(score) >= 7:
        return (40, 167, 69)        # green
    elif float(score) >= 4:
        return (200, 150, 0)        # amber
    else:
        return (220, 53, 69)        # red


class _PDF(FPDF):
    def header(self):
        self.set_fill_color(30, 58, 95)
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 14)
        self.cell(0, 12, "Learning Mentor AI — Study Timetable", ln=True, align="C", fill=True)
        self.set_text_color(0, 0, 0)
        self.ln(2)

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(140, 140, 140)
        self.cell(0, 10, f"Generated on {datetime.now().strftime('%d %b %Y')}  |  Page {self.page_no()}", align="C")


def generate_timetable_pdf(
    student_name: str,
    days: int,
    plan: list,               # [{date, day_label, tasks: [{topic, type, subject, score}]}]
    upcoming_exams: list,     # [{subject, exam_date, days_left}]
    streak: int = 0,
    level: str = "",
) -> bytes:
    """
    Generate a 7-day PDF timetable.
    Returns PDF as bytes (ready to send via Telegram).
    """
    pdf = _PDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # ── Student Info Bar ─────────────────────────
    pdf.set_fill_color(240, 247, 255)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 9, f"Student: {student_name}   |   Level: {level}   |   Streak: {streak} days",
             ln=True, fill=True, align="C")
    pdf.ln(3)

    # ── Exam Countdown (if any) ──────────────────
    if upcoming_exams:
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_text_color(200, 50, 50)
        pdf.cell(0, 7, "Upcoming Exams:", ln=True)
        pdf.set_font("Helvetica", "", 9)
        for e in upcoming_exams[:4]:
            pdf.cell(0, 6, f"  • {e['subject']}  →  {e['exam_date']}  ({e['days_left']} days away)", ln=True)
        pdf.set_text_color(0, 0, 0)
        pdf.ln(2)

    # ── Legend ──────────────────────────────────
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(80, 80, 80)
    pdf.cell(0, 5, "Legend:  🟢 Strong mastery (≥7)   🟡 Moderate (4–7)   🔴 Weak (<4)   ⬜ New topic", ln=True)
    pdf.set_text_color(0, 0, 0)
    pdf.ln(2)

    # ── Column Headers ──────────────────────────
    col_w = [38, 28, 90, 26]   # Date, Type, Topic, Subject
    headers = ["Date", "Type", "Topic", "Subject"]
    pdf.set_fill_color(30, 58, 95)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 9)
    for w, h in zip(col_w, headers):
        pdf.cell(w, 8, h, border=1, align="C", fill=True)
    pdf.ln()
    pdf.set_text_color(0, 0, 0)

    # ── Rows ────────────────────────────────────
    alt = False
    current_date = ""
    for entry in plan:
        date_str = entry.get("date", "")
        day_label = entry.get("day_label", "")
        tasks = entry.get("tasks", [])

        if not tasks:
            continue

        # Date header row
        pdf.set_fill_color(210, 228, 250)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(sum(col_w), 7, f"  {day_label} — {date_str}", border=1, fill=True, ln=True)

        pdf.set_font("Helvetica", "", 8)
        for task in tasks:
            topic   = task.get("topic", "")[:55]
            ttype   = task.get("type", "New")          # "New" or "Revision"
            subject = task.get("subject", "")[:20]
            score   = task.get("score", None)

            # colour row by mastery
            if ttype == "New":
                pdf.set_fill_color(248, 252, 255)
            else:
                r, g, b = _score_colour(score)
                # lighten the colour for the background
                pdf.set_fill_color(min(r + 180, 255), min(g + 180, 255), min(b + 180, 255))

            alt = not alt
            pdf.cell(col_w[0], 6, "", border=1, fill=True)          # blank date col
            pdf.cell(col_w[1], 6, ttype, border=1, align="C", fill=True)
            pdf.cell(col_w[2], 6, topic, border=1, fill=True)
            pdf.cell(col_w[3], 6, subject, border=1, align="C", fill=True)
            pdf.ln()

        pdf.ln(1)

    buf = io.BytesIO()
    pdf.output(buf)
    return buf.getvalue()


# ──────────────────────────────────────────────
# WEEKLY REPORT STATS
# ──────────────────────────────────────────────

def generate_weekly_stats(studylog_rows: list, user_id: int) -> dict:
    """Return a dict of weekly stats for a user."""
    week_ago = (datetime.now().date() - timedelta(days=7)).strftime("%Y-%m-%d")
    user_rows = [r for r in studylog_rows
                 if str(r.get("TelegramID", "")).strip() == str(user_id)
                 and str(r.get("Date", "")) >= week_ago]

    completed = [r for r in user_rows if r.get("Status") == "Completed"]
    score_rows = [r for r in user_rows if r.get("Status") == "MasteryScore"]

    scores = []
    for r in score_rows:
        try:
            scores.append(float(str(r.get("Score") or r.get("score") or "0")))
        except Exception:
            pass

    avg_score = round(sum(scores) / len(scores), 1) if scores else None

    # Streak from all-time completed dates
    all_completed = [r for r in studylog_rows
                     if str(r.get("TelegramID", "")).strip() == str(user_id)
                     and r.get("Status") == "Completed"]
    all_dates = sorted({r.get("Date", "") for r in all_completed})

    today = datetime.now().date()
    date_set = set()
    for d in all_dates:
        try:
            date_set.add(datetime.strptime(d, "%Y-%m-%d").date())
        except Exception:
            pass
    streak = 0
    cur = today
    while cur in date_set:
        streak += 1
        cur -= timedelta(days=1)

    return {
        "topics_this_week": len(completed),
        "quizzes_taken":    len(score_rows),
        "avg_mastery":      avg_score,
        "streak":           streak,
    }


def build_timetable_plan(
    studylog_rows: list,
    topics_rows: list,
    revisions_rows: list,
    user_id: int,
    student: dict,
    upcoming_exams: list,
    days: int = 7,
) -> list:
    """
    Build a day-by-day study plan list for the PDF.
    Returns [{date, day_label, tasks:[{topic, type, subject, score}]}]
    """
    from exam_manager import MODE_EXAM, MODE_CRUNCH

    today = datetime.now().date()
    plan = []
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday",
                 "Friday", "Saturday", "Sunday"]

    # Get mastery scores per topic for colour coding
    mastery_map = {}
    for row in studylog_rows:
        if str(row.get("TelegramID", "")).strip() != str(user_id):
            continue
        if row.get("Status") != "MasteryScore":
            continue
        t = row.get("TopicName") or row.get("Topic", "")
        try:
            s = float(str(row.get("Score") or row.get("score") or "0"))
            mastery_map[t] = s
        except Exception:
            pass

    # Determine mode
    nearest_days = upcoming_exams[0]["days_left"] if upcoming_exams else 999
    exam_mode = nearest_days <= 14
    exam_subject = upcoming_exams[0]["subject"] if upcoming_exams else None

    # Pool of topics to assign (mock – pick unattempted active topics)
    active_topics = [t for t in topics_rows
                     if str(t.get("Active", "")).strip().lower() == "yes"]

    attempted_topics = {
        (row.get("TopicName") or row.get("Topic", ""))
        for row in studylog_rows
        if str(row.get("TelegramID", "")).strip() == str(user_id)
        and row.get("Status") in ("Completed", "Assigned")
    }

    # Pending revisions pool
    pending_revisions = [
        r for r in revisions_rows
        if str(r.get("TelegramID", "")).strip() == str(user_id)
        and r.get("Status") == "Pending"
    ]

    rev_queue = list(pending_revisions)
    new_topic_pool = [t for t in active_topics
                      if (t.get("TopicName") or t.get("Topic", "")) not in attempted_topics]

    if exam_mode and exam_subject:
        # Prioritise topics from exam subject
        new_topic_pool.sort(key=lambda t: (
            0 if exam_subject.lower() in str(t.get("Subject", "")).lower() else 1,
            mastery_map.get(t.get("TopicName", ""), 10)  # weak first
        ))
    else:
        # Sort by lastAssigned (oldest first)
        new_topic_pool.sort(key=lambda t: t.get("LastAssigned") or "1900-01-01")

    for i in range(days):
        date = today + timedelta(days=i)
        date_str = date.strftime("%Y-%m-%d")
        day_label = day_names[date.weekday()]

        tasks = []

        # Assign one revision if pending
        if rev_queue:
            rev = rev_queue.pop(0)
            rev_topic = rev.get("TopicName", rev.get("Topic", ""))
            tasks.append({
                "topic":   rev_topic,
                "type":    "Revision",
                "subject": "",
                "score":   mastery_map.get(rev_topic),
            })

        # Assign one new topic (skip on crunch days)
        if not exam_mode or nearest_days > 3:
            if new_topic_pool:
                tp = new_topic_pool.pop(0)
                tasks.append({
                    "topic":   tp.get("TopicName") or tp.get("Topic", ""),
                    "type":    "New",
                    "subject": tp.get("Subject", ""),
                    "score":   None,
                })
        else:
            # Crunch: only revisions of weak topics
            if rev_queue:
                rev = rev_queue.pop(0)
                rev_topic = rev.get("TopicName", rev.get("Topic", ""))
                tasks.append({
                    "topic":   rev_topic,
                    "type":    "Revision",
                    "subject": "",
                    "score":   mastery_map.get(rev_topic),
                })

        plan.append({"date": date_str, "day_label": day_label, "tasks": tasks})

    return plan
