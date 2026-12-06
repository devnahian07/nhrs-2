"""Deterministic clinical symptom-to-specialty triage engine.

The patient describes their illness in free text. The engine normalises the text, matches
weighted clinical keywords and phrases (whole words only, longest phrase first so that
"stomach pain" is not double-counted as "stomach"), ranks the medical specialties and, for
patients under 18, always surfaces a Pediatrician first. It then lists approved doctors of the
suggested specialties together with their BMDC registration number and full daily chamber
schedule (center name, type, address, phone, day and hours) so the patient knows exactly where
and when to go.

The engine is deliberately rule-based (no machine learning): the same input always yields the
same suggestions, which makes it auditable and explainable during clinical review.
"""

import re
from typing import Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session, joinedload, selectinload

from shared.models import DoctorChamber, MedicalCenter, Staff, weekday_sort_key

SPECIALTIES: Tuple[str, ...] = (
    "Cardiologist",
    "Pulmonologist",
    "Neurologist",
    "Gastroenterologist",
    "Dermatologist",
    "Orthopedic Surgeon",
    "ENT Specialist",
    "Pediatrician",
    "General Physician",
)

SPECIALTY_FOCUS: Dict[str, str] = {
    "Cardiologist": "the heart and blood vessels",
    "Pulmonologist": "the lungs and breathing",
    "Neurologist": "the brain, spinal cord and nerves",
    "Gastroenterologist": "the stomach, intestines and liver",
    "Dermatologist": "the skin, hair and nails",
    "Orthopedic Surgeon": "bones, joints, muscles and the spine",
    "ENT Specialist": "the ear, nose and throat",
    "Pediatrician": "the health of children and adolescents under 18",
    "General Physician": "general adult medicine and first-line assessment",
}

