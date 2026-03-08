"""
knowledge_base_builder.py
=========================
One-time script to:
1. Load all topics from Google Sheets
2. Chunk PDFs by topic (improved section-boundary detection)
3. Embed chunks using gemini-embedding-001
4. Upload vectors to Qdrant Cloud
5. Print a report of unindexed topics

Usage:
    python knowledge_base_builder.py --pdf ENT_ed8.pdf
    python knowledge_base_builder.py --pdf ENT_ed8.pdf --pdf Surgery_Bailey.pdf
"""

import os
import re
import sys
import json
import argparse
import uuid
from pathlib import Path

import gspread
from oauth2client.service_account import ServiceAccountCredentials
from pypdf import PdfReader
from dotenv import load_dotenv
from google import genai
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct

load_dotenv()

# ─── CONFIG ───────────────────────────────────────────────────────────────────

GEMINI_API_KEY   = os.getenv("GEMINI_API_KEY", "").split(",")[0].strip()  # use first key for builder
QDRANT_URL       = os.getenv("QDRANT_URL")
QDRANT_API_KEY   = os.getenv("QDRANT_API_KEY")
COLLECTION_NAME  = "medical_knowledge"
EMBEDDING_MODEL  = "gemini-embedding-001"
EMBEDDING_DIM    = 3072  # gemini-embedding-001 dimension

CREDENTIALS_FILE = "credentials.json"
SHEET_SCOPES     = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive"
]

_genai_client = genai.Client(api_key=GEMINI_API_KEY)

# ─── SHEET HELPERS ────────────────────────────────────────────────────────────

def load_topics_from_sheet() -> list[dict]:
    """Pull all active topics from Google Sheets Topics tab."""
    creds  = ServiceAccountCredentials.from_json_keyfile_name(CREDENTIALS_FILE, SHEET_SCOPES)
    client = gspread.authorize(creds)
    sheet  = client.open("LearningMentorDB").worksheet("Topics")
    rows   = sheet.get_all_records()
    topics = [
        {"topic_name": r.get("TopicName","").strip(), "subject": r.get("Subject","").strip()}
        for r in rows
        if str(r.get("Active","")).strip().lower() == "yes" and r.get("TopicName","").strip()
    ]
    print(f"[OK] Loaded {len(topics)} active topics from sheet.", flush=True)
    return topics

# ─── PDF CHUNKING ─────────────────────────────────────────────────────────────

# Heading detection: ALL-CAPS lines or lines starting with a chapter/section number
_HEADING_RE = re.compile(
    r"^(?:[A-Z][A-Z\s\-]{4,}|(?:Chapter|Section|CHAPTER|SECTION)\s+\d+|\d+[\.\s]+[A-Z])",
    re.MULTILINE
)

def extract_full_text(pdf_path: str) -> list[tuple[int, str]]:
    """Extract (page_number, text) tuples from a PDF."""
    reader = PdfReader(pdf_path)
    pages  = []
    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        pages.append((i + 1, text))
    return pages


def find_section_start(full_text: str, match_idx: int) -> int:
    """
    Scan backward from match_idx to find the nearest heading line.
    Returns the index of the heading start, or max 800 chars back.
    """
    search_start = max(0, match_idx - 800)
    region = full_text[search_start:match_idx]
    # Find all heading matches in the region
    heading_matches = list(_HEADING_RE.finditer(region))
    if heading_matches:
        last_heading = heading_matches[-1]
        return search_start + last_heading.start()
    # Fallback: 300 chars before match
    return max(0, match_idx - 300)


