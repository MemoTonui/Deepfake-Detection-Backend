# dashboard/services.py
from firebase import db, CASES_COLLECTION
from firebase_admin import firestore

def get_dashboard_stats():
    """Get dashboard statistics"""
    try:
        # Count total cases
        cases_query = db.collection(CASES_COLLECTION).stream()
        total_cases = 0
        evidence_files = 0
        fake_evidence = 0
        processing_times = []
        
        for case_doc in cases_query:
            total_cases += 1
            
            # Count evidence for this case
            evidence_query = db.collection(CASES_COLLECTION)\
                .document(case_doc.id)\
                .collection('evidence')\
                .stream()
            
            for ev_doc in evidence_query:
                evidence_files += 1
                ev_data = ev_doc.to_dict()
                
                if ev_data.get('is_fake'):
                    fake_evidence += 1
                
                # Track processing time if available
                proc_time = ev_data.get('processing_time')
                if proc_time:
                    processing_times.append(proc_time)
        
        # Calculate average processing time
        avg_processing_time = sum(processing_times) / len(processing_times) if processing_times else 0
        
        return {
            "totalCases": total_cases,
            "evidenceFiles": evidence_files,
            "fakeEvidence": fake_evidence,
            "avgProcessingTime": round(avg_processing_time, 2)
        }
    except Exception as e:
        print(f"Error getting dashboard stats: {e}")
        return {
            "totalCases": 0,
            "evidenceFiles": 0,
            "fakeEvidence": 0,
            "avgProcessingTime": 0
        }


def get_recent_evidence(limit=10):
    """Get recent evidence across all cases"""
    try:
        recent = []
        
        # Get all cases
        cases_query = db.collection(CASES_COLLECTION).stream()
        
        for case_doc in cases_query:
            case_data = case_doc.to_dict()
            
            # Get evidence for this case
            evidence_query = db.collection(CASES_COLLECTION)\
                .document(case_doc.id)\
                .collection('evidence')\
                .limit(limit)\
                .stream()
            
            for ev_doc in evidence_query:
                ev_data = ev_doc.to_dict()
                
                uploaded_at = ev_data.get('uploaded_at')
                if hasattr(uploaded_at, 'to_datetime'):
                    uploaded_at_dt = uploaded_at.to_datetime()
                else:
                    uploaded_at_dt = None
                
                recent.append({
                    "evidence_id": ev_doc.id,
                    "case_id": case_doc.id,
                    "caseNumber": case_data.get('case_number', 'N/A'),
                    "caseName": case_data.get('case_name', 'Unknown'),
                    "submittedBy": ev_data.get('uploaded_by_email', 'Unknown'),
                    "uploadDate": uploaded_at_dt,
                    "isFake": ev_data.get('is_fake', False),
                    "confidence": ev_data.get('confidence', 0)
                })
        
        # Sort by upload date (most recent first)
        recent.sort(key=lambda x: x['uploadDate'] or '', reverse=True)
        
        # Format dates for JSON
        for item in recent[:limit]:
            if item['uploadDate']:
                item['uploadDate'] = item['uploadDate'].isoformat()
        
        return recent[:limit]
        
    except Exception as e:
        print(f"Error getting recent evidence: {e}")
        return []