# Weighted vocabulary: 3 = strong indicator, 2 = moderate indicator, 1 = weak indicator.
SPECIALTY_KEYWORDS: Dict[str, Dict[str, int]] = {
    "Cardiologist": {
        "chest pain": 3, "chest tightness": 3, "chest pressure": 3, "chest discomfort": 3,
        "palpitation": 3, "palpitations": 3, "heart attack": 3, "irregular heartbeat": 3,
        "irregular heart beat": 3, "racing heart": 3, "heart racing": 3, "angina": 3, "heart pain": 3,
        "high blood pressure": 2, "hypertension": 2, "low blood pressure": 2, "fainting": 2, "syncope": 2,
        "swollen ankles": 2, "ankle swelling": 2, "leg swelling": 2, "breathless on exertion": 2,
        "shortness of breath on exertion": 2, "heart": 2, "cholesterol": 2, "tachycardia": 2,
        "bradycardia": 2, "fast heartbeat": 2, "slow heartbeat": 2, "cold sweat": 1, "sweating": 1,
    },
    "Pulmonologist": {
        "coughing blood": 3, "cough with blood": 3, "blood in sputum": 3, "wheezing": 3, "wheeze": 3,
        "asthma": 3, "shortness of breath": 3, "difficulty breathing": 3, "breathlessness": 3,
        "breathing problem": 3, "breathing difficulty": 3, "tuberculosis": 3, "copd": 3, "pneumonia": 3,
        "cough": 2, "chronic cough": 2, "persistent cough": 2, "dry cough": 2, "wet cough": 2,
        "phlegm": 2, "sputum": 2, "mucus": 2, "chest congestion": 2, "bronchitis": 2, "lung": 2,
        "lungs": 2, "tb": 2, "sleep apnea": 2, "snoring": 1,
    },
    "Neurologist": {
        "seizure": 3, "seizures": 3, "fits": 3, "epilepsy": 3, "stroke": 3, "paralysis": 3,
        "slurred speech": 3, "numbness": 3, "migraine": 3, "memory loss": 3, "one sided weakness": 3,
        "facial droop": 3, "tremor": 3, "tremors": 3, "loss of consciousness": 3,
        "headache": 2, "headaches": 2, "severe headache": 2, "dizziness": 2, "dizzy": 2, "vertigo": 2,
        "tingling": 2, "pins and needles": 2, "confusion": 2, "blackout": 2, "blackouts": 2,
        "nerve pain": 2, "neck stiffness": 2, "double vision": 2, "blurred vision": 2,
        "balance problem": 2, "fainting": 1,
    },
    "Gastroenterologist": {
        "blood in stool": 3, "black stool": 3, "vomiting blood": 3, "jaundice": 3, "yellow eyes": 3,
        "abdominal pain": 3, "stomach pain": 3, "stomach ache": 3, "stomachache": 3, "belly pain": 3,
        "heartburn": 3, "acid reflux": 3, "ulcer": 3, "gastritis": 3,
        "nausea": 2, "vomiting": 2, "diarrhea": 2, "diarrhoea": 2, "loose motion": 2, "loose motions": 2,
        "constipation": 2, "acidity": 2, "gastric": 2, "indigestion": 2, "bloating": 2, "gas": 2,
        "loss of appetite": 2, "liver": 2, "abdomen": 2, "stomach": 2, "difficulty swallowing": 1,
    },
    "Dermatologist": {
        "rash": 3, "rashes": 3, "skin rash": 3, "eczema": 3, "psoriasis": 3, "hives": 3, "acne": 3,
        "skin infection": 3, "skin allergy": 3, "ringworm": 3, "fungal infection": 3, "itchy skin": 3,
        "itching": 2, "itchy": 2, "itch": 2, "pimples": 2, "skin": 2, "hair loss": 2, "dandruff": 2,
        "blisters": 2, "mole": 2, "pigmentation": 2, "dark spots": 2, "dry skin": 2, "scaly": 2,
        "boils": 2, "warts": 2, "nail infection": 2,
    },
    "Orthopedic Surgeon": {
        "fracture": 3, "broken bone": 3, "joint pain": 3, "knee pain": 3, "back pain": 3,
        "lower back pain": 3, "sprain": 3, "dislocation": 3, "arthritis": 3, "slipped disc": 3,
        "hip pain": 3, "shoulder pain": 3, "bone pain": 3,
        "neck pain": 2, "joint swelling": 2, "swollen joint": 2, "swollen joints": 2, "stiff joints": 2,
        "joint stiffness": 2, "sports injury": 2, "ligament": 2, "muscle pain": 2, "spine": 2,
        "sciatica": 2, "ankle pain": 2, "wrist pain": 2, "elbow pain": 2, "limping": 2, "injury": 1,
        "fall": 1,
    },
    "ENT Specialist": {
        "ear pain": 3, "earache": 3, "ear infection": 3, "hearing loss": 3, "tinnitus": 3,
        "ringing in ears": 3, "ringing in ear": 3, "sore throat": 3, "tonsillitis": 3, "tonsils": 3,
        "sinusitis": 3, "nosebleed": 3, "nose bleed": 3, "blocked nose": 3, "nasal congestion": 3,
        "throat pain": 2, "throat infection": 2, "sinus": 2, "runny nose": 2, "sneezing": 2,
        "hoarseness": 2, "hoarse voice": 2, "loss of voice": 2, "difficulty swallowing": 2,
        "ear discharge": 2, "stuffy nose": 2, "postnasal drip": 2, "snoring": 1,
    },
    "Pediatrician": {
        "child": 3, "baby": 3, "infant": 3, "toddler": 3, "newborn": 3, "kid": 3, "my son": 3,
        "my daughter": 3, "children": 2, "kids": 2, "vaccination": 2, "vaccine": 2, "teething": 2,
        "growth": 2, "bedwetting": 2, "measles": 2, "chickenpox": 2,
    },
    "General Physician": {
        "fever": 3, "high temperature": 3, "flu": 3, "influenza": 3, "dengue": 3, "typhoid": 3,
        "malaria": 3, "diabetes": 3, "high sugar": 3, "blood sugar": 3,
        "cold": 2, "common cold": 2, "fatigue": 2, "tiredness": 2, "tired": 2, "weakness": 2,
        "body ache": 2, "body pain": 2, "chills": 2, "weight loss": 2, "general checkup": 2,
        "check up": 2, "checkup": 2, "thirst": 2, "frequent urination": 2, "dehydration": 2,
        "anemia": 2, "anaemia": 2, "infection": 2,
    },
}

MAX_SUGGESTIONS = 3
PEDIATRIC_AGE_LIMIT = 18