def chunk_pdf_by_topics(pdf_path: str, topics: list[dict]) -> list[dict]:
    """
    Map each topic to a relevant section in the PDF.

    Improved strategy:
      1. Find ALL occurrences of the topic name in the full text.
      2. Score each occurrence by surrounding context richness (longer unique context = better).
      3. For the best match, scan backward to find the nearest section heading.
      4. Extract from heading start to +6000 chars (section-aware window).
      5. If no match found, mark as NOT_INDEXED.
    """
    print(f"\n[READING] Processing: {Path(pdf_path).name}", flush=True)
    pages     = extract_full_text(pdf_path)
    full_text = "\n".join(text for _, text in pages)

    # Build a page-start-index map for page range detection
    page_start_indices = []
    running = 0
    for _, text in pages:
        page_start_indices.append(running)
        running += len(text) + 1  # +1 for the newline

    chunks = []
    for topic in topics:
        topic_name = topic["topic_name"]
        subject    = topic["subject"]

        # Build search candidates: full name first, then longest single words
        candidates = [topic_name] + sorted(
            [w for w in topic_name.split() if len(w) >= 5],
            key=len, reverse=True
        )

        # Collect ALL match positions across all candidates
        all_matches: list[tuple[int, int]] = []  # (idx, score)
        for candidate in candidates:
            start = 0
            while True:
                idx = full_text.lower().find(candidate.lower(), start)
                if idx == -1:
                    break
                all_matches.append((idx, len(candidate)))
                start = idx + 1

        if not all_matches:
            chunks.append({
                "topic_name": topic_name,
                "subject":    subject,
                "source_pdf": Path(pdf_path).name,
                "page_from":  None,
                "page_to":    None,
                "text":       None,   # NOT_INDEXED
            })
            continue

        # Score each match: favour longer candidate matches and penalise duplicates
        # Pick the best-scoring unique match position
        best_idx   = max(all_matches, key=lambda x: x[1])[0]

        # Scan backward for the section heading
        section_start = find_section_start(full_text, best_idx)
        end           = min(len(full_text), section_start + 6000)
        chunk_text    = full_text[section_start:end].strip()

        # Determine page range
        page_from = 1
        page_to   = len(pages)
        for p_idx, p_start in enumerate(page_start_indices):
            if p_start <= section_start:
                page_from = pages[p_idx][0]
            if p_start <= end:
                page_to = pages[p_idx][0]

        chunks.append({
            "topic_name": topic_name,
            "subject":    subject,
            "source_pdf": Path(pdf_path).name,
            "page_from":  page_from,
            "page_to":    page_to,
            "text":       chunk_text,
        })

    indexed     = [c for c in chunks if c["text"]]
    not_indexed = [c for c in chunks if not c["text"]]
    print(f"   [OK] Indexed:      {len(indexed)} topics", flush=True)
    print(f"   [!] NOT_INDEXED:  {len(not_indexed)} topics", flush=True)
    return chunks

# ─── EMBEDDING ────────────────────────────────────────────────────────────────

def embed_text(text: str, attempt: int = 0) -> list[float]:
    """Embed a string using gemini-embedding-001 with retry on rate limits."""
    import time
    try:
        result = _genai_client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=text,
        )
        time.sleep(1.2)  # Stay under 60 req/min free tier limit
        return result.embeddings[0].values
    except Exception as e:
        err = str(e).lower()
        if ("429" in err or "quota" in err or "resource_exhausted" in err) and attempt < 5:
            wait = (2 ** attempt) * 10  # 10s, 20s, 40s, 80s, 160s
            print(f"[!] Rate limit hit. Waiting {wait}s before retry {attempt+1}/5...", flush=True)
            time.sleep(wait)
            return embed_text(text, attempt + 1)
        raise

# ─── QDRANT UPLOAD ────────────────────────────────────────────────────────────

def get_qdrant_client() -> QdrantClient:
    return QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY)

def ensure_collection(client: QdrantClient):
    """Create the collection if it doesn't exist."""
    existing = [c.name for c in client.get_collections().collections]
    if COLLECTION_NAME in existing:
        coll_info = client.get_collection(COLLECTION_NAME)
        if coll_info.config.params.vectors.size != EMBEDDING_DIM:
            print(f"⚠️  Collection '{COLLECTION_NAME}' has wrong dimension. Recreating...")
            client.delete_collection(COLLECTION_NAME)
            existing.remove(COLLECTION_NAME)

    if COLLECTION_NAME not in existing:
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=VectorParams(size=EMBEDDING_DIM, distance=Distance.COSINE)
        )
        print(f"[OK] Created Qdrant collection: '{COLLECTION_NAME}'", flush=True)
    else:
        print(f"[OK] Collection '{COLLECTION_NAME}' already exists.", flush=True)

