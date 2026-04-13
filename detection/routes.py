from flask import Blueprint, request, jsonify
from detection.services import DetectionService
from auth.middleware import auth_required
from firebase import db, CASES_COLLECTION
from firebase_admin import firestore
from utils.helpers import generate_evidence_hash, convert_to_firestore_compatible
from utils.audit_logger import AuditLogger
import os
import shutil
import logging

detect_bp = Blueprint('detection', __name__, url_prefix='/api')
logger = logging.getLogger(__name__)


@detect_bp.route('/detect', methods=['POST'])
@auth_required()
def detect():
    """Upload and analyze evidence for a specific case"""
    try:
        user = request.user
        file = request.files.get('video')
        
        if not file:
            return jsonify({"error": "No video file provided"}), 400
        
        # Get case ID from form data
        case_id = request.form.get('case_id')
        
        if not case_id:
            return jsonify({"error": "case_id is required. Please select a case first."}), 400
        
        # Verify case exists
        case_ref = db.collection(CASES_COLLECTION).document(case_id)
        case_doc = case_ref.get()
        
        if not case_doc.exists:
            return jsonify({"error": f"Case {case_id} not found"}), 404
        
        case_data_dict = case_doc.to_dict()
        
        # Evidence metadata
        evidence_metadata = {
            "case_id": case_id,
            "caseNumber": case_data_dict.get('case_number'),
            "caseName": request.form.get('caseName', case_data_dict.get('case_name')),
            "description": request.form.get('description', ''),
            "submittedBy": user['email']
        }
        
        logger.info(f"🔍 Processing evidence for case: {case_id}")
        
        # Process video
        service = DetectionService()
        result = service.process_video(file, evidence_metadata, user)
        
        # Convert numpy types to native Python types
        result = convert_to_firestore_compatible(result)
        
        # Save video file locally
        file.seek(0)
        case_dir = os.path.join('static', 'cases', case_id, 'evidence')
        os.makedirs(case_dir, exist_ok=True)
        
        file_path = os.path.join(case_dir, file.filename)
        file.save(file_path)
        file_url = f"/static/cases/{case_id}/evidence/{file.filename}"
        
        # Heatmap and anomaly chart are already saved locally by detection service
        heatmap_url = result.get('heatmap_url', '')
        anomaly_chart_url = result.get('anomaly_chart_url', '')
        
        # Create evidence document
        evidence_data = {
            "case_id": case_id,
            "caseNumber": evidence_metadata['caseNumber'],
            "caseName": evidence_metadata['caseName'],
            "file_name": file.filename,
            "file_url": file_url,
            "file_path": file_path,
            "evidence_type": "video",
            "uploaded_by": user['uid'],
            "uploaded_by_email": user['email'],
            "submittedBy": user['email'],
            "uploaded_at": firestore.SERVER_TIMESTAMP,
            "processed_at": firestore.SERVER_TIMESTAMP,
            "description": evidence_metadata['description'],
            "verification_hash": generate_evidence_hash(file.filename),  # ✅ Fixed
            "result": result,
            "is_fake": result.get('is_fake', False),
            "confidence": result.get('confidence', 0),
            "status": "complete"
        }
        
        # Save to case's evidence subcollection
        evidence_ref = case_ref.collection('evidence').document()
        evidence_ref.set(evidence_data)
        evidence_id = evidence_ref.id
        
        # Update case
        case_ref.update({
            "evidence_count": firestore.Increment(1),
            "updated_at": firestore.SERVER_TIMESTAMP,
            "last_evidence_uploaded": firestore.SERVER_TIMESTAMP
        })
        
        # Audit logging
        try:
            AuditLogger.log_evidence_upload(
                evidence_id=evidence_id,
                case_id=case_id,
                user_id=user['uid'],
                user_email=user['email'],
                file_name=file.filename
            )
            
            AuditLogger.log_evidence_analysis(
                evidence_id=evidence_id,
                case_id=case_id,
                user_id=user['uid'],
                user_email=user['email'],
                result=result
            )
        except Exception as audit_error:
            logger.warning(f"⚠️ Failed to log audit: {str(audit_error)}")
        
        logger.info(f"✅ Evidence {evidence_id} linked to case {case_id}")
        
        return jsonify({
            **result,
            "evidence_id": evidence_id,
            "case_id": case_id,
            "file_url": file_url,
            "id": evidence_id  # For frontend compatibility
        }), 200
        
    except Exception as e:
        logger.error(f"❌ Detection error: {str(e)}", exc_info=True)
        return jsonify({"error": str(e)}), 500