# --------------------------------------------------------------------------- emergency red flags
#
# Symptoms that can mean a life-threatening condition (heart attack, stroke, severe breathing
# trouble, major bleeding, poisoning, ...). They do not change the specialty ranking; they add an
# emergency warning telling the patient not to wait for an appointment. Matching uses the same
# normalisation and whole-word rule as the triage; a term directly preceded by "no", "not",
# "without" or "denies" (e.g. "no chest pain") is ignored.

EMERGENCY_NUMBER = "999"  # Bangladesh National Emergency Service

RED_FLAG_TERMS: Tuple[str, ...] = (
    # heart
    "chest pain", "chest tightness", "chest pressure", "heart attack",
    # breathing
    "difficulty breathing", "breathing difficulty", "shortness of breath", "cannot breathe",
    "can't breathe", "unable to breathe", "struggling to breathe", "choking",
    # bleeding
    "coughing blood", "cough with blood", "vomiting blood", "blood in vomit", "black stool",
    "severe bleeding", "heavy bleeding", "bleeding heavily",
    # brain and consciousness
    "stroke", "paralysis", "slurred speech", "facial droop", "one sided weakness", "sudden weakness",
    "seizure", "seizures", "convulsion", "convulsions", "loss of consciousness", "unconscious",
    "fainted", "fainting", "passed out", "collapsed", "severe headache", "worst headache",
    # allergy, poisoning, injury, self-harm
    "anaphylaxis", "swollen tongue", "throat swelling", "poisoning", "poisoned", "overdose",
    "snake bite", "snakebite", "electric shock", "severe burn", "suicidal", "suicide",
    "kill myself", "self harm",
)

# Phrases that contain a red-flag term but describe a non-urgent pattern.
_NOT_RED_FLAG: Tuple[str, ...] = ("shortness of breath on exertion",)

# (display term, normalised term, pattern). The text is normalised before matching, so an
# apostrophe in a display term ("can't") is matched as a space.
_RED_FLAG_PATTERNS: List[Tuple[str, str, "re.Pattern[str]"]] = [
    (term, term.replace("'", " "), re.compile(r"\b" + re.escape(term.replace("'", " ")) + r"\b"))
    for term in sorted(RED_FLAG_TERMS, key=lambda term: (-len(term), term))
]
_NEGATED_TERM = r"\b(?:no|not|without|denies)\s+{term}\b"


def detect_red_flags(symptoms_text: Optional[str]) -> List[str]:
    """Emergency red-flag terms found in a symptom description, in RED_FLAG_TERMS order."""
    working = f" {normalize_symptoms(symptoms_text)} "
    for phrase in _NOT_RED_FLAG:
        working = working.replace(f" {phrase} ", " ")
    found = set()
    for term, normalized_term, pattern in _RED_FLAG_PATTERNS:
        negated = re.compile(_NEGATED_TERM.format(term=re.escape(normalized_term)))
        working = negated.sub(lambda m: " " * len(m.group(0)), working)
        if pattern.search(working):
            found.add(term)
            # Blank out the phrase so shorter terms inside it are not reported twice.
            working = pattern.sub(lambda m: " " * len(m.group(0)), working)
    return [term for term in RED_FLAG_TERMS if term in found]


def emergency_advice(red_flags: Sequence[str]) -> Optional[str]:
    """The warning shown to the patient when red flags were found, else None."""
    if not red_flags:
        return None
    return (
        f"Some of your symptoms ({', '.join(red_flags)}) can be signs of a medical emergency. "
        f"Call {EMERGENCY_NUMBER} or go to the nearest hospital emergency department now. "
        "Do not wait for an appointment."
    )

# Pre-compiled whole-word patterns, longest phrase first within each specialty.
_COMPILED: Dict[str, List[Tuple[str, int, "re.Pattern[str]"]]] = {
    specialty: [
        (term, weight, re.compile(r"\b" + re.escape(term) + r"\b"))
        for term, weight in sorted(terms.items(), key=lambda item: (-len(item[0]), item[0]))
    ]
    for specialty, terms in SPECIALTY_KEYWORDS.items()
}


def normalize_symptoms(symptoms_text: Optional[str]) -> str:
    """Lower-case, replace punctuation with spaces and collapse whitespace."""
    lowered = (symptoms_text or "").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", lowered)).strip()


