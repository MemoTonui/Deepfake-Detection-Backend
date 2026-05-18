from flask import Blueprint, jsonify, request
from auth.middleware import auth_required
from firebase import db, CASES_COLLECTION, AUDIT_LOGS_COLLECTION
from firebase_admin import firestore
from utils.audit_logger import AuditLogger
import logging
from datetime import datetime

cases_bp = Blueprint('cases', __name__, url_prefix='/api/cases')
logger = logging.getLogger(__name__)


# ── Shared helpers ─────────────────────────────────────────────────────────────

def _fmt_ts(ts):
    """Convert any Firestore timestamp to an ISO string new Date() can parse."""
    if ts is None:
        return None
    if hasattr(ts, 'isoformat'):       # DatetimeWithNanoseconds
        return ts.isoformat()
    if hasattr(ts, 'to_datetime'):     # older Firestore wrapper
        return ts.to_datetime().isoformat()
    return str(ts)


def _details_to_str(raw) -> str:
    """
    Normalise the details field for the Vue template's {{ log.details }}.
    Old AuditLogger stored a dict  → flatten to readable string.
    New AuditLogger stores a str   → pass through.
    """
    if isinstance(raw, dict):
        return '  ·  '.join(f'{k}: {v}' for k, v in raw.items() if v)
    return str(raw) if raw else ''


def _normalise_log(ld: dict) -> dict:
    """
    Map a raw Firestore audit log document to the canonical shape
    the CaseDetail.vue template reads:

        log.user_email  → <strong>{{ log.user_email }}</strong>
        log.action      → actionText(log.action)
        log.details     → {{ log.details }}
        log.timestamp   → formatDate(log.timestamp) = new Date(log.timestamp)
    """
    return {
        'user_email': ld.get('user_email') or ld.get('actor_id') or '—',
        'action':     ld.get('action', ''),
        'details':    _details_to_str(ld.get('details', '')),
        'timestamp':  _fmt_ts(ld.get('timestamp')) or ld.get('created_at', ''),
        # bonus fields used by dotClass() and the PDF report
        'user_id':    ld.get('user_id', ''),
        'ip_address': ld.get('ip_address', ''),
    }


def _fetch_case_audit_logs(case_id: str) -> list:
    """
    Fetch and merge audit logs from two sources:

    1. cases/{case_id}/audit_logs  — written by the NEW AuditLogger
    2. audit_logs where resource_id == case_id — written by the OLD AuditLogger

    Deduplicates on (action, user_email, timestamp) and returns newest-first.
    """
    seen   = set()
    merged = []

    def _add(ld: dict):
        norm = _normalise_log(ld)
        key  = (norm['action'], norm['user_email'], norm['timestamp'])
        if key not in seen:
            seen.add(key)
            merged.append(norm)

    # Source 1 — per-case subcollection (new AuditLogger)
    try:
        for doc in (
            db.collection(CASES_COLLECTION)
            .document(case_id)
            .collection('audit_logs')
            .limit(100)
            .stream()
        ):
            _add(doc.to_dict())
    except Exception as e:
        logger.warning(f'Per-case subcollection audit fetch failed: {e}')

    # Source 2 — top-level collection filtered by resource_id (old AuditLogger)
    try:
        for doc in (
            db.collection(AUDIT_LOGS_COLLECTION)
            .where('resource_id', '==', case_id)
            .limit(100)
            .stream()
        ):
            _add(doc.to_dict())
    except Exception as e:
        logger.warning(f'Top-level audit log fetch failed: {e}')

    # ISO timestamps sort lexically, so this gives newest-first
    merged.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
    return merged


# ══════════════════════════════════════════════════════════════════════════════
# ROUTES
# ══════════════════════════════════════════════════════════════════════════════

@cases_bp.route('/', methods=['POST'])
@auth_required()
def create_case():
    """Create a new case"""
    try:
        user = request.user
        data = request.json

        if not data.get('case_number') or not data.get('case_name'):
            return jsonify({"error": "case_number and case_name are required"}), 400

        existing = db.collection(CASES_COLLECTION)\
            .where('case_number', '==', data['case_number'])\
            .limit(1)\
            .get()

        if list(existing):
            return jsonify({"error": "Case number already exists"}), 409

        case_data = {
            "case_number":      data['case_number'],
            "case_name":        data['case_name'],
            "description":      data.get('description', ''),
            "created_by":       user['uid'],
            "created_by_email": user['email'],
            "created_at":       firestore.SERVER_TIMESTAMP,
            "updated_at":       firestore.SERVER_TIMESTAMP,
            "status":           "open",
            "evidence_count":   0,
            "metadata": {
                "jurisdiction": data.get('jurisdiction', ''),
                "case_type":    data.get('case_type', 'digital_evidence'),
                "priority":     data.get('priority', 'normal'),
                "assigned_to":  data.get('assigned_to', []),
            },
        }

        case_ref = db.collection(CASES_COLLECTION).document()
        case_ref.set(case_data)
        case_id = case_ref.id

        AuditLogger.log_case_creation(
            case_id=case_id,
            user_id=user['uid'],
            user_email=user['email'],
            case_data=case_data,
        )

        logger.info(f"✅ Case created: {case_id} - {data['case_number']}")
        return jsonify({
            "message":     "Case created successfully",
            "case_id":     case_id,
            "case_number": data['case_number'],
        }), 201

    except Exception as e:
        logger.error(f"❌ Error creating case: {e}")
        return jsonify({"error": str(e)}), 500


