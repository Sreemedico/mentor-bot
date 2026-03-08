# 🧠 Learning Mentor AI Agent  
### An Adaptive, Lifelong Medical Learning System

---

## 📌 Project Vision

Learning Mentor is a self-evolving AI-driven learning system designed for medical students.  

It functions as a:

- 📚 Personalized study planner  
- 🔁 Spaced revision engine  
- 📊 Performance tracking system  
- 🤖 Adaptive AI agent  
- 🎯 Long-term cognitive optimization engine  

The ultimate goal is to build a **lifelong autonomous learning agent** that continuously improves student retention, performance, and discipline.

---

# 🏗 System Architecture

## 1️⃣ Interface Layer
**Platform:** Telegram Bot  

Handles:
- Registration
- Daily topic delivery
- Study tracking
- AI question answering
- Revision reminders
- Streak display

---

## 2️⃣ Core Decision Engine (Agent Brain)

The Agent Brain decides:

- What topic to assign
- Whether revision overrides new topic
- Weak subject prioritization
- Revision scheduling
- Difficulty adaptation
- Load balancing

### Decision Flow

```
Check revision due?
    ├─ Yes → Send revision
    └─ No → Generate new topic
```

---

## 3️⃣ Database Layer (Google Sheets)

### 📘 Students Sheet
Stores:
- TelegramID
- Name
- Year
- StudyHours
- PostingSubject
- PostingTime
- Speed
- WeakSubjects
- Active

---

### 📗 Topics Sheet
Stores:
- Subject
- TopicName
- EstHours
- Year
- Active
- LastAssigned

---

### 📙 StudyLog Sheet
Stores:
- TelegramID
- Name
- Date
- Status (Assigned / Started / Completed / Rated)
- TopicName / Rating

Purpose:
- Behavior tracking
- Streak calculation
- Performance analytics

---

### 📕 Revisions Sheet
Stores:
- TelegramID
- Name
- TopicName
- RevisionDate
- Status (Pending / Done)

Used for spaced repetition engine.

---

# 🔁 Spaced Revision Engine

When a topic is completed:

Automatically schedules revisions at:

- +1 day
- +3 days
- +7 days
- +21 days

Future versions:
- Dynamic interval adjustment
- Based on AI mastery scoring

---

# 📊 Streak System

Calculates:

- Current streak
- Total study days
- Longest streak (future)
- Revision consistency (future)

Purpose:
- Discipline reinforcement
- Behavioral consistency

---

# 🤖 AI Rating Engine (Next Phase)

Instead of manual 1–5 rating:

### Flow

1. AI generates 3–5 questions from PYQ database.
2. Student answers.
3. AI evaluates responses.
4. AI assigns:
   - Topic Mastery Score
   - Subject Mastery Score
   - Confidence Score

This replaces subjective self-rating.

---

# 🧠 Mastery Model (Planned)

Each topic will maintain:

- Mastery Score (0–100)
- Revision Success Rate
- Difficulty Level
- Forgetting Curve Weight

Each subject will maintain:

- Cumulative Strength Index
- Weakness Trend

Each student will maintain:

- Discipline Index
- Burnout Index
- Adaptability Score

---

# 🔄 Adaptive Scheduling Engine (Future Upgrade)

Instead of fixed intervals:

| Rating | Next Revision |
|--------|--------------|
| Low    | Sooner       |
| Medium | Standard     |
| High   | Extended     |

Agent dynamically modifies:
- Revision frequency
- Topic difficulty
- Daily workload
- Weak subject exposure

---

# 🌅 8AM Autonomous Scheduler

Daily automation:

1. Runs every morning
2. Checks revision due
3. If none → assigns new topic
4. Sends Telegram notification
5. Logs assignment

System runs without manual intervention.

---

# 📈 Long-Term Agent Evolution Plan

## Phase 1 – Core System (Current)
- Topic scheduling
- Revision engine
- Streak system
- Weak subject prioritization

## Phase 2 – AI Integration
- AI question generation
- Automated answer grading
- Dynamic mastery scoring

## Phase 3 – Intelligence Layer
- Predict burnout risk
- Predict exam readiness
- Adaptive load balancing
- Smart rest days

## Phase 4 – Full AI Agent
- Continuous learning from behavior
- Long-term optimization
- Automatic difficulty calibration
- Predictive performance modeling

---

# 🎯 Product Philosophy

This is not just a bot.

It is:

> A Behavioral Reinforcement AI System for Medical Students

Combining:
- Cognitive science
- Spaced repetition
- Performance analytics
- AI grading
- Adaptive scheduling
- Discipline psychology

---

# 🚀 Future Expansion

- Web dashboard
- Admin analytics panel
- Cloud hosting
- Multi-institution deployment
- SaaS model for MBBS students

---

# 🧭 End Goal

Create a lifelong AI learning companion that:

- Understands the student
- Adapts over years
- Improves retention automatically
- Evolves with academic progression
- Operates autonomously

---

# 🔐 Current Tech Stack

- Python
- python-telegram-bot
- Google Sheets (Database Layer)
- JobQueue Scheduler
- AI Layer (Planned: OpenAI / Local LLM)
- Custom Rule-Based Decision Engine

---

# 🧠 Final Statement

Learning Mentor is being designed as a perpetual adaptive AI agent capable of evolving from a structured rule-based system into a self-improving educational intelligence platform.

---

**Version:** 1.0  
**Status:** Active Development  
**Founder:** Sree  
**Project Type:** Adaptive AI Learning System  