def upload_to_qdrant(client: QdrantClient, chunks: list[dict]):
    """Embed and upsert chunks into Qdrant one at a time (avoids timeout on free tier)."""
    import time
    indexed = [c for c in chunks if c["text"]]
    print(f"\n[UP] Uploading {len(indexed)} chunks to Qdrant (one at a time)...", flush=True)

    success = 0
    failed  = 0
    for i, chunk in enumerate(indexed):
        print(f"   [{i+1}/{len(indexed)}] Embedding + uploading: {chunk['topic_name'][:45]}...", flush=True)
        try:
            vector = embed_text(chunk["text"])
            point  = PointStruct(
                id=str(uuid.uuid4()),
                vector=vector,
                payload={
                    "topic_name": chunk["topic_name"],
                    "subject":    chunk["subject"],
                    "source_pdf": chunk["source_pdf"],
                    "page_from":  chunk["page_from"],
                    "page_to":    chunk["page_to"],
                    "text":       chunk["text"][:5000],  # Store up to 5000 chars
                }
            )
            # Retry upsert up to 3 times on timeout
            for attempt in range(3):
                try:
                    client.upsert(collection_name=COLLECTION_NAME, points=[point])
                    break
                except Exception as ue:
                    if attempt < 2:
                        print(f"      [WAIT] Upload timeout, retrying ({attempt+1}/3)...", flush=True)
                        time.sleep(5)
                    else:
                        raise ue
            success += 1
        except Exception as e:
            print(f"      [ERR] Failed to upload '{chunk['topic_name']}': {e}", flush=True)
            failed += 1

    print(f"\n[OK] Upload complete: {success} succeeded, {failed} failed.", flush=True)

# ─── REPORT ───────────────────────────────────────────────────────────────────

def report_missing(all_chunks: list[dict]):
    """Print topics that could not be matched to any PDF section."""
    not_indexed = [c for c in all_chunks if not c["text"]]
    if not not_indexed:
        print("\n[OK] All topics successfully indexed!", flush=True)
        return
    print(f"\n[!] {len(not_indexed)} topics NOT found in any PDF:", flush=True)
    for c in not_indexed:
        print(f"   - [{c['subject']}] {c['topic_name']}", flush=True)
    print("\nTip: Add these topics manually or check PDF section headings.", flush=True)

# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Build PDF knowledge base and upload to Qdrant.")
    parser.add_argument("--pdf", action="append", required=True, help="Path to PDF file(s).")
    args = parser.parse_args()

    # 1. Load topics
    topics = load_topics_from_sheet()
    if not topics:
        print("[ERR] No active topics found in sheet. Exiting.", flush=True)
        return

    # 2. Chunk all PDFs
    all_chunks = []
    for pdf_path in args.pdf:
        if not os.path.exists(pdf_path):
            print(f"[ERR] File not found: {pdf_path}", flush=True)
            continue
        all_chunks.extend(chunk_pdf_by_topics(pdf_path, topics))

    # Deduplicate: if two PDFs indexed the same topic, keep the one with more text
    seen = {}
    for c in all_chunks:
        key = c["topic_name"]
        if key not in seen or (c["text"] and len(c["text"]) > len(seen[key].get("text") or "")):
            seen[key] = c
    final_chunks = list(seen.values())

    # 3. Upload to Qdrant
    client = get_qdrant_client()
    ensure_collection(client)
    upload_to_qdrant(client, final_chunks)

    # 4. Report
    report_missing(final_chunks)

if __name__ == "__main__":
    main()
