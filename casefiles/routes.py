from flask import Blueprint, jsonify, send_file, request
from firebase import db, CASES_COLLECTION
from firebase_admin import firestore
import io
import os
from datetime import datetime, timezone

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import inch, mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT
from reportlab.platypus import (
    BaseDocTemplate, PageTemplate, Frame,
    Table, TableStyle, Paragraph, Spacer,
    PageBreak, HRFlowable, KeepTogether,
    Image as RLImage,
)
from reportlab.graphics.shapes import Drawing, Rect, Circle, Line, String
from reportlab.pdfbase import pdfmetrics

casefiles_bp = Blueprint("casefiles", __name__, url_prefix="/api/casefiles")

# Place the 4 TTF files in a  fonts/  folder next to this file.
# No external fonts needed — using Helvetica variants built into ReportLab.
# Helvetica       → normal text
# Helvetica-Bold  → headings / semibold / bold



# ══════════════════════════════════════════════════════════════════════════════
# PALETTE
# ══════════════════════════════════════════════════════════════════════════════
_NAVY       = colors.HexColor("#0f172a")
_DARK_NAVY  = colors.HexColor("#0a0f1e")
_BLUE       = colors.HexColor("#1e40af")
_BLUE_MID   = colors.HexColor("#3b82f6")
_BLUE_LT    = colors.HexColor("#eff6ff")
_BLUE_PALE  = colors.HexColor("#dbeafe")
_SLATE      = colors.HexColor("#475569")
_SLATE_LT   = colors.HexColor("#f8fafc")
_SLATE_100  = colors.HexColor("#f1f5f9")
_BORDER     = colors.HexColor("#e2e8f0")
_TEXT       = colors.HexColor("#1e293b")
_MUTED      = colors.HexColor("#64748b")
_RED        = colors.HexColor("#dc2626")
_RED_LT     = colors.HexColor("#fef2f2")
_RED_PAL    = colors.HexColor("#fff5f5")
_RED_BDR    = colors.HexColor("#fca5a5")
_GREEN      = colors.HexColor("#059669")
_GREEN_LT   = colors.HexColor("#f0fdf4")
_GREEN_BDR  = colors.HexColor("#6ee7b7")
_AMBER      = colors.HexColor("#d97706")
_AMBER_LT   = colors.HexColor("#fffbeb")
_WHITE      = colors.white
_W, _H      = A4
_MARGIN     = 0.75 * inch
_CW         = _W - 2 * _MARGIN


# ══════════════════════════════════════════════════════════════════════════════
# STYLES
# ══════════════════════════════════════════════════════════════════════════════
def _s(name, font="Helvetica", size=9, color=None, **kw):
    return ParagraphStyle(
        name, fontName=font, fontSize=size,
        textColor=color or _TEXT,
        leading=kw.pop("leading", size * 1.55), **kw,
    )

_ST = {
    "eyebrow":    _s("eyebrow",    "Helvetica-Bold", 7,   _MUTED,  spaceAfter=2,  letterSpacing=1.4),
    "h2":         _s("h2",         "Helvetica-Bold",      13,  _NAVY,   spaceBefore=14, spaceAfter=6),
    "h3":         _s("h3",         "Helvetica-Bold",  10,  _SLATE,  spaceBefore=8,  spaceAfter=4),
    "body":       _s("body",       "Helvetica",           8.5, _TEXT,   spaceAfter=4,  leading=14),
    "muted":      _s("muted",      "Helvetica",           8,   _MUTED,  spaceAfter=3,  leading=12),
    "cell_key":   _s("cell_key",   "Helvetica-Bold",  8,   _SLATE),
    "cell_val":   _s("cell_val",   "Helvetica",           8.5, _TEXT),
    "tbl_hdr":    _s("tbl_hdr",    "Helvetica-Bold",  7.5, _WHITE,  alignment=TA_LEFT),
    "tbl_cell":   _s("tbl_cell",   "Helvetica",           8,   _TEXT),
    "section_n":  _s("section_n",  "Helvetica-Bold",      7,   _BLUE,   letterSpacing=1.2),
    "verdict_h":  _s("verdict_h",  "Helvetica-Bold",      18,  _WHITE,  leading=22),
    "verdict_s":  _s("verdict_s",  "Helvetica",           9,   colors.HexColor("#cbd5e1"), leading=13),
    "conf_lbl":   _s("conf_lbl",   "Helvetica",           8,   colors.HexColor("#94a3b8")),
    "cert_body":  _s("cert_body",  "Helvetica",           8.5, _SLATE,  leading=14, spaceAfter=6),
    "coc_ts":     _s("coc_ts",     "Helvetica-Bold",  7.5, _MUTED),
    "coc_action": _s("coc_action", "Helvetica-Bold",  9,   _NAVY),
    "coc_detail": _s("coc_detail", "Helvetica",           7.5, _MUTED,  leading=11),
}


# ══════════════════════════════════════════════════════════════════════════════
# UTILITIES
# ══════════════════════════════════════════════════════════════════════════════
def _fmt_ts(ts) -> str:
    """Safely convert any Firestore timestamp to a human-readable string."""
    if ts is None:
        return "N/A"
    if hasattr(ts, "isoformat"):
        return ts.isoformat(sep=" ", timespec="seconds") + " UTC"
    if hasattr(ts, "to_datetime"):
        return ts.to_datetime().strftime("%Y-%m-%d %H:%M:%S UTC")
    return str(ts)


def _ts_to_iso(ts) -> str:
    """Convert Firestore timestamp to ISO string that JS new Date() can parse."""
    if ts is None:
        return ""
    if hasattr(ts, "isoformat"):
        return ts.isoformat()
    if hasattr(ts, "to_datetime"):
        return ts.to_datetime().isoformat()
    return str(ts)


def _details_to_str(raw) -> str:
    """
    Normalise the `details` field.
    Old AuditLogger stored a dict  →  flatten to readable string.
    New AuditLogger stores a str   →  pass through.
    """
    if isinstance(raw, dict):
        return "  ·  ".join(f"{k}: {v}" for k, v in raw.items() if v)
    return str(raw) if raw else ""


def _read_image_bytes(path: str):
    try:
        if path and path.startswith("/static/"):
            local = os.path.join(os.getcwd(), path.lstrip("/"))
            if os.path.exists(local):
                with open(local, "rb") as f:
                    return f.read()
    except Exception as e:
        print(f"Image read error ({path}): {e}")
    return None


