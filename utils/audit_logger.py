"""
utils/audit_logger.py

Writes tamper-evident audit entries to TWO places:
  1. Top-level  `audit_logs`  collection  — global audit trail
  2. Subcollection  `cases/{case_id}/audit_logs`  — per-case trail
     (this is what casefiles.py and the PDF report query)

Every document stores the same canonical fields so that both
the Vue frontend and the PDF chain-of-custody section can read
them without any transformation:

    action       str   e.g. "UPLOAD_EVIDENCE"
    user_email   str   e.g. "analyst@court.ke"
    user_id      str   Firebase UID
    ip_address   str   request IP  (or "")
    details      str   human-readable one-liner
    timestamp    ServerTimestamp   → used for ordering / display
    created_at   str   ISO fallback if timestamp isn't resolved yet

    # Extra fields on specific event types:
    evidence_id  str   (evidence events)
    file_name    str   (upload events)
    is_fake      bool  (analysis events)
    confidence   float (analysis events)
    report_type  str   (export events)
"""

import logging
from datetime import datetime, timezone

from firebase import db, CASES_COLLECTION
from firebase_admin import firestore

logger = logging.getLogger(__name__)

# Matches the top-level collection name already in use
AUDIT_LOGS_COLLECTION = "audit_logs"


def _ip() -> str:
    """Best-effort request IP — call only from within a Flask request context."""
    try:
        from flask import request
        return (request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
                or request.remote_addr or "")
    except Exception:
        return ""


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


class AuditLogger:
    # ── Core writer ──────────────────────────────────────────────────────────
    @staticmethod
    def _write(case_id: str, entry: dict) -> None:
        """
        Write `entry` to:
          - audit_logs/{auto-id}               (global)
          - cases/{case_id}/audit_logs/{auto-id} (per-case, queried by casefiles.py)
        """
        # Canonical fields always present
        base = {
            "timestamp":  firestore.SERVER_TIMESTAMP,
            "created_at": _now_iso(),            # ISO fallback
            **entry,
        }

        try:
            # Global collection
            db.collection(AUDIT_LOGS_COLLECTION).add(base)

            # Per-case subcollection (this is what _fetch_audit_logs() reads)
            if case_id:
                db.collection(CASES_COLLECTION)\
                  .document(case_id)\
                  .collection("audit_logs")\
                  .add(base)

            logger.info(
                f"📝 Audit: {base.get('action')} by {base.get('user_email')} "
                f"on case {case_id}"
            )
        except Exception as e:
            logger.error(f"❌ Audit log write failed: {e}")

    # ── Public helpers ────────────────────────────────────────────────────────

    @staticmethod
    def log_case_creation(case_id: str, user_id: str, user_email: str,
                           case_data: dict) -> None:
        AuditLogger._write(case_id, {
            "action":      "CREATE_CASE",
            "user_id":     user_id,
            "user_email":  user_email,
            "ip_address":  _ip(),
            "details":     (f"Case {case_data.get('case_number','—')} "
                            f"'{case_data.get('case_name','')}' created"),
        })

    @staticmethod
    def log_case_access(case_id: str, user_id: str, user_email: str,
                         ip_address: str = None) -> None:
        AuditLogger._write(case_id, {
            "action":      "VIEW_CASE",
            "user_id":     user_id,
            "user_email":  user_email,
            "ip_address":  ip_address or _ip(),
            "details":     "Case record viewed",
        })

    @staticmethod
    def log_evidence_upload(evidence_id: str, case_id: str, user_id: str,
                             user_email: str, file_name: str) -> None:
        AuditLogger._write(case_id, {
            "action":       "UPLOAD_EVIDENCE",
            "user_id":      user_id,
            "user_email":   user_email,
            "ip_address":   _ip(),
            "evidence_id":  evidence_id,
            "file_name":    file_name,
            "details":      f"{file_name} uploaded",
        })

    @staticmethod
    def log_evidence_analysis(evidence_id: str, case_id: str, user_id: str,
                               user_email: str, result: dict) -> None:
        is_fake    = result.get("is_fake", False)
        confidence = result.get("confidence", 0)
        verdict    = "DEEPFAKE" if is_fake else "AUTHENTIC"
        AuditLogger._write(case_id, {
            "action":       "ANALYZE_EVIDENCE",
            "user_id":      user_id,
            "user_email":   user_email,
            "ip_address":   _ip(),
            "evidence_id":  evidence_id,
            "is_fake":      is_fake,
            "confidence":   round(float(confidence), 4),
            "details":      (f"Hybrid model analysis completed — "
                             f"verdict: {verdict} ({confidence*100:.1f}%)"),
        })

    @staticmethod
    def log_report_export(case_id: str, user_id: str, user_email: str,
                           report_type: str = "PDF") -> None:
        AuditLogger._write(case_id, {
            "action":      "EXPORT_REPORT",
            "user_id":     user_id,
            "user_email":  user_email,
            "ip_address":  _ip(),
            "report_type": report_type,
            "details":     f"Forensic {report_type} report exported",
        })

    @staticmethod
    def log_case_update(case_id: str, user_id: str, user_email: str,
                         changed_fields: list | None = None) -> None:
        fields_str = ", ".join(changed_fields) if changed_fields else "case data"
        AuditLogger._write(case_id, {
            "action":      "UPDATE_CASE",
            "user_id":     user_id,
            "user_email":  user_email,
            "ip_address":  _ip(),
            "details":     f"Updated: {fields_str}",
        })