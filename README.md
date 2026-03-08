# 🧠 Learning Mentor AI Bot

An adaptive AI-powered Telegram bot that acts as a personal academic mentor for medical students. It schedules daily study topics, runs spaced-repetition revision cycles, generates AI-powered MCQ quizzes, tracks performance, and delivers weekly reports — all through Telegram.

---

## ✨ Features

- 📚 **Smart Topic Scheduling** — Assigns daily topics based on clinical posting, weak subjects, and study speed
- 🔁 **Spaced Revision Engine** — Auto-schedules revision at +1, +3, +7, and +21 day intervals (adaptive based on mastery score)
- 🤖 **AI MCQ Quiz Generation** — Generates topic-specific MCQs from a PDF knowledge base via Gemini AI
- 📊 **Mastery Scoring** — Scores each quiz (0–10) and adjusts revision frequency accordingly
- 🏆 **Gamification** — Badges, levels, and weekly leaderboards to drive discipline
- 📅 **Exam Mode** — Exam-aware study planning with crunch, recovery, and intensive modes
- 📄 **PDF Timetable & Reports** — Auto-generates weekly PDF study timetables and progress reports
- 🔑 **Gemini API Key Rotation** — Rotates through multiple API keys automatically to handle rate limits
- ☁️ **Google Sheets as Database** — All student data, study logs, topics, and revisions stored in Google Sheets

---

## 🏗 Tech Stack

| Component | Technology |
|-----------|------------|
| Bot Interface | `python-telegram-bot` v20 |
| AI Layer | Google Gemini (`google-genai`) |
| Vector Search | Qdrant Cloud |
| Database | Google Sheets (via `gspread`) |
| PDF Processing | `pypdf` + Qdrant embeddings |
| Report Generation | `fpdf2` + `Pillow` |
| Scheduler | `APScheduler` |

---

## 🚀 Setup

### 1. Clone the repo
```bash
git clone https://github.com/YOUR_USERNAME/learning-mentor-bot.git
cd learning-mentor-bot
```

### 2. Create a virtual environment
```bash
python -m venv .venv
.venv\Scripts\activate   # Windows
source .venv/bin/activate # macOS/Linux
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure environment variables
```bash
cp .env.example .env
# Edit .env and fill in your actual keys
```

### 5. Add Google credentials
- Download your Google Service Account JSON file
- Rename it to `credentials.json` and place it in the project root
- Share your Google Sheet (`LearningMentorDB`) with the service account email

### 6. Run the bot
```bash
python bot.py
```

---

## 📁 Project Structure

```
learning-mentor-bot/
├── bot.py                    # Main Telegram bot — entry point
├── gemini_manager.py         # Gemini API key rotation manager
├── pdf_pipeline.py           # PDF ingestion + Qdrant quiz generation
├── exam_manager.py           # Exam scheduling and study mode logic
├── gamification.py           # Badges, levels, leaderboard
├── report_generator.py       # PDF timetable and weekly report generation
├── form_builder.py           # Google Forms MCQ builder
├── knowledge_base_builder.py # PDF → Qdrant vector store builder
├── requirements.txt
├── .env.example              # Template for environment variables
├── scripts/
│   ├── add_ent_topics.py     # One-time script: bulk-add ENT topics to Sheets
│   └── fix_ent_subjects.py   # One-time script: fix ENT subject column values
└── docs/
    ├── Productdescription.md # Product vision & architecture overview
    └── Technicaldoc.md       # Technical documentation
```

---

## 🔐 Environment Variables

See `.env.example` for all required variables:

| Variable | Description |
|----------|-------------|
| `BOT_TOKEN` | Telegram bot token from @BotFather |
| `GEMINI_API_KEY` | Gemini API key(s), comma-separated for rotation |
| `QDRANT_URL` | Qdrant cluster URL |
| `QDRANT_API_KEY` | Qdrant API key |

---

## 📌 Google Sheets Schema

The bot uses a Google Sheet called **`LearningMentorDB`** with these tabs:

| Sheet | Purpose |
|-------|---------|
| `Students` | Student profiles (name, year, posting, weak subjects) |
| `Topics` | Topic list with subject, active status, last assigned date |
| `StudyLog` | Daily activity log (assigned, started, completed, scored) |
| `Revisions` | Scheduled revision dates per topic per student |
| `Exams` | Upcoming exam dates for exam-mode scheduling |

---

## 👤 Author

**Sree** — Built as an adaptive AI learning companion for MBBS students.

---

*Version: 1.0 | Status: Active Development*
