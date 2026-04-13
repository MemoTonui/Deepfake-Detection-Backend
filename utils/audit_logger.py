from firebase_admin import firestore
from firebase import db, AUDIT_LOGS_COLLECTION
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

class AuditLogger:
    """Comprehensive audit logging for forensic trail"""
    
    @staticmethod
    def log_event(
        event_type: str,
        user_id: str,
        user_email: str,
        resource_type: str,
        resource_id: str,
        action: str,
        details: dict = None,
        ip_address: str = None,
        user_agent: str = None
    ):
        """
        Log an audit event to Firestore
        
        Args:
            event_type: Type of event (ACCESS, MODIFY, DELETE, UPLOAD, EXPORT, etc.)
            user_id: ID of user performing action
            user_email: Email of user
            resource_type: Type of resource (CASE, EVIDENCE, REPORT, etc.)
            resource_id: ID of the resource
            action: Specific action performed
            details: Additional context
            ip_address: IP address of request
            user_agent: User agent string
        """
        try:
            audit_entry = {
                "event_type": event_type,
                "user_id": user_id,
                "user_email": user_email,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "action": action,
                "details": details or {},
                "ip_address": ip_address,
                "user_agent": user_agent,
                "timestamp": firestore.SERVER_TIMESTAMP,
                "created_at": datetime.utcnow().isoformat()
            }
            
            db.collection(AUDIT_LOGS_COLLECTION).add(audit_entry)
            logger.info(f"📝 Audit log: {event_type} - {action} by {user_email} on {resource_type}/{resource_id}")
            
        except Exception as e:
            logger.error(f"❌ Failed to log audit event: {str(e)}")
    
    @staticmethod
    def log_case_access(case_id: str, user_id: str, user_email: str, ip_address: str = None):
        """Log case file access"""
        AuditLogger.log_event(
            event_type="ACCESS",
            user_id=user_id,
            user_email=user_email,
            resource_type="CASE",
            resource_id=case_id,
            action="VIEW_CASE",
            ip_address=ip_address
        )
    
    @staticmethod
    def log_case_creation(case_id: str, user_id: str, user_email: str, case_data: dict):
        """Log new case creation"""
        AuditLogger.log_event(
            event_type="CREATE",
            user_id=user_id,
            user_email=user_email,
            resource_type="CASE",
            resource_id=case_id,
            action="CREATE_CASE",
            details={
                "case_number": case_data.get("case_number"),
                "case_name": case_data.get("case_name")
            }
        )
    
    @staticmethod
    def log_evidence_upload(evidence_id: str, case_id: str, user_id: str, user_email: str, file_name: str):
        """Log evidence upload"""
        AuditLogger.log_event(
            event_type="UPLOAD",
            user_id=user_id,
            user_email=user_email,
            resource_type="EVIDENCE",
            resource_id=evidence_id,
            action="UPLOAD_EVIDENCE",
            details={
                "case_id": case_id,
                "file_name": file_name
            }
        )
    
    @staticmethod
    def log_report_export(case_id: str, user_id: str, user_email: str, report_type: str):
        """Log report generation"""
        AuditLogger.log_event(
            event_type="EXPORT",
            user_id=user_id,
            user_email=user_email,
            resource_type="REPORT",
            resource_id=case_id,
            action="EXPORT_REPORT",
            details={"report_type": report_type}
        )
    
    @staticmethod
    def log_case_modification(case_id: str, user_id: str, user_email: str, changes: dict):
        """Log case modifications"""
        AuditLogger.log_event(
            event_type="MODIFY",
            user_id=user_id,
            user_email=user_email,
            resource_type="CASE",
            resource_id=case_id,
            action="UPDATE_CASE",
            details={"changes": changes}
        )
    
    @staticmethod
    def log_evidence_analysis(evidence_id: str, case_id: str, user_id: str, user_email: str, result: dict):
        """Log evidence analysis completion"""
        AuditLogger.log_event(
            event_type="ANALYZE",
            user_id=user_id,
            user_email=user_email,
            resource_type="EVIDENCE",
            resource_id=evidence_id,
            action="ANALYZE_EVIDENCE",
            details={
                "case_id": case_id,
                "is_fake": result.get("is_fake"),
                "confidence": result.get("confidence")
            }
        )