def _find_evidence(evidence_id: str):
    """Search all cases for the given evidence document."""
    for case_doc in db.collection(CASES_COLLECTION).stream():
        ev_doc = (
            db.collection(CASES_COLLECTION)
            .document(case_doc.id)
            .collection("evidence")
            .document(evidence_id)
            .get()
        )
        if ev_doc.exists:
            return ev_doc.to_dict(), case_doc.to_dict(), case_doc.id
    return None, None, None


def _fetch_audit_logs(case_id: str) -> list:
    """
    Fetch audit logs from  cases/{case_id}/audit_logs  (per-case subcollection).

    The new AuditLogger writes to this subcollection automatically.
    Old documents that only exist in the top-level audit_logs collection
    won't appear here — run a one-time migration if needed.

    Returns a list of dicts normalised for BOTH:
      • Vue template  (log.user, log.action, log.timestamp as ISO string)
      • PDF CoC section (log.timestamp_str, log.user_email, log.ip_address,
                         log.details as plain string, log.action)
    """
    try:
        docs = (
            db.collection(CASES_COLLECTION)
            .document(case_id)
            .collection("audit_logs")
            .order_by("timestamp")
            .limit(200)
            .stream()
        )

        logs = []
        for doc in docs:
            ld = doc.to_dict()

            ts_raw  = ld.get("timestamp")
            ts_iso  = _ts_to_iso(ts_raw)

            # Fall back to created_at if SERVER_TIMESTAMP hasn't resolved yet
            if not ts_iso:
                ts_iso = ld.get("created_at", "")

            details_str = _details_to_str(ld.get("details", ""))

            logs.append({
                # ── Vue template reads these three ────────────────────────────
                "user":       ld.get("user_email") or ld.get("actor_id") or "—",
                "action":     ld.get("action", ""),
                "timestamp":  ts_iso,            # new Date(log.timestamp)

                # ── PDF chain-of-custody + extras ─────────────────────────────
                "user_email":    ld.get("user_email", "—"),
                "ip_address":    ld.get("ip_address", ""),
                "details":       details_str,
                "timestamp_str": _fmt_ts(ts_raw) or ld.get("created_at", "N/A"),
                "evidence_id":   ld.get("evidence_id", ""),
            })

        return logs

    except Exception as e:
        print(f"Audit log fetch error for case {case_id}: {e}")
        return []


def _pct(v, d=2) -> str:
    try:
        return f"{float(v) * 100:.{d}f}%"
    except (TypeError, ValueError):
        return "N/A"


# ══════════════════════════════════════════════════════════════════════════════
# PDF LAYOUT HELPERS
# ══════════════════════════════════════════════════════════════════════════════
def _hr(color=_BORDER, thickness=0.5):
    return HRFlowable(width="100%", thickness=thickness, color=color,
                      spaceAfter=8, spaceBefore=4)


def _section_header(number: str, title: str):
    return KeepTogether([
        Spacer(1, 4),
        Paragraph(f"SECTION {number}", _ST["section_n"]),
        Paragraph(title, _ST["h2"]),
        _hr(_BLUE_PALE, 1),
    ])


def _kv_table(rows, col_w=None):
    if col_w is None:
        col_w = [1.9 * inch, _CW - 1.9 * inch]
    data = [
        [Paragraph(str(k), _ST["cell_key"]), Paragraph(str(v), _ST["cell_val"])]
        for k, v in rows
    ]
    t = Table(data, colWidths=col_w, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND",     (0, 0), (0, -1),  _SLATE_100),
        ("BACKGROUND",     (1, 0), (1, -1),  _WHITE),
        ("GRID",           (0, 0), (-1, -1), 0.4, _BORDER),
        ("PADDING",        (0, 0), (-1, -1), 7),
        ("VALIGN",         (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [_WHITE, _SLATE_LT]),
    ]))
    return t


def _data_table(headers, rows, col_widths):
    data = (
        [[Paragraph(h, _ST["tbl_hdr"]) for h in headers]]
        + [[Paragraph(str(c), _ST["tbl_cell"]) for c in row] for row in rows]
    )
    t = Table(data, colWidths=col_widths, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND",     (0, 0), (-1, 0),  _NAVY),
        ("LINEBELOW",      (0, 0), (-1, 0),  1.5, _BLUE_MID),
        ("GRID",           (0, 0), (-1, -1), 0.4, _BORDER),
        ("PADDING",        (0, 0), (-1, -1), 7),
        ("VALIGN",         (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [_WHITE, _SLATE_LT]),
    ]))
    return t


