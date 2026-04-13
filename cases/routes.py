from flask import Blueprint, jsonify, request
from auth.middleware import auth_required
from firebase import db, CASES_COLLECTION, AUDIT_LOGS_COLLECTION
from firebase_admin import firestore
from utils.audit_logger import AuditLogger
import logging
from datetime import datetime

# ✅ CREATE THE BLUEPRINT FIRST
cases_bp = Blueprint('cases', __name__, url_prefix='/api/cases')
logger = logging.getLogger(__name__)


@cases_bp.route('/', methods=['POST'])
@auth_required()
def create_case():
    """Create a new case"""
    try:
        user = request.user
        data = request.json
        
        # Validate required fields
        if not data.get('case_number') or not data.get('case_name'):
            return jsonify({"error": "case_number and case_name are required"}), 400
        
        # Check if case number already exists
        existing = db.collection(CASES_COLLECTION)\
            .where('case_number', '==', data['case_number'])\
            .limit(1)\
            .get()
        
        if list(existing):
            return jsonify({"error": "Case number already exists"}), 409
        
        # Create case document
        case_data = {
            "case_number": data['case_number'],
            "case_name": data['case_name'],
            "description": data.get('description', ''),
            "created_by": user['uid'],
            "created_by_email": user['email'],
            "created_at": firestore.SERVER_TIMESTAMP,
            "updated_at": firestore.SERVER_TIMESTAMP,
            "status": "open",
            "evidence_count": 0,
            "metadata": {
                "jurisdiction": data.get('jurisdiction', ''),
                "case_type": data.get('case_type', 'digital_evidence'),
                "priority": data.get('priority', 'normal'),
                "assigned_to": data.get('assigned_to', [])
            }
        }
        
        # Add to Firestore
        case_ref = db.collection(CASES_COLLECTION).document()
        case_ref.set(case_data)
        
        case_id = case_ref.id
        
        # Log audit event
        AuditLogger.log_case_creation(
            case_id=case_id,
            user_id=user['uid'],
            user_email=user['email'],
            case_data=case_data
        )
        
        logger.info(f"✅ Case created: {case_id} - {data['case_number']}")
        
        return jsonify({
            "message": "Case created successfully",
            "case_id": case_id,
            "case_number": data['case_number']
        }), 201
        
    except Exception as e:
        logger.error(f"❌ Error creating case: {str(e)}")
        return jsonify({"error": str(e)}), 500


@cases_bp.route('/', methods=['GET'])
@auth_required()
def list_cases():
    """List all cases with optional filtering"""
    try:
        user = request.user
        
        # Query parameters
        status = request.args.get('status')
        limit = int(request.args.get('limit', 50))
        
        query = db.collection(CASES_COLLECTION)
        
        # Apply filters
        if status:
            query = query.where('status', '==', status)
        
        # Order by creation date
        query = query.order_by('created_at', direction=firestore.Query.DESCENDING).limit(limit)
        
        # Execute query
        docs = query.stream()
        
        cases = []
        for doc in docs:
            case_data = doc.to_dict()
            case_data['id'] = doc.id
            
            # Format timestamps
            created_at = case_data.get('created_at')
            if hasattr(created_at, 'to_datetime'):
                case_data['created_at'] = created_at.to_datetime().isoformat()
            
            updated_at = case_data.get('updated_at')
            if hasattr(updated_at, 'to_datetime'):
                case_data['updated_at'] = updated_at.to_datetime().isoformat()
            
            # Get evidence count from subcollection
            evidence_count = len(list(db.collection(CASES_COLLECTION)
                .document(doc.id)
                .collection('evidence')
                .limit(100)
                .stream()))
            
            case_data['evidence_count'] = evidence_count
            
            cases.append(case_data)
        
        return jsonify({"cases": cases, "total": len(cases)}), 200
        
    except Exception as e:
        logger.error(f"❌ Error listing cases: {str(e)}")
        return jsonify({"error": str(e)}), 500

