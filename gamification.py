"""
gamification.py
Badges, levels, and weekly leaderboard for Learning Mentor Bot.
"""
from datetime import datetime, timedelta

# ──────────────────────────────────────────────
# LEVELS
# ──────────────────────────────────────────────

LEVELS = [
    (0,   "🌱 Intern"),
    (10,  "🩺 Resident"),
    (25,  "👨‍⚕️ Registrar"),
    (50,  "🏅 Consultant"),
    (100, "🎓 Professor"),
]


def get_level(topics_completed: int) -> str:
    """Return the level label based on total topics completed."""
    level = LEVELS[0][1]
    for threshold, name in LEVELS:
        if topics_completed >= threshold:
            level = name
    return level


def get_next_level(topics_completed: int) -> tuple:
    """Return (next_level_name, topics_needed) or None if at max."""
    for i, (threshold, name) in enumerate(LEVELS):
        if topics_completed < threshold:
            return name, threshold - topics_completed
    return None, 0


# ──────────────────────────────────────────────
# BADGE DEFINITIONS
# ──────────────────────────────────────────────

BADGES = {
    "streak_7":       ("🔥 Streak Master",    "7-day study streak"),
    "streak_30":      ("🔥🔥 Unstoppable",     "30-day study streak"),
    "perfect_score":  ("💯 Perfect Score",     "10/10 on a quiz"),
    "exam_warrior":   ("⚔️ Exam Warrior",      "Completed Exam Mode"),
    "comeback":       ("💪 Comeback Kid",      "Studied after 3+ day break"),
    "speed_learner":  ("⚡ Speed Learner",     "3 topics in one week"),
    "first_complete": ("🎯 First Step",        "First topic completed"),
    "top_student":    ("🌟 Top Student",       "Highest mastery in the batch this week"),
}


def check_badges(studylog_rows: list, user_id: int, latest_score: float = None) -> list:
    """
    Check all badge conditions for a user. Returns list of newly-earned badge keys.
    studylog_rows = all rows from StudyLog sheet.
    """
    user_rows = [r for r in studylog_rows if str(r.get("TelegramID", "")).strip() == str(user_id)]
    earned = []

    completed = [r for r in user_rows if r.get("Status") == "Completed"]
    score_rows = [r for r in user_rows if r.get("Status") == "MasteryScore"]

    # First topic completed
    if len(completed) == 1:
        earned.append("first_complete")

    # Streak badges
    completed_dates = sorted({r.get("Date", "") for r in completed})
    streak = _calc_streak(completed_dates)
    if streak >= 30:
        earned.append("streak_30")
    elif streak >= 7:
        earned.append("streak_7")

    # comeback: studied after 3+ day break
    if len(completed) >= 2:
        dates = sorted(completed_dates)
        for i in range(1, len(dates)):
            try:
                d1 = datetime.strptime(dates[i-1], "%Y-%m-%d").date()
                d2 = datetime.strptime(dates[i],   "%Y-%m-%d").date()
                if (d2 - d1).days >= 3 and i == len(dates) - 1:
                    earned.append("comeback")
            except Exception:
                pass

    # Speed learner: 3 topics in last 7 days
    week_ago = (datetime.now().date() - timedelta(days=7)).strftime("%Y-%m-%d")
    recent = [r for r in completed if r.get("Date", "") >= week_ago]
    if len(recent) >= 3:
        earned.append("speed_learner")

    # Perfect score
    if latest_score is not None and latest_score >= 10.0:
        earned.append("perfect_score")

    return list(set(earned))


def format_badge_message(badge_keys: list) -> str:
    """Format a list of badge keys into a congratulation message."""
    if not badge_keys:
        return ""
    lines = ["🏅 <b>New Badge Earned!</b>"]
    for key in badge_keys:
        if key in BADGES:
            name, desc = BADGES[key]
            lines.append(f"  {name} — <i>{desc}</i>")
    return "\n".join(lines)


def _calc_streak(completed_dates: list) -> int:
    """Calculate current streak from sorted list of YYYY-MM-DD date strings."""
    if not completed_dates:
        return 0
    today = datetime.now().date()
    date_set = set()
    for d in completed_dates:
        try:
            date_set.add(datetime.strptime(d, "%Y-%m-%d").date())
        except Exception:
            pass
    streak = 0
    current = today
    while current in date_set:
        streak += 1
        current -= timedelta(days=1)
    return streak


# ──────────────────────────────────────────────
# LEADERBOARD
# ──────────────────────────────────────────────

def get_weekly_leaderboard(studylog_rows: list, students_rows: list) -> str:
    """
    Return formatted leaderboard of top 3 students by avg mastery this week.
    """
    week_ago = (datetime.now().date() - timedelta(days=7)).strftime("%Y-%m-%d")
    scores_by_user = {}

    for row in studylog_rows:
        if row.get("Status") != "MasteryScore":
            continue
        if str(row.get("Date", "")) < week_ago:
            continue
        uid = str(row.get("TelegramID", "")).strip()
        try:
            score = float(str(row.get("Score") or row.get("score") or "0"))
        except Exception:
            continue
        if uid not in scores_by_user:
            scores_by_user[uid] = []
        scores_by_user[uid].append(score)

    # Build leaderboard entries
    entries = []
    for uid, scores in scores_by_user.items():
        avg = round(sum(scores) / len(scores), 1)
        # find name
        name = uid
        for s in students_rows:
            if str(s.get("TelegramID", "")).strip() == uid:
                name = s.get("Name", uid)
                break
        entries.append((name, avg, len(scores)))

    entries.sort(key=lambda x: x[1], reverse=True)

    if not entries:
        return "No quiz scores recorded this week yet."

    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 <b>This Week's Top Students:</b>\n"]
    for i, (name, avg, count) in enumerate(entries[:3]):
        medal = medals[i] if i < len(medals) else "  "
        lines.append(f"{medal} <b>{name}</b> — {avg}/10 avg ({count} quizzes)")

    return "\n".join(lines)
