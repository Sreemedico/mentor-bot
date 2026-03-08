"""
Script to bulk-add ENT topics from the textbook to the LearningMentorDB Topics sheet.
Run once: python add_ent_topics.py
"""

import gspread
from oauth2client.service_account import ServiceAccountCredentials
from dotenv import load_dotenv
import os

load_dotenv()

scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive",
]
creds = ServiceAccountCredentials.from_json_keyfile_name("credentials.json", scope)
client = gspread.authorize(creds)
topics_sheet = client.open("LearningMentorDB").worksheet("Topics")

# ── Read existing topics to avoid duplicates ──────────────────────────────────
existing = topics_sheet.get_all_records()
existing_names = {str(r.get("TopicName", "")).strip().lower() for r in existing}

# Read header to know column order
header = topics_sheet.row_values(1)
print("Sheet columns:", header)

# ── All ENT topics from the textbook (Scott-Brown / Dhingra style) ────────────
ENT_TOPICS = [
    # SECTION I - DISEASES OF EAR
    ("Anatomy of Ear", "ENT"),
    ("Peripheral Receptors and Physiology of Auditory and Vestibular Systems", "ENT"),
    ("Audiology and Acoustics", "ENT"),
    ("Assessment of Hearing and Tuning Fork Tests", "ENT"),
    ("Hearing Loss - Types", "ENT"),
    ("Assessment of Vestibular Functions", "ENT"),
    ("Disorders of Vestibular System", "ENT"),
    ("Diseases of External Ear and Ear Irrigation", "ENT"),
    ("Eustachian Tube and Its Disorders", "ENT"),
    ("Disorders of Middle Ear and Myringotomy", "ENT"),
    ("Cholesteatoma and Chronic Otitis Media", "ENT"),
    ("Complications of Suppurative Otitis Media", "ENT"),
    ("Otosclerosis and Stapes Surgery", "ENT"),
    ("Facial Nerve and Bell's Palsy", "ENT"),
    ("Meniere's Disease", "ENT"),
    ("Tumours of External Ear", "ENT"),
    ("Tumours of Middle Ear and Mastoid", "ENT"),
    ("Acoustic Neuroma", "ENT"),
    ("The Deaf Child", "ENT"),
    ("Rehabilitation of Hearing Impaired and Hearing Aids", "ENT"),
    ("Otalgia (Earache)", "ENT"),
    ("Tinnitus", "ENT"),

    # SECTION II - DISEASES OF NOSE AND PARANASAL SINUSES
    ("Anatomy of Nose", "ENT"),
    ("Physiology of Nose", "ENT"),
    ("Diseases of External Nose and Nasal Vestibule", "ENT"),
    ("Nasal Septum and Its Diseases", "ENT"),
    ("Acute and Chronic Rhinitis", "ENT"),
    ("Granulomatous Diseases of Nose I and II", "ENT"),
    ("Miscellaneous Disorders of Nasal Cavity", "ENT"),
    ("Allergic Rhinitis", "ENT"),
    ("Vasomotor and Other Forms of Nonallergic Rhinitis", "ENT"),
    ("Nasal Polyps and Posterior Rhinoscopy", "ENT"),
    ("Epistaxis and External/Internal Carotid Artery", "ENT"),
    ("Trauma to the Face", "ENT"),
    ("Anatomy and Physiology of Paranasal Sinuses", "ENT"),
    ("Acute Rhinosinusitis", "ENT"),
    ("Chronic Rhinosinusitis", "ENT"),
    ("Complications of Sinusitis", "ENT"),
    ("Benign and Malignant Neoplasms of Nasal Cavity", "ENT"),
    ("Neoplasms of Paranasal Sinuses", "ENT"),
    ("Proptosis", "ENT"),

    # SECTION III - DISEASES OF ORAL CAVITY AND SALIVARY GLANDS
    ("Anatomy of Oral Cavity", "ENT"),
    ("Common Disorders of Oral Cavity", "ENT"),
    ("Tumours of Oral Cavity", "ENT"),
    ("Non-neoplastic Disorders of Salivary Glands", "ENT"),
    ("Neoplasms of Salivary Glands", "ENT"),

    # SECTION IV - DISEASES OF PHARYNX
    ("Anatomy and Physiology of Pharynx", "ENT"),
    ("Adenoids and Other Inflammations of Nasopharynx", "ENT"),
    ("Tumours of Nasopharynx and Nasopharyngeal Fibroma", "ENT"),
    ("Acute and Chronic Pharyngitis", "ENT"),
    ("Chronic Tonsillitis", "ENT"),
    ("Head and Neck Space Infections", "ENT"),
    ("Tumours of Oropharynx", "ENT"),
    ("Tumours of Hypopharynx and Pharyngeal Pouch", "ENT"),
    ("Snoring and Sleep Apnoea", "ENT"),

    # SECTION V - DISEASES OF LARYNX AND TRACHEA
    ("Anatomy and Physiology of Larynx", "ENT"),
    ("Laryngotracheal Trauma", "ENT"),
    ("Acute and Chronic Inflammations of Larynx", "ENT"),
    ("Congenital Lesions of Larynx and Stridor", "ENT"),
    ("Laryngeal Paralysis", "ENT"),
    ("Benign Tumours of Larynx", "ENT"),
    ("Cancer Larynx and Treatment", "ENT"),
    ("Voice and Speech Disorders", "ENT"),
    ("Tracheostomy and Airway Management", "ENT"),
    ("Foreign Bodies of Air Passages", "ENT"),

    # SECTION VI - THYROID GLAND
    ("Thyroid Gland and Its Disorders", "ENT"),
    ("Physiology of Thyroid Gland", "ENT"),

    # SECTION VII - DISEASES OF OESOPHAGUS
    ("Anatomy and Physiology of Oesophagus", "ENT"),
    ("Disorders of Oesophagus", "ENT"),
    ("Dysphagia", "ENT"),
    ("Foreign Bodies of Food Passage", "ENT"),

    # SECTION VIII - RECENT ADVANCES
    ("Laser Surgery in ENT", "ENT"),
    ("Radiofrequency Surgery, Hyperbaric Oxygen Therapy and Coblation", "ENT"),
    ("Cryosurgery in ENT", "ENT"),
    ("Radiotherapy in Head and Neck Cancers", "ENT"),
    ("Chemotherapy for Head and Neck Cancer", "ENT"),
    ("HIV Infection/AIDS and ENT Manifestations", "ENT"),

    # SECTION IX - CLINICAL METHODS IN ENT
    ("Clinical Methods in ENT", "ENT"),
    ("Neck Masses", "ENT"),

    # SECTION X - OPERATIVE SURGERY
    ("Myringotomy (Syn. Tympanostomy)", "ENT"),
    ("Ear Surgery and Approaches", "ENT"),
    ("Cortical Mastoidectomy", "ENT"),
    ("Radical Mastoidectomy", "ENT"),
    ("Modified Radical Mastoidectomy", "ENT"),
    ("Myringoplasty", "ENT"),
    ("Proof Puncture (Syn. Antral Lavage)", "ENT"),
    ("Intranasal Inferior Meatal Antrostomy", "ENT"),
    ("Caldwell-Luc (Anterior Antrostomy) Operation", "ENT"),
    ("Submucous Resection of Nasal Septum (SMR Operation)", "ENT"),
    ("Septoplasty", "ENT"),
    ("Diagnostic Nasal Endoscopy", "ENT"),
    ("Endoscopic Sinus Surgery (FESS)", "ENT"),
    ("Direct Laryngoscopy", "ENT"),
    ("Bronchoscopy", "ENT"),
    ("Oesophagoscopy", "ENT"),
    ("Tonsillectomy", "ENT"),
    ("Adenoidectomy", "ENT"),
    ("Some Imaging Techniques in ENT", "ENT"),
]

# ── Build rows to insert (skip duplicates) ────────────────────────────────────
rows_to_add = []
for topic_name, subject in ENT_TOPICS:
    if topic_name.strip().lower() not in existing_names:
        # Columns: ID (auto), TopicName, Subject, Active, Difficulty, Notes, LastAssigned
        # Match whatever your sheet's actual header is
        rows_to_add.append([topic_name, subject, "Yes", "", "", ""])
    else:
        print(f"  SKIP (already exists): {topic_name}")

print(f"\n✅ Adding {len(rows_to_add)} new ENT topics...")

# Batch append (much faster than one row at a time)
if rows_to_add:
    topics_sheet.append_rows(rows_to_add, value_input_option="USER_ENTERED")

print(f"✅ Done! {len(rows_to_add)} topics added to the Topics sheet.")
print(f"   {len(ENT_TOPICS) - len(rows_to_add)} were already present and skipped.")