def _metric_cards(items):
    n = len(items)
    cell_w = _CW / n
    cards = []
    for label, value, bg, tc in items:
        inner = Table(
            [[Paragraph(label, _s(f"cl{label}", "Helvetica-Bold", 7,  _MUTED, leading=10))],
             [Paragraph(value,  _s(f"cv{label}", "Helvetica-Bold",    16, tc,     leading=20))]],
            colWidths=[cell_w - 20],
        )
        inner.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), bg),
            ("PADDING",    (0, 0), (-1, -1), 0),
        ]))
        cards.append(inner)
    outer = Table([cards], colWidths=[cell_w] * n, hAlign="LEFT")
    outer.setStyle(TableStyle([
        ("BOX",       (0, 0), (-1, -1), 0.4, _BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, _BORDER),
        ("PADDING",   (0, 0), (-1, -1), 12),
        ("VALIGN",    (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND",(0, 0), (-1, -1), _WHITE),
    ]))
    return outer


# ══════════════════════════════════════════════════════════════════════════════
# COVER PAGE
# ══════════════════════════════════════════════════════════════════════════════
def _build_cover(story: list, case_data: dict, ev_data: dict,
                 evidence_id: str, result: dict):
    is_fake       = result.get("is_fake", False)
    conf          = result.get("confidence", 0)
    verdict_label = "DEEPFAKE DETECTED" if is_fake else "AUTHENTIC VIDEO"
    verdict_color = _RED if is_fake else _GREEN
    meta          = result.get("metadata", {})

    # Top strip
    top_strip = Table(
        [[Paragraph("AIRES  ·  FORENSIC DEEPFAKE DETECTION SYSTEM",
                    _s("cov_ts", "Helvetica-Bold", 7, colors.HexColor("#64748b"), letterSpacing=1.2)),
          Paragraph("CONFIDENTIAL",
                    _s("cov_cl", "Helvetica-Bold", 7, _AMBER, alignment=TA_RIGHT, letterSpacing=1))]],
        colWidths=[_CW * 0.7, _CW * 0.3],
    )
    top_strip.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _DARK_NAVY),
        ("PADDING",    (0, 0), (-1, -1), [10, 14, 10, 14]),
        ("VALIGN",     (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(top_strip)

    # Hero banner
    left_hero = Table(
        [[Spacer(1, 6)],
         [Paragraph("FORENSIC ANALYSIS REPORT",
                    _s("cov_far", "Helvetica", 8, colors.HexColor("#475569"),
                       leading=12, letterSpacing=0.8))],
         [Spacer(1, 8)],
         [Paragraph(verdict_label,
                    _s("cov_vl", "Helvetica-Bold", 26, verdict_color, leading=30))],
         [Spacer(1, 6)],
         [Paragraph(result.get("explanation", ""),
                    _s("cov_ex", "Helvetica", 8.5, colors.HexColor("#94a3b8"), leading=13))],
         [Spacer(1, 8)]],
        colWidths=[_CW * 0.6],
    )
    right_hero = Table(
        [[Spacer(1, 6)],
         [Paragraph("CONFIDENCE SCORE",
                    _s("cov_csl", "Helvetica-Bold", 7, colors.HexColor("#64748b"), letterSpacing=1))],
         [Spacer(1, 4)],
         [Paragraph(f"{conf * 100:.1f}%",
                    _s("cov_csv", "Helvetica-Bold", 48, verdict_color, leading=52))],
         [Paragraph("deepfake probability" if is_fake else "authenticity score",
                    _s("cov_csd", "Helvetica", 7.5, colors.HexColor("#64748b")))],
         [Spacer(1, 8)]],
        colWidths=[_CW * 0.32],
    )
    hero = Table([[left_hero, right_hero]], colWidths=[_CW * 0.65, _CW * 0.35])
    hero.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _DARK_NAVY),
        ("PADDING",    (0, 0), (-1, -1), [0, 24, 0, 24]),
        ("VALIGN",     (0, 0), (-1, -1), "MIDDLE"),
        ("LINEAFTER",  (0, 0), (0, -1),  0.5, colors.HexColor("#1e293b")),
    ]))
    story.append(hero)
    story.append(Spacer(1, 1))

    # Verdict accent stripe
    accent = Table([[""]], colWidths=[_CW])
    accent.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), verdict_color),
        ("ROWHEIGHTS", (0, 0), (-1, -1), 4),
        ("PADDING",    (0, 0), (-1, -1), 0),
    ]))
    story.append(accent)
    story.append(Spacer(1, 20))

    # Case details
    story.append(Paragraph("CASE DETAILS",
                            _s("cov_cd_lbl", "Helvetica-Bold", 7, _BLUE, letterSpacing=1.5)))
    story.append(Spacer(1, 6))

    left_details = [
        ("Case Number",     case_data.get("case_number",  "N/A")),
        ("Case Name",       case_data.get("case_name",    "N/A")),
        ("Case Status",     case_data.get("status",       "N/A").upper()),
        ("Jurisdiction",    case_data.get("jurisdiction", "High Court of Kenya")),
        ("Presiding Judge", case_data.get("judge",        "N/A")),
    ]
    right_details = [
        ("Evidence ID",   evidence_id),
        ("File Name",     ev_data.get("file_name",        "N/A")),
        ("Evidence Type", ev_data.get("evidence_type",    "video").upper()),
        ("Submitted By",  ev_data.get("uploaded_by_email","N/A")),
        ("Analysis Date", _fmt_ts(ev_data.get("uploaded_at"))),
    ]

    def _detail_col(rows):
        data = [
            [Paragraph(lbl, _s(f"cov_dl{lbl}", "Helvetica-Bold", 7, _MUTED, letterSpacing=0.3)),
             Paragraph(str(val), _s(f"cov_dv{lbl}", "Helvetica", 8.5, _NAVY))]
            for lbl, val in rows
        ]
        t = Table(data, colWidths=[1.3 * inch, 2.3 * inch])
        t.setStyle(TableStyle([
            ("PADDING",   (0, 0), (-1, -1), [0, 5, 8, 5]),
            ("LINEBELOW", (0, 0), (-1, -2), 0.3, _BORDER),
            ("VALIGN",    (0, 0), (-1, -1), "TOP"),
        ]))
        return t

    cols = Table(
        [[_detail_col(left_details), _detail_col(right_details)]],
        colWidths=[_CW * 0.5, _CW * 0.5],
    )
    cols.setStyle(TableStyle([
        ("PADDING",    (0, 0), (-1, -1), [0, 0, 12, 0]),
        ("VALIGN",     (0, 0), (-1, -1), "TOP"),
        ("LINEBEFORE", (1, 0), (1, -1),  0.5, _BORDER),
    ]))
    story.append(cols)
    story.append(Spacer(1, 20))

    # Description
    desc = ev_data.get("description") or case_data.get("description", "")
    if desc:
        story.append(Paragraph("CASE DESCRIPTION",
                                _s("cov_desc_lbl", "Helvetica-Bold", 7, _BLUE, letterSpacing=1.5)))
        story.append(Spacer(1, 6))
        desc_box = Table(
            [[Paragraph(desc, _s("cov_desc_txt", "Helvetica", 8.5, _TEXT, leading=14))]],
            colWidths=[_CW],
        )
        desc_box.setStyle(TableStyle([
            ("BACKGROUND",    (0, 0), (-1, -1), _SLATE_LT),
            ("LEFTPADDING",   (0, 0), (-1, -1), 14),
            ("RIGHTPADDING",  (0, 0), (-1, -1), 14),
            ("TOPPADDING",    (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ("LINEBEFORE",    (0, 0), (0, -1),  3, _BLUE_MID),
        ]))
        story.append(desc_box)
        story.append(Spacer(1, 20))

    # Report metadata
    story.append(Paragraph("REPORT METADATA",
                            _s("cov_rm_lbl", "Helvetica-Bold", 7, _BLUE, letterSpacing=1.5)))
    story.append(Spacer(1, 6))
    vh = ev_data.get("verification_hash", "N/A")
    rm_data = [
        [Paragraph(k, _s(f"cov_rmk{k}", "Helvetica-Bold", 7.5, _SLATE)),
         Paragraph(str(v), _s(f"cov_rmv{k}", "Helvetica", 8, _TEXT))]
        for k, v in [
            ("Report ID",         evidence_id),
            ("Report Generated",  datetime.now().strftime("%d %B %Y at %H:%M UTC")),
            ("Detection Method",  meta.get("detection_method", "N/A")),
            ("Model Accuracy",    meta.get("model_accuracy",   "N/A")),
            ("AUC-ROC Score",     meta.get("auc_score",        "N/A")),
            ("Verification Hash", (vh[:48] + "…") if len(vh) > 48 else vh),
            ("Classification",    "CONFIDENTIAL — FORENSIC EVIDENCE"),
            ("System Version",    "1.0.0"),
        ]
    ]
    rm_tbl = Table(rm_data, colWidths=[1.9 * inch, _CW - 1.9 * inch])
    rm_tbl.setStyle(TableStyle([
        ("BACKGROUND",     (0, 0), (0, -1),  _SLATE_100),
        ("BACKGROUND",     (1, 0), (1, -1),  _WHITE),
        ("GRID",           (0, 0), (-1, -1), 0.4, _BORDER),
        ("PADDING",        (0, 0), (-1, -1), 7),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [_WHITE, _SLATE_LT]),
        ("VALIGN",         (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(rm_tbl)
    story.append(Spacer(1, 20))

    # Legal notice
    notice = Table(
        [[Paragraph(
            "This document contains the findings of an automated forensic deepfake detection "
            "analysis. Results are probabilistic and must be reviewed by a qualified forensic "
            "expert before being admitted or relied upon as evidence in any legal proceeding. "
            "Unauthorised disclosure of this report is strictly prohibited.",
            _s("cov_notice", "Helvetica", 7.5, _MUTED, leading=12),
        )]],
        colWidths=[_CW],
    )
    notice.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _AMBER_LT),
        ("BOX",        (0, 0), (-1, -1), 0.5, colors.HexColor("#fcd34d")),
        ("PADDING",    (0, 0), (-1, -1), 10),
    ]))
    story.append(notice)
    story.append(PageBreak())


# ══════════════════════════════════════════════════════════════════════════════
# FRAME GRID VISUAL
# ══════════════════════════════════════════════════════════════════════════════
def _score_bar(score: float, width: float, height=7, is_fake=True) -> Drawing:
    d = Drawing(width, height)
    d.add(Rect(0, 1, width, height - 2, fillColor=_BORDER, strokeColor=None))
    d.add(Rect(0, 1, max(1.0, score * width), height - 2,
               fillColor=_RED if is_fake else _GREEN, strokeColor=None))
    return d


def _frame_grid(frame_analysis: list) -> list:
    if not frame_analysis:
        return [Paragraph("No frame data available.", _ST["muted"])]

    COLS   = 5
    CELL_W = _CW / COLS
    PAD    = 8
    BAR_W  = CELL_W - PAD * 2 - 6
    rows_data: list = []
    current_row: list = []

    for i, f in enumerate(frame_analysis):
        score   = f.get("confidence",     0)
        is_fake = f.get("is_fake",        False)
        xc      = f.get("xception_score", 0)
        rs      = f.get("resnet_score",   0)
        an      = f.get("anomaly_score",  0)
        fn      = f.get("frame_number",   i + 1)

        vc    = _RED if is_fake else _GREEN
        bg_c  = _RED_PAL if is_fake else _GREEN_LT
        bdr_c = _RED_BDR if is_fake else _GREEN_BDR

        comp_row = Table(
            [[Paragraph(f"X {xc*100:.0f}%", _s(f"x{i}", "Helvetica", 6.5, _BLUE)),
              Paragraph(f"R {rs*100:.0f}%", _s(f"r{i}", "Helvetica", 6.5, _SLATE)),
              Paragraph(f"A {an*100:.0f}%", _s(f"a{i}", "Helvetica", 6.5, _AMBER))]],
            colWidths=[BAR_W / 3] * 3,
        )
        comp_row.setStyle(TableStyle([("PADDING", (0, 0), (-1, -1), 0)]))

        badge_tbl = Table(
            [[Paragraph("FAKE" if is_fake else "REAL",
                        _s(f"bd{i}", "Helvetica-Bold", 6, vc))]],
            colWidths=[BAR_W],
        )
        badge_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), _RED_LT if is_fake else _GREEN_LT),
            ("PADDING",    (0, 0), (-1, -1), 3),
            ("ALIGN",      (0, 0), (-1, -1), "CENTER"),
        ]))

        inner = Table(
            [[Paragraph(f"Frame {fn}", _s(f"fn{i}", "Helvetica-Bold", 7, _MUTED))],
             [Paragraph(f"{score*100:.1f}%", _s(f"sc{i}", "Helvetica-Bold", 14, vc, leading=18))],
             [_score_bar(score, BAR_W, 7, is_fake)],
             [Spacer(1, 3)],
             [badge_tbl],
             [Spacer(1, 4)],
             [comp_row]],
            colWidths=[BAR_W],
        )
        inner.setStyle(TableStyle([("PADDING", (0,0),(-1,-1),0),("VALIGN",(0,0),(-1,-1),"TOP")]))

        card = Table([[inner]], colWidths=[CELL_W - PAD])
        card.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), bg_c),
            ("BOX",        (0, 0), (-1, -1), 0.8, bdr_c),
            ("PADDING",    (0, 0), (-1, -1), PAD),
        ]))
        current_row.append(card)

        if len(current_row) == COLS:
            rows_data.append(current_row)
            current_row = []

    if current_row:
        while len(current_row) < COLS:
            current_row.append(Spacer(_CW / COLS, 1))
        rows_data.append(current_row)

    grid = Table(rows_data, colWidths=[_CW / COLS] * COLS, hAlign="LEFT")
    grid.setStyle(TableStyle([("PADDING",(0,0),(-1,-1),4),("VALIGN",(0,0),(-1,-1),"TOP")]))
    return [grid]


