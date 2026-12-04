"""Shared core package for NHRS.

Contains the database engine and idempotent SQLite migration (database.py), the single ORM
schema (models.py), password/JWT/patient-registration helpers (auth_utils.py), the SHA-256
hash-linked ledger (blockchain.py), the dependency-free prescription PDF generator
(pdf_generator.py), the deterministic symptom triage engine (symptom_triage.py) and the
diagnostic report e-mail delivery service (email_utils.py).
"""