@cases_bp.route('/', methods=['GET'])
@auth_required()
def list_cases():
    """List all cases with optional filtering"""
    try:
        user   = request.user
        status = request.args.get('status')
        limit  = int(request.args.get('limit', 50))

        query = db.collection(CASES_COLLECTION)
        if status:
            query = query.where('status', '==', status)
        query = query.order_by('created_at', direction=firestore.Query.DESCENDING).limit(limit)

        cases = []
        for doc in query.stream():
            case_data       = doc.to_dict()
            case_data['id'] = doc.id

            case_data['created_at'] = _fmt_ts(case_data.get('created_at'))
            case_data['updated_at'] = _fmt_ts(case_data.get('updated_at'))

            evidence_count = len(list(
                db.collection(CASES_COLLECTION)
                .document(doc.id)
                .collection('evidence')
                .limit(100)
                .stream()
            ))
            case_data['evidence_count'] = evidence_count
            cases.append(case_data)

        return jsonify({"cases": cases, "total": len(cases)}), 200

    except Exception as e:
        logger.error(f"❌ Error listing cases: {e}")
        return jsonify({"error": str(e)}), 500


@cases_bp.route('/<case_id>', methods=['GET'])
@auth_required()
def get_case(case_id):
    """Get detailed case information with audit trail."""
    try:
        user       = request.user
        ip_address = request.headers.get('X-Forwarded-For', request.remote_addr)

        case_ref = db.collection(CASES_COLLECTION).document(case_id)
        case_doc = case_ref.get()

        if not case_doc.exists:
            return jsonify({"error": "Case not found"}), 404

        case_data       = case_doc.to_dict()
        case_data['id'] = case_doc.id

        # ── Evidence ───────────────────────────────────────────────────────────
        evidence_list = []
        for ev_doc in (
            case_ref.collection('evidence')
            .order_by('uploaded_at', direction=firestore.Query.DESCENDING)
            .stream()
        ):
            ev_data         = ev_doc.to_dict()
            ev_data['id']   = ev_doc.id
            ev_data['uploaded_at'] = _fmt_ts(ev_data.get('uploaded_at'))
            evidence_list.append(ev_data)

        case_data['evidence'] = evidence_list

        # ── Timestamps ─────────────────────────────────────────────────────────
        for field in ('created_at', 'updated_at', 'last_evidence_uploaded'):
            if field in case_data:
                case_data[field] = _fmt_ts(case_data[field])

        # ── Audit logs — merged from both sources, normalised ──────────────────
        # Fixes:
        #   • Old logs had resource_id, new logs have case_id  (merged here)
        #   • Old logs had details as dict, new as str         (normalised here)
        #   • timestamp was a Firestore object, Vue needs ISO  (normalised here)
        case_data['audit_logs'] = _fetch_case_audit_logs(case_id)

        # ── Log this access ────────────────────────────────────────────────────
        try:
            AuditLogger.log_case_access(
                case_id=case_id,
                user_id=user['uid'],
                user_email=user['email'],
                ip_address=ip_address,
            )
        except Exception as e:
            logger.warning(f"⚠️ Could not log case access: {e}")

        logger.info(f"📂 Case accessed: {case_id} by {user['email']}")
        return jsonify(case_data), 200

    except Exception as e:
        logger.error(f"❌ Error getting case: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500


@cases_bp.route('/<case_id>/evidence', methods=['GET'])
@auth_required()
def list_case_evidence(case_id):
    """List all evidence for a specific case"""
    try:
        case_ref = db.collection(CASES_COLLECTION).document(case_id)
        if not case_ref.get().exists:
            return jsonify({"error": "Case not found"}), 404

        evidence_list = []
        for doc in (
            case_ref.collection('evidence')
            .order_by('uploaded_at', direction=firestore.Query.DESCENDING)
            .stream()
        ):
            ev_data               = doc.to_dict()
            ev_data['id']         = doc.id
            ev_data['uploaded_at'] = _fmt_ts(ev_data.get('uploaded_at'))
            evidence_list.append(ev_data)

        return jsonify({
            "case_id":  case_id,
            "evidence": evidence_list,
            "total":    len(evidence_list),
        }), 200

    except Exception as e:
        logger.error(f"❌ Error listing evidence: {e}")
        return jsonify({"error": str(e)}), 500


@cases_bp.route('/<case_id>', methods=['PUT'])
@auth_required()
def update_case(case_id):
    """Update case information"""
    try:
        user     = request.user
        data     = request.json
        case_ref = db.collection(CASES_COLLECTION).document(case_id)
        case_doc = case_ref.get()

        if not case_doc.exists:
            return jsonify({"error": "Case not found"}), 404

        old_data    = case_doc.to_dict()
        changes     = {}
        update_data = {
            "updated_at":       firestore.SERVER_TIMESTAMP,
            "updated_by":       user['uid'],
            "updated_by_email": user['email'],
        }

        for field in ['case_name', 'description', 'status', 'metadata']:
            if field in data:
                update_data[field] = data[field]
                if old_data.get(field) != data[field]:
                    changes[field] = {"old": old_data.get(field), "new": data[field]}

        case_ref.update(update_data)

        if changes:
            AuditLogger.log_case_update(
                case_id=case_id,
                user_id=user['uid'],
                user_email=user['email'],
                changed_fields=list(changes.keys()),
            )

        logger.info(f"✏️ Case updated: {case_id}")
        return jsonify({"message": "Case updated successfully"}), 200

    except Exception as e:
        logger.error(f"❌ Error updating case: {e}")
        return jsonify({"error": str(e)}), 500