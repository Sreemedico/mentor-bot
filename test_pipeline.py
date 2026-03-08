import asyncio
from pdf_pipeline import generate_quiz
import sys
import json

# Windows Unicode
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

async def main():
    topic = "Epistaxis"
    print(f"\n{'='*60}")
    print(f"  Testing quiz generation for: {topic}")
    print(f"{'='*60}\n")

    try:
        quiz = await generate_quiz(topic)

        print(f"\n📊 Source:     {quiz.get('source', 'unknown').upper()}")
        print(f"🎯 Difficulty: {quiz.get('difficulty', '?')}")
        print(f"📅 Revision in: {quiz.get('suggested_revision_days', '?')} days")
        print(f"\n{'─'*60}")

        mcqs = quiz.get("mcqs", [])
        explanations = quiz.get("explanations", [])

        # Show only first 3 MCQs
        for i, (mcq, exp) in enumerate(zip(mcqs[:3], explanations[:3]), 1):
            print(f"\nQ{i}. {mcq['question']}")
            for opt in mcq['options']:
                marker = "✅" if opt.startswith(mcq['answer'][:2]) else "   "
                print(f"  {marker} {opt}")
            print(f"  💡 {exp}")
            print()

        print(f"{'='*60}")
        print(f"✅ Done! (Showed 3 of {len(mcqs)} questions)")

    except Exception as e:
        print(f"❌ Exception: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