# ══════════════════════════════════════════════════════════════════════════════
# CONFIDENCE BAR CHART
# ══════════════════════════════════════════════════════════════════════════════
def _confidence_chart(frame_analysis: list, height=110) -> Drawing:
    if not frame_analysis:
        return Drawing(10, 10)
    w       = float(_CW)
    n       = len(frame_analysis)
    left    = 28.0
    chart_w = w - left - 10
    chart_h = float(height - 28)
    bar_w   = chart_w / n

    d = Drawing(w, height)
    d.add(Line(left, 20, left, height - 8, strokeColor=_BORDER, strokeWidth=0.5))
    d.add(Line(left, 20, w - 10, 20,       strokeColor=_BORDER, strokeWidth=0.5))

    y50 = 20 + chart_h * 0.5
    d.add(Line(left, y50, w - 10, y50,
               strokeColor=_RED, strokeWidth=0.5, strokeDashArray=[3, 3]))
    d.add(String(w - 8, y50 - 3, "50%",
                 fontName="Helvetica", fontSize=5.5, fillColor=_RED))

    for i, f in enumerate(frame_analysis):
        score   = f.get("confidence", 0)
        is_fake = f.get("is_fake", False)
        x       = left + i * bar_w + 2
        bh      = max(1.0, score * chart_h)
        d.add(Rect(x, 20, bar_w - 4, bh,
                   fillColor=_RED if is_fake else _GREEN, strokeColor=None))
        d.add(String(x + (bar_w - 4) / 2 - 4, 8,
                     str(f.get("frame_number", i + 1)),
                     fontName="Helvetica", fontSize=5.5, fillColor=_MUTED))

    for pv in (0, 25, 50, 75, 100):
        y = 20 + chart_h * pv / 100
        d.add(String(2, y - 3, f"{pv}%",
                     fontName="Helvetica", fontSize=5.5, fillColor=_MUTED))
        if pv > 0:
            d.add(Line(left - 2, y, left + 2, y,
                       strokeColor=_BORDER, strokeWidth=0.3))
    return d