@cases_bp.route('/<case_id>', methods=['GET'])
@auth_required()
def get_case(case_id):
    """Get detailed case information with audit trail"""
    try:
        user = request.user
        ip_address = request.headers.get('X-Forwarded-For', request.remote_addr)
        
        # Get case document
        case_ref = db.collection(CASES_COLLECTION).document(case_id)
        case_doc = case_ref.get()
        
        if not case_doc.exists:
            return jsonify({"error": "Case not found"}), 404
        
        case_data = case_doc.to_dict()
        case_data['id'] = case_doc.id
        
        # Get all evidence for this case
        evidence_query = case_ref.collection('evidence')\
            .order_by('uploaded_at', direction=firestore.Query.DESCENDING)\
            .stream()
        
        evidence_list = []
        for ev_doc in evidence_query:
            ev_data = ev_doc.to_dict()
            ev_data['id'] = ev_doc.id
            
            # Format timestamp
            uploaded_at = ev_data.get('uploaded_at')
            if hasattr(uploaded_at, 'to_datetime'):
                ev_data['uploaded_at'] = uploaded_at.to_datetime().isoformat()
            
            evidence_list.append(ev_data)
        
        case_data['evidence'] = evidence_list
        
        # ✅ SIMPLIFIED: Get audit logs without ordering (to avoid index requirement)
        try:
            audit_query = db.collection(AUDIT_LOGS_COLLECTION)\
                .where('resource_id', '==', case_id)\
                .limit(100)\
                .stream()
            
            audit_logs = []
            for log_doc in audit_query:
                log_data = log_doc.to_dict()
                
                # Format timestamp
                timestamp = log_data.get('timestamp')
                if hasattr(timestamp, 'to_datetime'):
                    log_data['timestamp'] = timestamp.to_datetime().isoformat()
                
                audit_logs.append(log_data)
            
            # Sort in Python instead of Firestore
            audit_logs.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
            
            case_data['audit_logs'] = audit_logs
        except Exception as audit_error:
            # If audit logs fail, just continue without them
            logger.warning(f"⚠️ Could not fetch audit logs: {str(audit_error)}")
            case_data['audit_logs'] = []
        
        # Format timestamps
        created_at = case_data.get('created_at')
        if hasattr(created_at, 'to_datetime'):
            case_data['created_at'] = created_at.to_datetime().isoformat()
        
        updated_at = case_data.get('updated_at')
        if hasattr(updated_at, 'to_datetime'):
            case_data['updated_at'] = updated_at.to_datetime().isoformat()
        
        # Log this access
        try:
            AuditLogger.log_case_access(
                case_id=case_id,
                user_id=user['uid'],
                user_email=user['email'],
                ip_address=ip_address
            )
        except Exception as e:
            logger.warning(f"⚠️ Could not log case access: {str(e)}")
        
        logger.info(f"📂 Case accessed: {case_id} by {user['email']}")
        
        return jsonify(case_data), 200
        
    except Exception as e:
        logger.error(f"❌ Error getting case: {str(e)}", exc_info=True)
        return jsonify({"error": str(e)}), 500

@cases_bp.route('/<case_id>/evidence', methods=['GET'])
@auth_required()
def list_case_evidence(case_id):
    """List all evidence for a specific case"""
    try:
        # Verify case exists
        case_ref = db.collection(CASES_COLLECTION).document(case_id)
        if not case_ref.get().exists:
            return jsonify({"error": "Case not found"}), 404
        
        # Get evidence
        evidence_query = case_ref.collection('evidence')\
            .order_by('uploaded_at', direction=firestore.Query.DESCENDING)\
            .stream()
        
        evidence_list = []
        for doc in evidence_query:
            ev_data = doc.to_dict()
            ev_data['id'] = doc.id
            
            # Format timestamp
            uploaded_at = ev_data.get('uploaded_at')
            if hasattr(uploaded_at, 'to_datetime'):
                ev_data['uploaded_at'] = uploaded_at.to_datetime().isoformat()
            
            evidence_list.append(ev_data)
        
        return jsonify({
            "case_id": case_id,
            "evidence": evidence_list,
            "total": len(evidence_list)
        }), 200
        
    except Exception as e:
        logger.error(f"❌ Error listing evidence: {str(e)}")
        return jsonify({"error": str(e)}), 500


@cases_bp.route('/<case_id>', methods=['PUT'])
@auth_required()
def update_case(case_id):
    """Update case information"""
    try:
        user = request.user
        data = request.json
        
        case_ref = db.collection(CASES_COLLECTION).document(case_id)
        case_doc = case_ref.get()
        
        if not case_doc.exists:
            return jsonify({"error": "Case not found"}), 404
        
        # Track changes for audit
        old_data = case_doc.to_dict()
        changes = {}
        
        # Update allowed fields
        update_data = {
            "updated_at": firestore.SERVER_TIMESTAMP,
            "updated_by": user['uid'],
            "updated_by_email": user['email']
        }
        
        allowed_fields = ['case_name', 'description', 'status', 'metadata']
        for field in allowed_fields:
            if field in data:
                update_data[field] = data[field]
                if old_data.get(field) != data[field]:
                    changes[field] = {
                        "old": old_data.get(field),
                        "new": data[field]
                    }
        
        case_ref.update(update_data)
        
        # Log modification
        if changes:
            AuditLogger.log_case_modification(
                case_id=case_id,
                user_id=user['uid'],
                user_email=user['email'],
                changes=changes
            )
        
        logger.info(f"✏️ Case updated: {case_id}")
        
        return jsonify({"message": "Case updated successfully"}), 200
        
    except Exception as e:
        logger.error(f"❌ Error updating case: {str(e)}")
        return jsonify({"error": str(e)}), 500