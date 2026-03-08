"""
pdf_pipeline.py
===============
Live pipeline used by bot.py at quiz time.

- Loads Qdrant client once at startup (singleton)
- Retrieves top-N relevant chunks for a topic via semantic search
- Calls Gemini Flash to generate a rich quiz object:
    {
      "mcqs": [...],
      "explanations": [...],
      "difficulty": "Medium",
      "suggested_revision_days": 7
    }
"""

import os
import sys
import json
import asyncio
from dotenv import load_dotenv
from google import genai
from qdrant_client import QdrantClient
from gemini_manager import key_manager

# Reconfigure stdout for Windows console Unicode support
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

load_dotenv()

# ─── CONFIG ───────────────────────────────────────────────────────────────────

QDRANT_URL       = os.getenv("QDRANT_URL")
QDRANT_API_KEY   = os.getenv("QDRANT_API_KEY")
COLLECTION_NAME  = "medical_knowledge"
EMBEDDING_MODEL  = "gemini-embedding-001"
GEMINI_MODEL     = "gemini-2.0-flash"

# ─── SINGLETON CLIENT ─────────────────────────────────────────────────────────

_qdrant_client: QdrantClient | None = None

def init_qdrant() -> QdrantClient:
    """Initialize and cache Qdrant client (called once at bot startup)."""
    global _qdrant_client
    if _qdrant_client is None:
        if not QDRANT_URL or not QDRANT_API_KEY:
            print("[WARN] QDRANT_URL or QDRANT_API_KEY not set. PDF pipeline will use AI-only mode.")
            return None
        _qdrant_client = QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY)
        print("[OK] Qdrant client initialized.")
    return _qdrant_client

def is_kb_available() -> bool:
    """Check if Qdrant knowledge base is reachable."""
    client = init_qdrant()
    if client is None:
        return False
    try:
        collections = [c.name for c in client.get_collections().collections]
        return COLLECTION_NAME in collections
    except Exception:
        return False

# ─── CHUNK RETRIEVAL ──────────────────────────────────────────────────────────

def get_chunks(topic_name: str, n: int = 5) -> list[str]:
    """
    Query Qdrant for the top-N text chunks most semantically relevant to topic_name.
    Returns a list of text strings. Falls back to empty list if KB unavailable.
    """
    qdrant = init_qdrant()
    if qdrant is None:
        return []

    try:
        # Embed the topic name as a query vector with retry on rate limit
        for embed_attempt in range(len(key_manager.keys)):
            try:
                client = key_manager.get_client()
                result = client.models.embed_content(
                    model=EMBEDDING_MODEL,
                    contents=topic_name,
                )
                break  # Success
            except Exception as embed_e:
                err = str(embed_e).lower()
                if ("429" in err or "quota" in err or "resource_exhausted" in err) and key_manager.rotate_key():
                    continue
                raise embed_e

        query_vector = result.embeddings[0].values

        # Search Qdrant
        response = qdrant.query_points(
            collection_name=COLLECTION_NAME,
            query=query_vector,
            limit=n,
            with_payload=True
        )

        chunks = [
            point.payload.get("text", "")
            for point in response.points
            if point.payload and point.payload.get("text")
        ]
        print(f"📚 KB: Found {len(chunks)} chunks for '{topic_name}'")
        return chunks

    except Exception as e:
        print(f"⚠️  KB query failed for '{topic_name}': {e}")
        return []

# ─── QUIZ GENERATION ──────────────────────────────────────────────────────────

async def generate_quiz(topic_name: str) -> dict:
    """
    Generate a rich quiz for a topic using Gemini Flash.
    If PDF chunks are available, uses them as context.
    Falls back to AI-only generation if KB is unavailable.

    Returns:
        {
            "mcqs": [{"question": "...", "options": ["A.","B.","C.","D."], "answer": "A."}],
            "explanations": ["1-line clinical reason per MCQ"],
            "difficulty": "Easy|Medium|Hard",
            "suggested_revision_days": int,
            "source": "pdf"|"ai"
        }
    """
    chunks = get_chunks(topic_name, n=5)
    source = "pdf" if chunks else "ai"

    if chunks:
        context_block = "\n\n---\n".join(chunks[:5])
        source_instruction = "Base your questions on the provided source text."
    else:
        context_block = ""
        source_instruction = (
            "No textbook content is available for this topic. "
            "Generate clinically accurate questions from your medical knowledge. "
            "Mark all questions as AI-generated."
        )

    context_section = f"Source Text:\n---\n{context_block}\n---" if context_block else ""
    ai_gen_bool = str(source == "ai").lower()

    prompt = f"""You are a senior medical examiner creating a high-quality assessment for a medical student.

Topic: {topic_name}

{context_section}

Task: {source_instruction}

Generate:
1. Exactly 5 MCQs (each with 4 options A, B, C, D — mark the correct one)
2. A 1-line clinical explanation for each correct answer
3. Overall difficulty: Easy, Medium, or Hard
4. Recommended revision interval in days (based on difficulty: Easy=14, Medium=7, Hard=3)
5. Set "ai_generated" to {ai_gen_bool} for all questions

Respond ONLY with valid JSON, no extra text:
{{
  "mcqs": [
    {{"question": "...", "options": ["A. ...", "B. ...", "C. ...", "D. ..."], "answer": "A. ...", "ai_generated": {ai_gen_bool}}}
  ],
  "explanations": ["1-line clinical reason for Q1 answer", "..."],
  "difficulty": "Medium",
  "suggested_revision_days": 7
}}"""

    max_total_attempts = max(9, len(key_manager.keys) * 3)

    for attempt in range(max_total_attempts):
        try:
            client = key_manager.get_client()
            response = await client.aio.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt
            )
            text = response.text.strip()

            # Strip markdown code blocks if present
            if text.startswith("```"):
                text = "\n".join(text.split("\n")[1:])
                if text.startswith("json"):
                    text = text[4:]
                text = text.rstrip("```").strip()

            quiz = json.loads(text)
            quiz["source"] = source

            # Validate required keys
            if not all(k in quiz for k in ["mcqs", "explanations", "difficulty", "suggested_revision_days"]):
                raise ValueError("Missing required keys in Gemini response.")

            print(f"✅ Quiz generated [{quiz['difficulty']}] via {'PDF+Gemini' if source == 'pdf' else 'AI-only'}")
            return quiz

        except Exception as e:
            err = str(e).lower()
            if ("resource_exhausted" in err or "429" in err or "quota" in err):
                print(f"⏳ Rate limit hit on {key_manager.current_key_label()}. Rotating...")
                if key_manager.rotate_key():
                    continue  # Try again immediately with new key
                else:
                    wait = 30
                    print(f"⏳ All keys exhausted. Waiting {wait}s then resetting to key 1...")
                    await asyncio.sleep(wait)
                    key_manager.reset_keys()
                    continue
            print(f"❌ Quiz generation failed on attempt {attempt + 1}: {e}")

    # Final fallback — return empty quiz
    return {
        "mcqs": [],
        "explanations": [],
        "difficulty": "Medium",
        "suggested_revision_days": 7,
        "source": "failed"
    }

# ─── DIFFICULTY BADGE ─────────────────────────────────────────────────────────

def difficulty_badge(difficulty: str) -> str:
    """Return an emoji badge for the difficulty level."""
    return {
        "Easy":   "🟢 Easy",
        "Medium": "🟡 Medium",
        "Hard":   "🔴 Hard",
    }.get(difficulty, "🟡 Medium")
