"""Quick diagnostic: test Google Form creation."""
from form_builder import create_mcq_form

test_mcqs = [
    {
        "question": "What is the normal range of haemoglobin in adult males?",
        "options": ["A. 8–10 g/dL", "B. 12–14 g/dL", "C. 13.5–17.5 g/dL", "D. 18–20 g/dL"],
        "answer": "C. 13.5–17.5 g/dL",
        "ai_generated": False
    }
]

try:
    result = create_mcq_form(
        title="TEST FORM - Delete Me",
        topic_name="Haemoglobin",
        mcqs=test_mcqs
    )
    print("\n✅ Form created successfully!")
    print(f"   URL : {result['form_url']}")
    print(f"   ID  : {result['form_id']}")
except Exception as e:
    import traceback
    print(f"\n❌ Form creation FAILED:\n   {e}\n")
    traceback.print_exc()