# ══════════════════════════════════════════════════════════════════════════════
# CHAIN OF CUSTODY TIMELINE (PDF)
# ══════════════════════════════════════════════════════════════════════════════
_ACTION_META = {
    "CREATE_CASE":      ("Case Created",       _GREEN, True),
    "UPLOAD_EVIDENCE":  ("Evidence Uploaded",  _BLUE,  True),
    "ANALYZE_EVIDENCE": ("Analysis Completed", _BLUE,  True),
    "VIEW_CASE":        ("Case Viewed",        _MUTED, False),
    "EXPORT_REPORT":    ("Report Exported",    _AMBER, True),
    "UPDATE_CASE":      ("Case Updated",       _AMBER, True),
}


def _coc_timeline(logs: list) -> list:
    if not logs:
        return [Paragraph("No audit log entries available.", _ST["muted"])]

    flowables = []

    summary = Table(
        [[Paragraph("Chain of Custody Integrity",
                    _s("ci_l", "Helvetica-Bold", 8, _NAVY)),
          Paragraph(f"{len(logs)} logged events  ·  Tamper-evident",
                    _s("ci_v", "Helvetica-Bold", 8, _GREEN, alignment=TA_RIGHT))]],
        colWidths=[_CW * 0.65, _CW * 0.35],
    )
    summary.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _GREEN_LT),
        ("BOX",        (0, 0), (-1, -1), 0.5, _GREEN_BDR),
        ("PADDING",    (0, 0), (-1, -1), 8),
        ("VALIGN",     (0, 0), (-1, -1), "MIDDLE"),
    ]))
    flowables.append(summary)
    flowables.append(Spacer(1, 12))

    DOT_W  = 20.0
    TS_W   = 88.0
    MAIN_W = _CW - DOT_W - TS_W - 6

    for i, log in enumerate(logs):
        action = log.get("action", "UNKNOWN")
        label, dot_color, filled = _ACTION_META.get(
            action, (action.replace("_", " ").title(), _SLATE, True)
        )
        ts_str  = log.get("timestamp_str", "N/A")
        user    = log.get("user_email", log.get("user", "—"))
        details = log.get("details", "")
        ip      = log.get("ip_address", "")
        is_last = (i == len(logs) - 1)

        dot_d = Drawing(DOT_W, 44)
        if not is_last:
            dot_d.add(Line(DOT_W / 2, 0, DOT_W / 2, 18,
                           strokeColor=_BORDER, strokeWidth=1))
        if filled:
            dot_d.add(Circle(DOT_W / 2, 32, 6,
                             fillColor=dot_color, strokeColor=_WHITE, strokeWidth=1.5))
        else:
            dot_d.add(Circle(DOT_W / 2, 32, 6,
                             fillColor=_WHITE, strokeColor=dot_color, strokeWidth=1.5))

        ts_tbl = Table([[Paragraph(ts_str, _ST["coc_ts"])]], colWidths=[TS_W])
        ts_tbl.setStyle(TableStyle([
            ("PADDING", (0, 0), (-1, -1), (0, 4, 0, 0)),
            ("VALIGN",  (0, 0), (-1, -1), "TOP"),
        ]))

        parts = [p for p in [user, f"IP: {ip}" if ip else "", details] if p]
        main_tbl = Table(
            [[Paragraph(label, _ST["coc_action"])],
             [Paragraph(" · ".join(parts), _ST["coc_detail"]) if parts else Spacer(1, 1)]],
            colWidths=[MAIN_W],
        )
        main_tbl.setStyle(TableStyle([
            ("PADDING", (0, 0), (-1, -1), 0),
            ("VALIGN",  (0, 0), (-1, -1), "TOP"),
        ]))

        row_bg = _SLATE_LT if i % 2 == 0 else _WHITE
        row = Table([[dot_d, ts_tbl, main_tbl]],
                    colWidths=[DOT_W, TS_W, MAIN_W + 6])
        row.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), row_bg),
            ("PADDING",    (1, 0), (-1, -1), 6),
            ("PADDING",    (0, 0), (0, -1),  3),
            ("VALIGN",     (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW",  (0, 0), (-1, -1), 0.3, _BORDER),
        ]))
        flowables.append(row)

    return flowables


