"""
Fix script: Update Subject column for ENT topics to match book sections.
Sections: Ear, Nose, Oral Cavity, Pharynx, Larynx, Thyroid, Oesophagus,
          ENT Recent Advances, ENT Clinical Methods, ENT Operative Surgery
Run: python fix_ent_subjects.py
"""

import gspread
from oauth2client.service_account import ServiceAccountCredentials
from dotenv import load_dotenv

load_dotenv()

scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
creds = ServiceAccountCredentials.from_json_keyfile_name("credentials.json", scope)
client = gspread.authorize(creds)
sh = client.open("LearningMentorDB").worksheet("Topics")

# ── Correct subject per topic ──────────────────────────────────────────────────
TOPIC_TO_SUBJECT = {
    # SECTION I – DISEASES OF EAR
    "Anatomy of Ear": "Ear",
    "Peripheral Receptors and Physiology of Auditory and Vestibular Systems": "Ear",
    "Audiology and Acoustics": "Ear",
    "Assessment of Hearing and Tuning Fork Tests": "Ear",
    "Hearing Loss - Types": "Ear",
    "Assessment of Vestibular Functions": "Ear",
    "Disorders of Vestibular System": "Ear",
    "Diseases of External Ear and Ear Irrigation": "Ear",
    "Eustachian Tube and Its Disorders": "Ear",
    "Disorders of Middle Ear and Myringotomy": "Ear",
    "Cholesteatoma and Chronic Otitis Media": "Ear",
    "Complications of Suppurative Otitis Media": "Ear",
    "Otosclerosis and Stapes Surgery": "Ear",
    "Facial Nerve and Bell's Palsy": "Ear",
    "Meniere's Disease": "Ear",
    "Tumours of External Ear": "Ear",
    "Tumours of Middle Ear and Mastoid": "Ear",
    "Acoustic Neuroma": "Ear",
    "The Deaf Child": "Ear",
    "Rehabilitation of Hearing Impaired and Hearing Aids": "Ear",
    "Otalgia (Earache)": "Ear",
    "Tinnitus": "Ear",

    # SECTION II – DISEASES OF NOSE AND PARANASAL SINUSES
    "Anatomy of Nose": "Nose",
    "Physiology of Nose": "Nose",
    "Diseases of External Nose and Nasal Vestibule": "Nose",
    "Nasal Septum and Its Diseases": "Nose",
    "Acute and Chronic Rhinitis": "Nose",
    "Granulomatous Diseases of Nose I and II": "Nose",
    "Miscellaneous Disorders of Nasal Cavity": "Nose",
    "Allergic Rhinitis": "Nose",
    "Vasomotor and Other Forms of Nonallergic Rhinitis": "Nose",
    "Nasal Polyps and Posterior Rhinoscopy": "Nose",
    "Epistaxis and External/Internal Carotid Artery": "Nose",
    "Trauma to the Face": "Nose",
    "Anatomy and Physiology of Paranasal Sinuses": "Nose",
    "Acute Rhinosinusitis": "Nose",
    "Chronic Rhinosinusitis": "Nose",
    "Complications of Sinusitis": "Nose",
    "Benign and Malignant Neoplasms of Nasal Cavity": "Nose",
    "Neoplasms of Paranasal Sinuses": "Nose",
    "Proptosis": "Nose",

    # SECTION III – DISEASES OF ORAL CAVITY AND SALIVARY GLANDS
    "Anatomy of Oral Cavity": "Oral Cavity",
    "Common Disorders of Oral Cavity": "Oral Cavity",
    "Tumours of Oral Cavity": "Oral Cavity",
    "Non-neoplastic Disorders of Salivary Glands": "Oral Cavity",
    "Neoplasms of Salivary Glands": "Oral Cavity",

    # SECTION IV – DISEASES OF PHARYNX
    "Anatomy and Physiology of Pharynx": "Pharynx",
    "Adenoids and Other Inflammations of Nasopharynx": "Pharynx",
    "Tumours of Nasopharynx and Nasopharyngeal Fibroma": "Pharynx",
    "Acute and Chronic Pharyngitis": "Pharynx",
    "Chronic Tonsillitis": "Pharynx",
    "Head and Neck Space Infections": "Pharynx",
    "Tumours of Oropharynx": "Pharynx",
    "Tumours of Hypopharynx and Pharyngeal Pouch": "Pharynx",
    "Snoring and Sleep Apnoea": "Pharynx",

    # SECTION V – DISEASES OF LARYNX AND TRACHEA
    "Anatomy and Physiology of Larynx": "Larynx",
    "Laryngotracheal Trauma": "Larynx",
    "Acute and Chronic Inflammations of Larynx": "Larynx",
    "Congenital Lesions of Larynx and Stridor": "Larynx",
    "Laryngeal Paralysis": "Larynx",
    "Benign Tumours of Larynx": "Larynx",
    "Cancer Larynx and Treatment": "Larynx",
    "Voice and Speech Disorders": "Larynx",
    "Tracheostomy and Airway Management": "Larynx",
    "Foreign Bodies of Air Passages": "Larynx",

    # SECTION VI – THYROID GLAND
    "Thyroid Gland and Its Disorders": "Thyroid",
    "Physiology of Thyroid Gland": "Thyroid",

    # SECTION VII – DISEASES OF OESOPHAGUS
    "Anatomy and Physiology of Oesophagus": "Oesophagus",
    "Disorders of Oesophagus": "Oesophagus",
    "Dysphagia": "Oesophagus",
    "Foreign Bodies of Food Passage": "Oesophagus",

    # SECTION VIII – RECENT ADVANCES
    "Laser Surgery in ENT": "ENT Recent Advances",
    "Radiofrequency Surgery, Hyperbaric Oxygen Therapy and Coblation": "ENT Recent Advances",
    "Cryosurgery in ENT": "ENT Recent Advances",
    "Radiotherapy in Head and Neck Cancers": "ENT Recent Advances",
    "Chemotherapy for Head and Neck Cancer": "ENT Recent Advances",
    "HIV Infection/AIDS and ENT Manifestations": "ENT Recent Advances",

    # SECTION IX – CLINICAL METHODS
    "Clinical Methods in ENT": "ENT Clinical Methods",
    "Neck Masses": "ENT Clinical Methods",

    # SECTION X – OPERATIVE SURGERY
    "Myringotomy (Syn. Tympanostomy)": "ENT Operative Surgery",
    "Ear Surgery and Approaches": "ENT Operative Surgery",
    "Cortical Mastoidectomy": "ENT Operative Surgery",
    "Radical Mastoidectomy": "ENT Operative Surgery",
    "Modified Radical Mastoidectomy": "ENT Operative Surgery",
    "Myringoplasty": "ENT Operative Surgery",
    "Proof Puncture (Syn. Antral Lavage)": "ENT Operative Surgery",
    "Intranasal Inferior Meatal Antrostomy": "ENT Operative Surgery",
    "Caldwell-Luc (Anterior Antrostomy) Operation": "ENT Operative Surgery",
    "Submucous Resection of Nasal Septum (SMR Operation)": "ENT Operative Surgery",
    "Septoplasty": "ENT Operative Surgery",
    "Diagnostic Nasal Endoscopy": "ENT Operative Surgery",
    "Endoscopic Sinus Surgery (FESS)": "ENT Operative Surgery",
    "Direct Laryngoscopy": "ENT Operative Surgery",
    "Bronchoscopy": "ENT Operative Surgery",
    "Oesophagoscopy": "ENT Operative Surgery",
    "Tonsillectomy": "ENT Operative Surgery",
    "Adenoidectomy": "ENT Operative Surgery",
    "Some Imaging Techniques in ENT": "ENT Operative Surgery",
}

# ── Update rows ──────────────────────────────────────────────────────────────
rows = sh.get_all_values()
header = rows[0]  # ['Subject', 'TopicName', ...]
print("Header:", header)

batch = []
updated = 0
skipped = 0

for i, row in enumerate(rows[1:], start=2):
    topic_name = row[1].strip()   # col B = TopicName
    if topic_name in TOPIC_TO_SUBJECT:
        new_subject = TOPIC_TO_SUBJECT[topic_name]
        if row[0] != new_subject:
            batch.append({"range": f"A{i}", "values": [[new_subject]]})
            updated += 1
        else:
            skipped += 1

print(f"Rows to update: {updated}  |  Already correct: {skipped}")

if batch:
    sh.batch_update(batch)
    print("✅ Done! Subject column updated.")
else:
    print("Nothing to update.")

# ── Summary ──────────────────────────────────────────────────────────────────
print("\n── Final subject counts ──")
all_rows = sh.get_all_values()[1:]
from collections import Counter
counts = Counter(r[0] for r in all_rows if r[0])
for subj, count in sorted(counts.items()):
    print(f"  {subj}: {count} topics")
