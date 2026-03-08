# 🧠 Learning Mentor AI Agent  
## Technical Architecture Documentation (Developer Version)

---

# 1️⃣ System Overview

Learning Mentor is an event-driven, state-aware Telegram-based AI learning system built using Python and Google Sheets as a lightweight database layer.

The system architecture follows a layered design:

```
User (Telegram)
        │
        ▼
Telegram Bot Interface Layer
        │
        ▼
Core Application Layer (Decision Engine)
        │
        ▼
Data Layer (Google Sheets DB)
        │
        ▼
Scheduler Layer (JobQueue Automation)
```

---

# 2️⃣ High-Level Architecture

```
┌──────────────────────────────┐
│ Telegram Client (Student)   │
└───────────────┬──────────────┘
                │
                ▼
┌──────────────────────────────┐
│ Telegram Bot (python-telegram-bot) │
│ - Commands                   │
│ - Message handlers           │
│ - Conversation handler       │
│ - JobQueue scheduler         │
└───────────────┬──────────────┘
                │
                ▼
┌──────────────────────────────┐
│ Core Decision Engine         │
│ - Topic Generator            │
│ - Weak Subject Prioritizer   │
│ - Revision Override Logic    │
│ - Streak Calculator          │
│ - Rating Processor           │
└───────────────┬──────────────┘
                │
                ▼
┌──────────────────────────────┐
│ Google Sheets (Data Layer)   │
│ - Students                   │
│ - Topics                     │
│ - StudyLog                   │
│ - Revisions                  │
└──────────────────────────────┘
```

---

# 3️⃣ Technology Stack

| Layer | Technology |
|-------|------------|
| Language | Python 3.11 |
| Bot Framework | python-telegram-bot v20+ |
| Scheduler | PTB JobQueue |
| Database | Google Sheets (gspread) |
| Hosting | Local / Cloud (future) |
| AI Layer | Planned (OpenAI / Local LLM) |

---

# 4️⃣ Application Layers Explained

---

## 4.1 Interface Layer (Telegram)

### Responsibilities:
- Accept user commands
- Handle conversational registration flow
- Process study session messages
- Send automated daily messages

### Key Components:
- `CommandHandler`
- `MessageHandler`
- `ConversationHandler`
- `JobQueue`

---

## 4.2 Core Decision Engine

This is the intelligence layer (currently rule-based).

### Modules:

### A) Topic Generation Engine

Inputs:
- Student profile
- Weak subjects
- Active topics
- LastAssigned timestamps

Process:
1. Filter by active topics
2. Filter by posting subject
3. Apply weak subject prioritization (50%)
4. Sort by oldest LastAssigned
5. Select top candidate
6. Update LastAssigned in DB

Output:
- Topic object

---

### B) Spaced Revision Engine

Triggered on topic completion.

Schedules revisions at:
- +1 day
- +3 days
- +7 days
- +21 days

Stored in:
`Revisions` sheet

Future enhancement:
- Dynamic interval adjustment based on AI grading

---

### C) Daily Scheduler Engine

Runs daily at 08:00 using JobQueue.

Flow:

```
For each active student:
    Check revision due?
        YES → Send revision
        NO  → Generate new topic
```

Ensures system autonomy.

---

### D) Streak Engine

Reads StudyLog:

```
Find consecutive "Completed" dates
Count backward from today
```

Outputs:
- Current streak
- Total study days

---

### E) Session State Tracking

In-memory dictionaries:

```
active_sessions[user_id]
current_topic[user_id]
```

Used to:
- Prevent duplicate sessions
- Track which topic was assigned
- Trigger revision scheduling correctly

---

# 5️⃣ Database Schema

---

## 5.1 Students Sheet

| Column | Purpose |
|--------|----------|
| TelegramID | Primary key |
| Name | Display |
| Year | Academic year |
| StudyHours | Daily availability |
| PostingSubject | Current rotation |
| PostingTime | Clinical hours |
| Speed | Learning speed |
| WeakSubjects | Priority subjects |
| Active | Boolean |

---

## 5.2 Topics Sheet

| Column | Purpose |
|--------|----------|
| Subject | Topic category |
| TopicName | Unique topic name |
| EstHours | Estimated duration |
| Year | Academic year |
| Active | Availability flag |
| LastAssigned | Rotation timestamp |

---

## 5.3 StudyLog Sheet

| Column | Purpose |
|--------|----------|
| TelegramID | Foreign key |
| Name | Student name |
| Date | YYYY-MM-DD |
| Status | Assigned / Started / Completed / Rated |
| TopicName or Rating | Context value |

Used for:
- Behavior tracking
- Streak calculation
- Analytics foundation

---

## 5.4 Revisions Sheet

| Column | Purpose |
|--------|----------|
| TelegramID | Foreign key |
| Name | Student |
| TopicName | Revision topic |
| RevisionDate | Due date |
| Status | Pending / Done |

---

# 6️⃣ Event Flow

---

## 6.1 Registration Flow

```
/register
 → Name
 → Year
 → StudyHours
 → Posting
 → Speed
 → Weak subjects
 → Save to Students DB
```

---

## 6.2 Daily Assignment Flow

Manual:
```
/today
```

Automatic:
```
08:00 Scheduler
```

Process:
1. Check revision due
2. If none → generate topic
3. Log assignment
4. Send message

---

## 6.3 Study Completion Flow

```
START STUDY
 → Log Started

DONE
 → Log Completed
 → Schedule revisions
 → Prompt rating

Rating 1–5
 → Log Rated
```

---

# 7️⃣ Planned AI Layer Architecture

Future architecture:

```
User Answer
     │
     ▼
AI Evaluation Engine
     │
     ▼
Mastery Score Calculation
     │
     ▼
Adaptive Scheduler Update
```

AI will:
- Generate questions from PYQ database
- Evaluate answers
- Assign mastery score
- Adjust revision interval dynamically

---

# 8️⃣ Scalability Considerations

Current:
- Google Sheets as DB
- In-memory session tracking

Future migration path:
- PostgreSQL / Supabase
- Redis for session memory
- FastAPI backend
- Docker deployment
- Cloud hosting

---

# 9️⃣ Limitations (Current Version)

- Sheets API latency
- In-memory session state (resets on restart)
- No persistent mastery scoring yet
- Static revision intervals

---

# 🔟 Roadmap for Developer Expansion

### Immediate Upgrades:
- Daily topic lock
- Persistent session memory
- AI-based rating replacement

### Mid-Term:
- Mastery scoring engine
- Dynamic revision intervals
- Weekly performance analytics

### Long-Term:
- Web dashboard
- Institutional multi-user support
- AI predictive performance model

---

# 11️⃣ Design Philosophy

The system follows:

- Event-driven architecture
- Rule-based decision engine (Phase 1)
- Feedback-loop adaptive engine (Phase 2)
- AI-driven self-evolving agent (Phase 3)

---

# 12️⃣ End Goal

Transform this from:

Rule-based Telegram bot

into

> A lifelong autonomous AI learning agent capable of adapting over years of medical training.

---

**Version:** Technical Spec v1.0  
**Status:** Core Stable  
**Maintainer:** Sree  
