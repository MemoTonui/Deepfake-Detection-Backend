from flask import Blueprint, jsonify, send_file
from firebase import db, CASES_COLLECTION
from firebase_admin import firestore
import io
import os
from datetime import datetime
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak, Image as PlatypusImage
from reportlab.lib.utils import ImageReader

casefiles_bp = Blueprint("casefiles", __name__, url_prefix="/api/casefiles")


@casefiles_bp.route("/", methods=["GET"])
def list_casefiles():
    """List all evidence across all cases"""
    try:
        casefiles = []
        
        # Get all cases
        cases_query = db.collection(CASES_COLLECTION).stream()
        
        for case_doc in cases_query:
            case_data = case_doc.to_dict()
            
            # Get evidence for this case
            evidence_query = db.collection(CASES_COLLECTION)\
                .document(case_doc.id)\
                .collection('evidence')\
                .stream()
            
            for ev_doc in evidence_query:
                ev_data = ev_doc.to_dict()
                
                casefiles.append({
                    "id": ev_doc.id,
                    "case_id": case_doc.id,
                    "caseNumber": case_data.get("case_number", "N/A"),
                    "caseName": case_data.get("case_name", "Unknown"),
                    "submittedBy": ev_data.get("uploaded_by_email", "Unknown"),
                    "caseDescription": ev_data.get("description", ""),
                    "type": ev_data.get("evidence_type", "video"),
                    "uploadDate": ev_data.get("uploaded_at"),
                    "status": ev_data.get("status", "complete"),
                    "resultsLink": ev_data.get("result", {}).get("heatmap_url"),
                    "isFake": ev_data.get("is_fake", False),
                    "confidence": ev_data.get("confidence", 0),
                })
        
        return jsonify({"casefiles": casefiles}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@casefiles_bp.route("/<evidence_id>", methods=["GET"])
def get_casefile(evidence_id):
    """Get specific evidence details"""
    try:
        # Find evidence across all cases
        cases_query = db.collection(CASES_COLLECTION).stream()
        
        for case_doc in cases_query:
            ev_doc = db.collection(CASES_COLLECTION)\
                .document(case_doc.id)\
                .collection('evidence')\
                .document(evidence_id)\
                .get()
            
            if ev_doc.exists:
                ev_data = ev_doc.to_dict()
                case_data = case_doc.to_dict()
                
                # Format timestamps
                uploaded_at = ev_data.get('uploaded_at')
                if hasattr(uploaded_at, 'to_datetime'):
                    uploaded_at = uploaded_at.to_datetime().isoformat()
                
                return jsonify({
                    "id": ev_doc.id,
                    "case_id": case_doc.id,
                    "caseNumber": case_data.get('case_number'),
                    "caseName": case_data.get('case_name'),
                    "description": ev_data.get('description'),
                    "file_name": ev_data.get('file_name'),
                    "file_url": ev_data.get('file_url'),
                    "submittedBy": ev_data.get('uploaded_by_email'),
                    "evidence_type": ev_data.get('evidence_type'),
                    "processed_at": uploaded_at,
                    "result": ev_data.get('result', {}),
                    "status": "complete",
                    "logs": []
                }), 200
        
        return jsonify({"error": "Evidence not found"}), 404
        
    except Exception as e:
        print(f"Error getting casefile: {e}")
        return jsonify({"error": str(e)}), 500


def _read_image_bytes(local_or_url_path: str, app_root: str = None) -> bytes:
    """Reads local file bytes for reportlab image embedding."""
    try:
        if app_root is None:
            app_root = os.getcwd()
            
        if local_or_url_path.startswith("/static/"):
            local_path = os.path.join(app_root, local_or_url_path.lstrip("/"))
            if os.path.exists(local_path):
                with open(local_path, "rb") as f:
                    return f.read()
        return None
    except Exception as e:
        print(f"Error reading image: {e}")
        return None


@casefiles_bp.route("/<evidence_id>/report", methods=["GET"])
def export_casefile_report(evidence_id):
    """Generate comprehensive PDF report with all details"""
    try:
        # Find evidence across all cases
        cases_query = db.collection(CASES_COLLECTION).stream()
        
        evidence_data = None
        case_data = None
        case_id = None
        
        for case_doc in cases_query:
            ev_doc = db.collection(CASES_COLLECTION)\
                .document(case_doc.id)\
                .collection('evidence')\
                .document(evidence_id)\
                .get()
            
            if ev_doc.exists:
                evidence_data = ev_doc.to_dict()
                case_data = case_doc.to_dict()
                case_id = case_doc.id
                break
        
        if not evidence_data:
            return jsonify({"error": "Evidence not found"}), 404
        
        result = evidence_data.get('result', {})
        
        # Create PDF in memory
        buffer = io.BytesIO()
        doc_pdf = SimpleDocTemplate(buffer, pagesize=letter, topMargin=0.5*inch, bottomMargin=0.5*inch)
        story = []
        
        # Styles
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=24,
            textColor=colors.HexColor('#1e40af'),
            spaceAfter=20,
            alignment=1,
            fontName='Helvetica-Bold'
        )
        
        heading_style = ParagraphStyle(
            'CustomHeading',
            parent=styles['Heading2'],
            fontSize=14,
            textColor=colors.HexColor('#1e40af'),
            spaceAfter=10,
            spaceBefore=15,
            fontName='Helvetica-Bold'
        )
        
        subheading_style = ParagraphStyle(
            'CustomSubHeading',
            parent=styles['Heading3'],
            fontSize=12,
            textColor=colors.HexColor('#374151'),
            spaceAfter=8,
            spaceBefore=10,
            fontName='Helvetica-Bold'
        )
        
        # ============ TITLE PAGE ============
        story.append(Spacer(1, 1*inch))
        story.append(Paragraph("FORENSIC DEEPFAKE DETECTION REPORT", title_style))
        story.append(Spacer(1, 0.2*inch))
        
        # Report metadata box
        report_meta = [
            ['Report ID:', evidence_id],
            ['Generated:', datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')],
            ['Classification:', 'CONFIDENTIAL - FORENSIC EVIDENCE'],
        ]
        
        meta_table = Table(report_meta, colWidths=[2*inch, 4*inch])
        meta_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f9fafb')),
            ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#d1d5db')),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('PADDING', (0, 0), (-1, -1), 8),
        ]))
        story.append(meta_table)
        story.append(PageBreak())
        
        # ============ CASE INFORMATION ============
        story.append(Paragraph("1. CASE INFORMATION", heading_style))
        
        uploaded_at = evidence_data.get("uploaded_at")
        if hasattr(uploaded_at, "to_datetime"):
            uploaded_str = uploaded_at.to_datetime().strftime('%Y-%m-%d %H:%M:%S UTC')
        else:
            uploaded_str = str(uploaded_at) if uploaded_at else "N/A"
        
        case_info = [
            ['Case Number:', case_data.get('case_number', 'N/A')],
            ['Case Name:', case_data.get('case_name', 'N/A')],
            ['Case Status:', case_data.get('status', 'N/A').upper()],
            ['Evidence ID:', evidence_id],
            ['File Name:', evidence_data.get('file_name', 'N/A')],
            ['Evidence Type:', evidence_data.get('evidence_type', 'N/A').upper()],
            ['Uploaded By:', evidence_data.get('uploaded_by_email', 'N/A')],
            ['Upload Date:', uploaded_str],
            ['Verification Hash:', evidence_data.get('verification_hash', 'N/A')[:32] + '...'],
        ]
        
        case_table = Table(case_info, colWidths=[2.2*inch, 4.5*inch])
        case_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#eff6ff')),
            ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('PADDING', (0, 0), (-1, -1), 8),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#93c5fd')),
        ]))
        
        story.append(case_table)
        story.append(Spacer(1, 0.2*inch))
        
        # Case Description
        if evidence_data.get('description') or case_data.get('description'):
            story.append(Paragraph("Case Description:", subheading_style))
            desc = evidence_data.get('description') or case_data.get('description', 'No description provided')
            story.append(Paragraph(desc, styles['Normal']))
            story.append(Spacer(1, 0.2*inch))
        
        # ============ DETECTION RESULTS ============
        story.append(PageBreak())
        story.append(Paragraph("2. DETECTION RESULTS", heading_style))
        
        is_fake = result.get('is_fake', False)
        confidence = result.get('confidence', 0)
        verdict = "DEEPFAKE DETECTED" if is_fake else "AUTHENTIC VIDEO"
        verdict_color = colors.red if is_fake else colors.green
        
        # Verdict Box
        verdict_data = [
            [Paragraph(f"<b>VERDICT: {verdict}</b>", styles['Normal'])],
            [Paragraph(f"<b>Confidence Level: {confidence * 100:.2f}%</b>", styles['Normal'])],
        ]
        
        verdict_table = Table(verdict_data, colWidths=[6.5*inch])
        verdict_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#fee2e2') if is_fake else colors.HexColor('#dcfce7')),
            ('TEXTCOLOR', (0, 0), (-1, -1), verdict_color),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 14),
            ('PADDING', (0, 0), (-1, -1), 15),
            ('BOX', (0, 0), (-1, -1), 2, verdict_color),
        ]))
        
        story.append(verdict_table)
        story.append(Spacer(1, 0.3*inch))
        
        # Detailed Results
        metadata = result.get('metadata', {})
        results_info = [
            ['Detection Method:', metadata.get('detection_method', 'N/A')],
            ['Model Accuracy:', metadata.get('model_accuracy', 'N/A')],
            ['AUC Score:', metadata.get('auc_score', 'N/A')],
            ['Frames Processed:', str(metadata.get('frames_processed', 'N/A'))],
            ['False Positive Rate:', metadata.get('false_positive_rate', 'N/A')],
            ['False Negative Rate:', metadata.get('false_negative_rate', 'N/A')],
        ]
        
        results_table = Table(results_info, colWidths=[2.5*inch, 4*inch])
        results_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#f3f4f6')),
            ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('PADDING', (0, 0), (-1, -1), 8),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ]))
        
        story.append(results_table)
        story.append(Spacer(1, 0.2*inch))
        
        # Expert Analysis
        explanation = result.get('explanation', '')
        if explanation:
            story.append(Paragraph("Expert Analysis:", subheading_style))
            story.append(Paragraph(explanation, styles['Normal']))
            story.append(Spacer(1, 0.2*inch))
        
        # ============ MODEL COMPONENT ANALYSIS ============
        components = result.get('components', {})
        if components:
            story.append(PageBreak())
            story.append(Paragraph("3. MODEL COMPONENT ANALYSIS", heading_style))
            
            component_data = [
                ['Model Component', 'Score', 'Interpretation', 'Status'],
                ['Xception CNN', 
                 f"{components.get('xception', 0) * 100:.2f}%",
                 'Deep learning facial feature analysis',
                 'FAKE' if components.get('xception', 0) > 0.5 else 'REAL'],
                ['ResNet50V2', 
                 f"{components.get('resnet', 0) * 100:.2f}%",
                 'Residual neural network detection',
                 'FAKE' if components.get('resnet', 0) > 0.5 else 'REAL'],
                ['Anomaly Detection', 
                 f"{components.get('anomaly', 0) * 100:.2f}%",
                 'Unsupervised pattern recognition',
                 'FAKE' if components.get('anomaly', 0) > 0.5 else 'REAL'],
            ]
            
            component_table = Table(component_data, colWidths=[1.8*inch, 1.2*inch, 2.5*inch, 1*inch])
            component_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1e40af')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('ALIGN', (1, 1), (1, -1), 'CENTER'),
                ('ALIGN', (3, 1), (3, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTNAME', (0, 1), (0, -1), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
                ('PADDING', (0, 0), (-1, -1), 8),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9fafb')]),
            ]))
            
            story.append(component_table)
            story.append(Spacer(1, 0.2*inch))
        
        # ============ CONFIDENCE STATISTICS ============
        conf_stats = result.get('confidence_stats', {})
        if conf_stats:
            story.append(Paragraph("4. STATISTICAL ANALYSIS", heading_style))
            
            stats_data = [
                ['Metric', 'Value', 'Interpretation'],
                ['Mean Confidence', 
                 f"{conf_stats.get('mean', 0) * 100:.2f}%",
                 'Average detection confidence across all frames'],
                ['Standard Deviation', 
                 f"{conf_stats.get('std', 0) * 100:.2f}%",
                 'Consistency of detection across frames'],
                ['Minimum Confidence', 
                 f"{conf_stats.get('min', 0) * 100:.2f}%",
                 'Lowest frame-level confidence score'],
                ['Maximum Confidence', 
                 f"{conf_stats.get('max', 0) * 100:.2f}%",
                 'Highest frame-level confidence score'],
            ]
            
            stats_table = Table(stats_data, colWidths=[2*inch, 1.5*inch, 3*inch])
            stats_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1e40af')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('ALIGN', (1, 1), (1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
                ('PADDING', (0, 0), (-1, -1), 8),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9fafb')]),
            ]))
            
            story.append(stats_table)
            story.append(Spacer(1, 0.2*inch))
        
        # ============ FRAME-BY-FRAME ANALYSIS ============
        frame_analysis = result.get('frame_analysis', [])
        if frame_analysis:
            story.append(PageBreak())
            story.append(Paragraph("5. FRAME-BY-FRAME ANALYSIS", heading_style))
            
            # Create table with frame data
            frame_data = [['Frame #', 'Verdict', 'Confidence', 'Xception', 'ResNet', 'Anomaly']]
            
            for frame in frame_analysis:
                frame_data.append([
                    str(frame.get('frame_number', '')),
                    'FAKE' if frame.get('is_fake') else 'REAL',
                    f"{frame.get('confidence', 0) * 100:.1f}%",
                    f"{frame.get('xception_score', 0) * 100:.1f}%",
                    f"{frame.get('resnet_score', 0) * 100:.1f}%",
                    f"{frame.get('anomaly_score', 0) * 100:.1f}%",
                ])
            
            frame_table = Table(frame_data, colWidths=[0.8*inch, 0.9*inch, 1.1*inch, 1.1*inch, 1.1*inch, 1.1*inch])
            frame_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1e40af')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 7),
                ('PADDING', (0, 0), (-1, -1), 6),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9fafb')]),
            ]))
            
            story.append(frame_table)
            story.append(Spacer(1, 0.2*inch))
        
        # ============ CONFUSION MATRIX ============
        confusion_matrix = result.get('confusion_matrix', {})
        if confusion_matrix:
            story.append(PageBreak())
            story.append(Paragraph("6. MODEL PERFORMANCE METRICS", heading_style))
            
            matrix_data = [
                ['Metric', 'Value', 'Description'],
                ['True Positive Rate', 
                 f"{confusion_matrix.get('true_positive', 0) * 100:.2f}%",
                 'Correctly identified deepfakes'],
                ['True Negative Rate', 
                 f"{confusion_matrix.get('true_negative', 0) * 100:.2f}%",
                 'Correctly identified authentic videos'],
                ['False Positive Rate', 
                 f"{confusion_matrix.get('false_positive', 0) * 100:.2f}%",
                 'Authentic videos incorrectly marked as fake'],
                ['False Negative Rate', 
                 f"{confusion_matrix.get('false_negative', 0) * 100:.2f}%",
                 'Deepfakes incorrectly marked as authentic'],
            ]
            
            matrix_table = Table(matrix_data, colWidths=[2*inch, 1.5*inch, 3*inch])
            matrix_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1e40af')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('ALIGN', (1, 1), (1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('PADDING', (0, 0), (-1, -1), 8),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9fafb')]),
            ]))
            
            story.append(matrix_table)
            story.append(Spacer(1, 0.2*inch))
        
        # ============ VISUAL EVIDENCE ============
        story.append(PageBreak())
        story.append(Paragraph("7. VISUAL ANALYSIS", heading_style))
        
        # Heatmap
        heatmap_url = result.get('heatmap_url')
        if heatmap_url:
            story.append(Paragraph("Detection Heatmap", subheading_style))
            img_bytes = _read_image_bytes(heatmap_url)
            if img_bytes:
                try:
                    img = PlatypusImage(io.BytesIO(img_bytes), width=6*inch, height=3.5*inch)
                    story.append(img)
                    story.append(Spacer(1, 0.2*inch))
                except Exception as e:
                    print(f"Error adding heatmap: {e}")
        
        # Anomaly Chart
        anomaly_chart_url = result.get('anomaly_chart_url')
        if anomaly_chart_url:
            story.append(Paragraph("Anomaly Detection Chart", subheading_style))
            img_bytes = _read_image_bytes(anomaly_chart_url)
            if img_bytes:
                try:
                    img = PlatypusImage(io.BytesIO(img_bytes), width=6*inch, height=4*inch)
                    story.append(img)
                    story.append(Spacer(1, 0.2*inch))
                except Exception as e:
                    print(f"Error adding anomaly chart: {e}")
        
        # ============ AUDIT TRAIL ============
        story.append(PageBreak())
        story.append(Paragraph("8. CHAIN OF CUSTODY / AUDIT TRAIL", heading_style))
        
        # Get audit logs from case
        try:
            audit_query = db.collection(CASES_COLLECTION)\
                .document(case_id)\
                .collection('audit_logs')\
                .limit(50)\
                .stream()
            
            audit_logs = []
            for log_doc in audit_query:
                log_data = log_doc.to_dict()
                timestamp = log_data.get('timestamp')
                if hasattr(timestamp, 'to_datetime'):
                    timestamp_str = timestamp.to_datetime().strftime('%Y-%m-%d %H:%M:%S')
                else:
                    timestamp_str = str(timestamp)
                
                audit_logs.append([
                    timestamp_str,
                    log_data.get('action', 'N/A'),
                    log_data.get('user_email', 'N/A'),
                    log_data.get('ip_address', 'N/A')
                ])
            
            # Sort by timestamp
            audit_logs.sort(key=lambda x: x[0], reverse=True)
            
            if audit_logs:
                audit_data = [['Timestamp', 'Action', 'User', 'IP Address']] + audit_logs
                
                audit_table = Table(audit_data, colWidths=[1.8*inch, 1.5*inch, 2*inch, 1.4*inch])
                audit_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1e40af')),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, -1), 7),
                    ('PADDING', (0, 0), (-1, -1), 6),
                    ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9fafb')]),
                ]))
                
                story.append(audit_table)
            else:
                story.append(Paragraph("No audit logs available.", styles['Normal']))
        except Exception as e:
            print(f"Error fetching audit logs: {e}")
            story.append(Paragraph("Audit logs unavailable.", styles['Normal']))
        
        story.append(Spacer(1, 0.3*inch))
        
        # ============ FOOTER / CERTIFICATION ============
        story.append(PageBreak())
        story.append(Spacer(1, 2*inch))
        story.append(Paragraph("REPORT CERTIFICATION", heading_style))
        
        cert_text = f"""
        This report was automatically generated by the Hybrid Deepfake Detection System v1.0
        on {datetime.now().strftime('%Y-%m-%d at %H:%M:%S UTC')}.<br/><br/>
        
        The analysis was performed using state-of-the-art machine learning models including 
        Xception CNN, ResNet50V2, and unsupervised anomaly detection algorithms. All results 
        are based on probabilistic assessments and should be reviewed by qualified forensic 
        experts before being used as evidence in legal proceedings.<br/><br/>
        
        <b>Report ID:</b> {evidence_id}<br/>
        <b>Verification Hash:</b> {evidence_data.get('verification_hash', 'N/A')}<br/>
        <b>System Version:</b> 1.0.0<br/>
        <b>Classification:</b> CONFIDENTIAL - FORENSIC EVIDENCE
        """
        
        story.append(Paragraph(cert_text, styles['Normal']))
        
        # Build PDF
        doc_pdf.build(story)
        
        # Return PDF
        buffer.seek(0)
        filename = f"Forensic_Report_{case_data.get('case_number', evidence_id)}_{datetime.now().strftime('%Y%m%d')}.pdf"
        return send_file(
            buffer,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=filename
        )
        
    except Exception as e:
        print(f"❌ Error generating report: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500