def _match_specialty(normalized_text: str, specialty: str) -> Tuple[int, List[str]]:
    working = f" {normalized_text} "
    score = 0
    matched: List[str] = []
    for term, weight, pattern in _COMPILED[specialty]:
        if pattern.search(working):
            score += weight
            matched.append(term)
            # Blank out the phrase so shorter terms inside it are not counted twice.
            working = pattern.sub(lambda m: " " * len(m.group(0)), working)
    return score, matched


def _reason(specialty: str, matched: Sequence[str]) -> str:
    focus = SPECIALTY_FOCUS.get(specialty, "this area of medicine")
    if matched:
        return f"Your symptoms ({', '.join(matched)}) are commonly assessed by a {specialty}, who specialises in {focus}."
    return f"A {specialty} specialises in {focus}."


def analyze_symptoms(symptoms_text: str, patient_age: Optional[int] = None) -> List[dict]:
    """Rank medical specialties for a free-text symptom description.

    Returns a list of {"specialty", "score", "matched_keywords", "reason"} ordered by relevance.
    With no recognised symptom a General Physician is suggested. When patient_age < 18 a
    Pediatrician is always included and placed first.
    """
    normalized = normalize_symptoms(symptoms_text)
    scored = []
    for specialty in SPECIALTIES:
        score, matched = _match_specialty(normalized, specialty)
        if score > 0:
            scored.append({"specialty": specialty, "score": score, "matched_keywords": matched})

    scored.sort(key=lambda entry: (-entry["score"], SPECIALTIES.index(entry["specialty"])))
    suggestions = [
        {**entry, "reason": _reason(entry["specialty"], entry["matched_keywords"])}
        for entry in scored[:MAX_SUGGESTIONS]
    ]

    if not suggestions:
        suggestions.append(
            {
                "specialty": "General Physician",
                "score": 0,
                "matched_keywords": [],
                "reason": (
                    "No specific symptom pattern was recognised, so a General Physician should assess you "
                    "first and refer you to a specialist if needed."
                ),
            }
        )

    if patient_age is not None and patient_age < PEDIATRIC_AGE_LIMIT:
        existing = next((entry for entry in scored if entry["specialty"] == "Pediatrician"), None)
        suggestions = [entry for entry in suggestions if entry["specialty"] != "Pediatrician"]
        top_score = max([entry["score"] for entry in suggestions] + [0])
        pediatric_keywords = existing["matched_keywords"] if existing else []
        suggestions.insert(
            0,
            {
                "specialty": "Pediatrician",
                "score": max(existing["score"] if existing else 0, top_score + 1),
                "matched_keywords": pediatric_keywords,
                "reason": (
                    f"The patient is {patient_age} years old (under {PEDIATRIC_AGE_LIMIT}); a Pediatrician "
                    f"specialises in {SPECIALTY_FOCUS['Pediatrician']} and should be consulted first."
                ),
            },
        )
    return suggestions


# --------------------------------------------------------------------------- doctor directory


def is_doctor_listable(doctor: Staff) -> bool:
    """Approved doctor whose primary center (if any) is also approved."""
    return (
        doctor.role == "doctor"
        and bool(doctor.is_approved)
        and (doctor.center is None or bool(doctor.center.is_approved))
    )


VISIT_CENTER_TYPES = ("medical_center", "diagnostic_center")


def _visitable(center: Optional[MedicalCenter]) -> bool:
    return center is not None and bool(center.is_approved) and center.center_type in VISIT_CENTER_TYPES


def doctor_visit_center(doctor: Optional[Staff]) -> Optional[MedicalCenter]:
    """Where a patient who booked ``doctor`` goes: the doctor's primary medical / diagnostic center,
    else the center of their first available chamber (Saturday -> Friday)."""
    if doctor is None:
        return None
    if _visitable(doctor.center):
        return doctor.center
    chambers = sorted(doctor.chambers, key=lambda c: (weekday_sort_key(c.day_of_week), c.start_time or ""))
    for chamber in chambers:
        if chamber.is_available and _visitable(chamber.center):
            return chamber.center
    return None


def chamber_public_dict(chamber: DoctorChamber) -> dict:
    center = chamber.center
    return {
        "id": chamber.id,
        "day_of_week": chamber.day_of_week,
        "start_time": chamber.start_time,
        "end_time": chamber.end_time,
        "room_or_floor": chamber.room_or_floor,
        "center_id": chamber.center_id,
        "center_name": center.name if center else None,
        "center_type": center.center_type if center else None,
        "center_address": center.address if center else None,
        "center_phone": center.phone if center else None,
    }