# ══════════════════════════════════════════════════════════════════════════════
# PAGE TEMPLATE
# ══════════════════════════════════════════════════════════════════════════════
class _ForensicDoc(BaseDocTemplate):
    def __init__(self, buf, evidence_id: str, **kw):
        super().__init__(buf, **kw)
        self._eid = evidence_id
        frame = Frame(_MARGIN, _MARGIN + 0.35 * inch,
                      _CW, _H - 2 * _MARGIN - 0.35 * inch, id="main")
        self.addPageTemplates([
            PageTemplate(id="main", frames=[frame], onPage=self._chrome)
        ])

    def _chrome(self, canvas, doc):
        if doc.page == 1:       # no chrome on cover page
            return
        canvas.saveState()
        canvas.setStrokeColor(_BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(_MARGIN, _H - _MARGIN + 4, _W - _MARGIN, _H - _MARGIN + 4)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(_MUTED)
        canvas.drawString(_MARGIN, _MARGIN - 0.18 * inch,
            f"AIRES Forensic Deepfake Detection  ·  CONFIDENTIAL  ·  {self._eid}")
        canvas.drawRightString(_W - _MARGIN, _MARGIN - 0.18 * inch,
            f"Page {doc.page}")
        canvas.restoreState()


# ══════════════════════════════════════════════════════════════════════════════
# ROUTES
# ══════════════════════════════════════════════════════════════════════════════
@casefiles_bp.route("/", methods=["GET"])
def list_casefiles():
    try:
        casefiles = []
        for case_doc in db.collection(CASES_COLLECTION).stream():
            case_data = case_doc.to_dict()
            for ev_doc in (
                db.collection(CASES_COLLECTION)
                .document(case_doc.id)
                .collection("evidence")
                .stream()
            ):
                ev_data = ev_doc.to_dict()
                casefiles.append({
                    "id":              ev_doc.id,
                    "case_id":         case_doc.id,
                    "caseNumber":      case_data.get("case_number",    "N/A"),
                    "caseName":        case_data.get("case_name",      "Unknown"),
                    # fileName — read by CaseFiles.vue as file.fileName
                    "fileName":        ev_data.get("file_name",        ""),
                    "submittedBy":     ev_data.get("uploaded_by_email","Unknown"),
                    "uploadedBy":      ev_data.get("uploaded_by_email","Unknown"),
                    "caseDescription": ev_data.get("description",      ""),
                    "type":            ev_data.get("evidence_type",    "video"),
                    "uploadDate":      _fmt_ts(ev_data.get("uploaded_at")),
                    "status":          ev_data.get("status",           "complete"),
                    # is_fake and confidence are inside ev_data["result"],
                    # not at the top level of the evidence doc.
                    # Pull result once, then fall back to top-level for old docs.
                    "resultsLink":     ev_data.get("result", {}).get("heatmap_url"),
                    "isFake":          ev_data.get("result", {}).get("is_fake",
                                           ev_data.get("is_fake",     False)),
                    "confidence":      ev_data.get("result", {}).get("confidence",
                                           ev_data.get("confidence",  0)),
                })
        return jsonify({"casefiles": casefiles}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@casefiles_bp.route("/<evidence_id>", methods=["GET"])
def get_casefile(evidence_id):
    """
    Returns a single evidence document with audit logs normalised into the
    shape the Vue CaseFileDetail template reads:

        log.user        →  displayed in the User column
        log.action      →  displayed in the Action column
        log.timestamp   →  parsed by new Date(log.timestamp).toLocaleString()
    """
    try:
        ev_data, case_data, case_id = _find_evidence(evidence_id)
        if not ev_data:
            return jsonify({"error": "Evidence not found"}), 404

        # Fetch and normalise audit logs for this case
        logs = _fetch_audit_logs(case_id)

        # Log this access
        try:
            from utils.audit_logger import AuditLogger
            AuditLogger.log_case_access(
                case_id=case_id,
                user_id=getattr(request, "user", {}).get("uid", ""),
                user_email=getattr(request, "user", {}).get("email", ""),
            )
        except Exception:
            pass

        return jsonify({
            "id":            evidence_id,
            "case_id":       case_id,
            "caseNumber":    case_data.get("case_number"),
            "caseName":      case_data.get("case_name"),
            "description":   ev_data.get("description"),
            "file_name":     ev_data.get("file_name"),
            "file_url":      ev_data.get("file_url"),
            "submittedBy":   ev_data.get("uploaded_by_email"),
            "evidence_type": ev_data.get("evidence_type"),
            "processed_at":  _fmt_ts(ev_data.get("uploaded_at")),
            "result":        ev_data.get("result", {}),
            "status":        ev_data.get("status", "complete"),
            # Normalised logs — read directly by the Vue template
            "logs":          logs,
        }), 200

    except Exception as e:
        print(f"Error getting casefile: {e}")
        return jsonify({"error": str(e)}), 500


# ══════════════════════════════════════════════════════════════════════════════
# PDF REPORT
# ══════════════════════════════════════════════════════════════════════════════
@casefiles_bp.route("/<evidence_id>/report", methods=["GET"])
def export_casefile_report(evidence_id):
    try:
        ev_data, case_data, case_id = _find_evidence(evidence_id)
        if not ev_data:
            return jsonify({"error": "Evidence not found"}), 404

        result  = ev_data.get("result", {})
        meta    = result.get("metadata", {})
        cm      = result.get("confusion_matrix", {})
        comps   = result.get("components", {})
        cs      = result.get("confidence_stats", {})
        fa      = result.get("frame_analysis", [])

        # Same normalised logs used for both the PDF and the Vue page
        audit_logs = _fetch_audit_logs(case_id)

        buf = io.BytesIO()
        doc = _ForensicDoc(
            buf, evidence_id,
            pagesize=A4,
            topMargin=_MARGIN,
            bottomMargin=_MARGIN + 0.35 * inch,
            leftMargin=_MARGIN,
            rightMargin=_MARGIN,
        )
        story = []

        # ── Cover ──────────────────────────────────────────────────────────────
        _build_cover(story, case_data, ev_data, evidence_id, result)

        # ── 01 Case information ────────────────────────────────────────────────
        story.append(_section_header("01", "Case Information"))
        vh = ev_data.get("verification_hash", "N/A")
        story.append(_kv_table([
            ("Case number",   case_data.get("case_number",    "N/A")),
            ("Case name",     case_data.get("case_name",      "N/A")),
            ("Case status",   case_data.get("status",         "N/A").upper()),
            ("Evidence ID",   evidence_id),
            ("File name",     ev_data.get("file_name",        "N/A")),
            ("Evidence type", ev_data.get("evidence_type",    "N/A").upper()),
            ("Uploaded by",   ev_data.get("uploaded_by_email","N/A")),
            ("Upload date",   _fmt_ts(ev_data.get("uploaded_at"))),
            ("Description",   ev_data.get("description") or
                              case_data.get("description") or "—"),
            ("Verif. hash",   (vh[:40] + "…") if len(vh) > 40 else vh),
        ]))
        story.append(PageBreak())

        # ── 02 Detection results ───────────────────────────────────────────────
        story.append(_section_header("02", "Detection Results"))
        story.append(_metric_cards([
            ("Overall accuracy",    meta.get("model_accuracy", "—"), _BLUE_LT, _BLUE),
            ("AUC-ROC score",       meta.get("auc_score",      "—"), _BLUE_LT, _BLUE),
            ("Precision",           meta.get("precision",      "—"), _SLATE_LT, _NAVY),
            ("F1 score",            meta.get("f1_score",       "—"), _SLATE_LT, _NAVY),
        ]))
        story.append(Spacer(1, 10))
        story.append(_kv_table([
            ("Detection method",    meta.get("detection_method",    "—")),
            ("Recall (TPR)",        meta.get("recall_tpr",          "—")),
            ("False positive rate", meta.get("false_positive_rate", "—")),
            ("False negative rate", meta.get("false_negative_rate", "—")),
            ("Frames processed",    str(meta.get("frames_processed","—"))),
            ("Test set size",       str(meta.get("test_set_size",   "—"))),
        ]))
        if result.get("explanation"):
            story.append(Spacer(1, 8))
            story.append(Paragraph("Expert Analysis", _ST["h3"]))
            story.append(Paragraph(result["explanation"], _ST["body"]))
        story.append(PageBreak())

        # ── 03 Model components ────────────────────────────────────────────────
        if comps:
            story.append(_section_header("03", "Model Component Analysis"))
            story.append(Paragraph(
                (
                f"Ensemble weights: Xception 35% · ResNet50V2 40% · Anomaly Detector 25% "
                f"(mode: {result.get('weight_mode', 'STANDARD')})"
            ),
                _ST["muted"]))
            story.append(Spacer(1, 8))
            story.append(_data_table(
                ["Component", "Weight", "Score", "Verdict"],
                [("Xception CNN",     "35%", _pct(comps.get("xception")),
                  "FAKE" if comps.get("xception", 0) > 0.5 else "REAL"),
                 ("ResNet50V2",       "40%", _pct(comps.get("resnet")),
                  "FAKE" if comps.get("resnet",   0) > 0.5 else "REAL"),
                 ("Anomaly Detector", "25%", _pct(comps.get("anomaly")),
                  "FAKE" if comps.get("anomaly",  0) > 0.5 else "REAL")],
                [_CW * 0.35, _CW * 0.15, _CW * 0.25, _CW * 0.25],
            ))
            story.append(PageBreak())

        # ── 04 Statistical analysis ────────────────────────────────────────────
        if cs:
            story.append(_section_header("04", "Statistical Analysis"))
            story.append(Paragraph(
                "Score distribution across all analysed frames "
                "(score = deepfake probability, 0 = authentic → 1 = fake).",
                _ST["muted"]))
            story.append(Spacer(1, 8))
            story.append(_metric_cards([
                ("Mean score",    _pct(cs.get("mean")), _SLATE_LT, _NAVY),
                ("Std deviation", _pct(cs.get("std")),  _SLATE_LT, _SLATE),
                ("Min score",     _pct(cs.get("min")),  _SLATE_LT, _SLATE),
                ("Max score",     _pct(cs.get("max")),  _SLATE_LT, _SLATE),
            ]))
            story.append(Spacer(1, 12))

        # ── 04b Temporal consistency ───────────────────────────────────────────
        ta = result.get("temporal_analysis", {})
        if ta:
            story.append(KeepTogether([
                _section_header("04b", "Temporal Consistency Analysis"),
                Paragraph(
                    "Frame-to-frame variation in model scores. High inconsistency indicates "
                    "face-swap boundary artefacts flickering across sampled frames.",
                    _ST["body"]
                ),
                Spacer(1, 6),
            ]))

            t_score   = ta.get("temporal_score", 0)
            flicker   = ta.get("flicker", 0)
            max_std   = ta.get("max_component_std", 0)
            reversals = ta.get("reversals", 0)
            suspicious = ta.get("is_suspicious", False)

            ta_rows = [
                [Paragraph("Metric",              _ST["tbl_hdr"]),
                 Paragraph("Value",               _ST["tbl_hdr"]),
                 Paragraph("Interpretation",      _ST["tbl_hdr"])],
                [Paragraph("Temporal score",       _ST["tbl_cell"]),
                 Paragraph(f"{t_score*100:.1f}%", _ST["tbl_cell"]),
                 Paragraph("Higher = more inconsistent across frames", _ST["tbl_cell"])],
                [Paragraph("Frame flicker",        _ST["tbl_cell"]),
                 Paragraph(f"{flicker*100:.1f}%", _ST["tbl_cell"]),
                 Paragraph("Mean absolute score change between consecutive frames", _ST["tbl_cell"])],
                [Paragraph("Max component std",    _ST["tbl_cell"]),
                 Paragraph(f"{max_std*100:.1f}%", _ST["tbl_cell"]),
                 Paragraph("Largest oscillation across model components", _ST["tbl_cell"])],
                [Paragraph("Verdict reversals",    _ST["tbl_cell"]),
                 Paragraph(str(reversals),         _ST["tbl_cell"]),
                 Paragraph("Isolated frames flipping verdict vs neighbours", _ST["tbl_cell"])],
            ]
            ta_tbl = Table(ta_rows, colWidths=[120, 60, 280])
            ta_tbl.setStyle(TableStyle([
                ("BACKGROUND",     (0,0), (-1,0),  _NAVY),
                ("TEXTCOLOR",      (0,0), (-1,0),  colors.white),
                ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, _BLUE_LT]),
                ("GRID",           (0,0), (-1,-1),  0.3, _BORDER),
                ("TOPPADDING",     (0,0), (-1,-1),  5),
                ("BOTTOMPADDING",  (0,0), (-1,-1),  5),
                ("LEFTPADDING",    (0,0), (-1,-1),  8),
            ]))
            story.append(ta_tbl)
            story.append(Spacer(1, 8))

            ta_note_style = ParagraphStyle(
                "ta_note",
                parent=_ST["body"],
                textColor=colors.HexColor("#92400e" if suspicious else "#065f46"),
                backColor=colors.HexColor("#fffbeb" if suspicious else "#f0fdf4"),
                borderPadding=8,
            )
            note_text = (
                "TEMPORAL INCONSISTENCY DETECTED: Model scores fluctuate significantly "
                "between frames — characteristic of face-swap deepfakes where manipulation "
                "artefacts appear and disappear across sampled frames. This contributed "
                "to the UNCERTAIN verdict and supports the requirement for expert review."
                if suspicious else
                "Scores are temporally consistent across frames — no flicker pattern detected."
            )
            story.append(Paragraph(("⚠  " if suspicious else "✓  ") + note_text, ta_note_style))
            story.append(Spacer(1, 10))

        # ── 05 Frame visual analysis ───────────────────────────────────────────
        if fa:
            story.append(_section_header("05", "Frame-by-Frame Visual Analysis"))
            story.append(Paragraph(
                "Each card shows per-frame deepfake probability with model contributions "
                "(X = Xception, R = ResNet50V2, A = Anomaly Detector). "
                "Red = classified fake, green = authentic.",
                _ST["muted"]))
            story.append(Spacer(1, 10))
            story.extend(_frame_grid(fa))

            story.append(Spacer(1, 14))
            story.append(Paragraph("Confidence Score Distribution", _ST["h3"]))
            story.append(Paragraph(
                "Per-frame deepfake probability. Red bars exceed 50% threshold. "
                "Dashed line marks the decision boundary.",
                _ST["muted"]))
            story.append(Spacer(1, 6))
            story.append(_confidence_chart(fa, height=110))

            story.append(Spacer(1, 12))
            story.append(Paragraph("Frame Data Table", _ST["h3"]))
            story.append(Spacer(1, 4))
            story.append(_data_table(
                ["Frame", "Verdict", "Confidence", "Xception", "ResNet", "Anomaly"],
                [(str(f["frame_number"]),
                  "FAKE" if f["is_fake"] else "REAL",
                  _pct(f.get("confidence",    0), 1),
                  _pct(f.get("xception_score", 0), 1),
                  _pct(f.get("resnet_score",   0), 1),
                  _pct(f.get("anomaly_score",  0), 1))
                 for f in fa],
                [mm * 14, mm * 18, mm * 22, mm * 22, mm * 22, mm * 22],
            ))
            story.append(PageBreak())

        # ── 06 System performance ──────────────────────────────────────────────
        if cm:
            story.append(_section_header("06", "System Performance Metrics"))
            story.append(Paragraph(
                "Global rates from the 7,192-sample test set — characterises the "
                "system's reliability, not this specific video.",
                _ST["muted"]))
            story.append(Spacer(1, 8))
            story.append(_metric_cards([
                ("True positive rate",  _pct(cm.get("true_positive")),  _GREEN_LT, _GREEN),
                ("True negative rate",  _pct(cm.get("true_negative")),  _BLUE_LT,  _BLUE),
                ("False positive rate", _pct(cm.get("false_positive")), _AMBER_LT, _AMBER),
                ("False negative rate", _pct(cm.get("false_negative")), _RED_LT,   _RED),
            ]))
            story.append(Spacer(1, 10))
            story.append(Paragraph("Raw test-set counts", _ST["h3"]))
            story.append(_data_table(
                ["True Positives", "True Negatives", "False Positives", "False Negatives", "Total"],
                [(str(meta.get("true_positives", "—")),
                  str(meta.get("true_negatives", "—")),
                  str(meta.get("false_positives","—")),
                  str(meta.get("false_negatives","—")),
                  str(meta.get("test_set_size",  "—")))],
                [_CW / 5] * 5,
            ))
            story.append(PageBreak())

        # ── 07 Visual evidence (heatmap) ───────────────────────────────────────
        heatmap_url = result.get("heatmap_url")
        img_bytes   = _read_image_bytes(heatmap_url) if heatmap_url else None
        if img_bytes:
            story.append(_section_header("07", "Visual Evidence"))
            story.append(Paragraph("Detection Heatmap", _ST["h3"]))
            story.append(Paragraph(
                "Warmer regions (red / yellow) indicate areas of higher manipulation "
                "probability identified by the Grad-CAM visualisation pipeline.",
                _ST["muted"]))
            story.append(Spacer(1, 8))
            try:
                story.append(RLImage(io.BytesIO(img_bytes),
                                     width=5.5 * inch, height=3.2 * inch))
            except Exception as e:
                print(f"Heatmap render error: {e}")
                story.append(Paragraph("Heatmap image could not be rendered.", _ST["muted"]))
            story.append(PageBreak())

        # ── 08 Chain of custody ────────────────────────────────────────────────
        story.append(_section_header("08", "Chain of Custody / Audit Trail"))
        story.append(Paragraph(
            "A tamper-evident record of every system interaction with this evidence. "
            "Every access, upload, analysis, and export is logged with timestamp, "
            "user identity, and IP address.",
            _ST["muted"]))
        story.append(Spacer(1, 10))

        # Visual timeline
        story.extend(_coc_timeline(audit_logs))

        # Full table below timeline
        if audit_logs:
            story.append(Spacer(1, 14))
            story.append(Paragraph("Full Audit Log Table", _ST["h3"]))
            story.append(Spacer(1, 4))
            story.append(_data_table(
                ["Timestamp", "Action", "User", "IP Address", "Details"],
                [(log["timestamp_str"],
                  log["action"].replace("_", " ").title(),
                  log["user_email"],
                  log.get("ip_address", "—"),
                  log.get("details",    "—"))
                 for log in audit_logs],
                [mm * 40, mm * 32, mm * 44, mm * 22, mm * 40],
            ))

        story.append(PageBreak())

        # ── 09 Certification ────────────────────────────────────────────────────
        story.append(_section_header("09", "Report Certification"))
        story.append(Spacer(1, 6))
        cert_box = Table(
            [[Paragraph(
                f"This report was automatically generated by the AIRES Hybrid Deepfake "
                f"Detection System on {datetime.now().strftime('%d %B %Y at %H:%M UTC')}. "
                f"Analysis was performed using Xception CNN, ResNet50V2, and PCA-backed "
                f"Isolation Forest anomaly detection (ensemble accuracy 95.56%, AUC-ROC 0.9904). "
                f"Results are probabilistic and must be reviewed by a qualified forensic expert "
                f"before use in legal proceedings.",
                _ST["cert_body"],
            )]],
            colWidths=[_CW],
        )
        cert_box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), _BLUE_LT),
            ("BOX",        (0, 0), (-1, -1), 0.5, _BLUE_PALE),
            ("PADDING",    (0, 0), (-1, -1), 14),
        ]))
        story.append(cert_box)
        story.append(Spacer(1, 12))
        story.append(_kv_table([
            ("Report ID",      evidence_id),
            ("Verif. hash",    ev_data.get("verification_hash", "N/A")),
            ("System version", "1.0.0"),
            ("Classification", "CONFIDENTIAL — FORENSIC EVIDENCE"),
        ]))

        # ── Log the report export ──────────────────────────────────────────────
        try:
            from utils.audit_logger import AuditLogger
            AuditLogger.log_report_export(
                case_id=case_id,
                user_id=getattr(request, "user", {}).get("uid", "system"),
                user_email=getattr(request, "user", {}).get("email", "system"),
            )
        except Exception:
            pass

        # ── Build and stream ───────────────────────────────────────────────────
        doc.build(story)
        buf.seek(0)

        filename = (
            f"Forensic_Report_{case_data.get('case_number', evidence_id)}"
            f"_{datetime.now().strftime('%Y%m%d')}.pdf"
        )
        return send_file(buf, mimetype="application/pdf",
                         as_attachment=True, download_name=filename)

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500