def doctor_public_dict(doctor: Staff) -> dict:
    """Public directory entry: identity, BMDC number, primary center and daily chamber schedule.

    Only available chambers at approved centers are listed, Saturday -> Friday.
    """
    center = doctor.center
    chambers = [
        chamber
        for chamber in doctor.chambers
        if chamber.is_available and chamber.center is not None and chamber.center.is_approved
    ]
    chambers.sort(key=lambda chamber: (weekday_sort_key(chamber.day_of_week), chamber.start_time))
    return {
        "id": doctor.id,
        "full_name": doctor.full_name,
        "specialty": doctor.specialty,
        "bmdc_number": doctor.bmdc_number,
        "qualification": doctor.qualification,
        "center_id": center.id if center else None,
        "center_name": center.name if center else None,
        "center_type": center.center_type if center else None,
        "center_address": center.address if center else None,
        "center_phone": center.phone if center else None,
        "chambers": [chamber_public_dict(chamber) for chamber in chambers],
    }


def _approved_doctors(db: Session) -> List[Staff]:
    doctors = (
        db.query(Staff)
        .options(
            joinedload(Staff.center),
            selectinload(Staff.chambers).joinedload(DoctorChamber.center),
        )
        .filter(Staff.role == "doctor", Staff.is_approved.is_(True))
        .order_by(Staff.full_name.asc())
        .all()
    )
    return [doctor for doctor in doctors if is_doctor_listable(doctor)]


def list_public_doctors(db: Session, specialty: Optional[str] = None) -> List[dict]:
    """All approved doctors (optionally of one specialty, case-insensitive) as public dicts."""
    wanted = (specialty or "").strip().lower()
    doctors = _approved_doctors(db)
    if wanted:
        doctors = [doctor for doctor in doctors if (doctor.specialty or "").strip().lower() == wanted]
    return [doctor_public_dict(doctor) for doctor in doctors]


def suggest_doctors(db: Session, symptoms_text: str, patient_age: Optional[int] = None) -> dict:
    """Triage the symptoms and list approved doctors of the suggested specialties.

    Returns {
        "symptoms": str,
        "patient_age": Optional[int],
        "suggested_specialties": [ {specialty, score, matched_keywords, reason}, ... ],
        "doctors": [ doctor_public_dict(...), ... ]   # ordered by specialty rank, then name
        "fallback_used": bool  # True when no doctor matched and all approved doctors are listed
        "emergency": bool,     # True when emergency red flags were found
        "red_flags": [str, ...],
        "emergency_message": Optional[str],
    }
    """
    suggestions = analyze_symptoms(symptoms_text, patient_age)
    red_flags = detect_red_flags(symptoms_text)
    rank = {entry["specialty"].lower(): position for position, entry in enumerate(suggestions)}
    approved = _approved_doctors(db)

    matching = [doctor for doctor in approved if (doctor.specialty or "").strip().lower() in rank]
    matching.sort(key=lambda doctor: (rank[(doctor.specialty or "").strip().lower()], doctor.full_name.lower()))

    fallback_used = False
    if not matching:
        fallback_used = True
        matching = sorted(
            approved,
            key=lambda doctor: (
                0 if (doctor.specialty or "").strip().lower() == "general physician" else 1,
                doctor.full_name.lower(),
            ),
        )

    return {
        "symptoms": (symptoms_text or "").strip(),
        "patient_age": patient_age,
        "suggested_specialties": suggestions,
        "doctors": [doctor_public_dict(doctor) for doctor in matching],
        "fallback_used": fallback_used,
        "emergency": bool(red_flags),
        "red_flags": red_flags,
        "emergency_message": emergency_advice(red_flags),
    }


def approved_centers(db: Session, center_type: Optional[str] = None) -> List[MedicalCenter]:
    """Approved facilities, optionally filtered by center_type, ordered by name."""
    query = db.query(MedicalCenter).filter(MedicalCenter.is_approved.is_(True))
    if center_type:
        query = query.filter(MedicalCenter.center_type == center_type)
    return query.order_by(MedicalCenter.name.asc()).all()
