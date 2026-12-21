"""Project brief formatter, copy-text builders, and ReportLab PDF exporter."""

from __future__ import annotations

import io
from typing import Any, Dict, List
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# Brand palette matching the web UI
NAVY = colors.HexColor("#0F2540")
NAVY_SOFT = colors.HexColor("#EEF2F7")
TEAL = colors.HexColor("#0D7C86")
BORDER = colors.HexColor("#CBD5E1")
MUTED = colors.HexColor("#475569")
TEXT_DARK = colors.HexColor("#0F172A")

GREEN_TEXT = colors.HexColor("#15803D")
GREEN_BG = colors.HexColor("#DCFCE7")
AMBER_TEXT = colors.HexColor("#92400E")
AMBER_BG = colors.HexColor("#FEF3C7")
RED_TEXT = colors.HexColor("#B91C1C")
RED_BG = colors.HexColor("#FEE2E2")


def _safe_xml(text: Any) -> str:
    """Escape text for ReportLab Paragraph XML and preserve line breaks."""
    return escape(str(text or "")).replace("\n", "<br/>")


def _format_quote_line(req: Dict[str, Any]) -> str:
    if req["classification"] == "MISSING":
        return "No source wording provided."
    if req.get("quote_verified") and req.get("source_quote"):
        return f'"{req["source_quote"]}" (Verified verbatim source)'
    if req.get("quote_status") == "unverified":
        return "Source quotation could not be verified verbatim in the original request."
    return "No source wording provided."


def _active_scope(analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Keep rejected suggestions and their linked work in the editor and history only."""
    excluded = {r["requirement_code"] for r in analysis.get("requirements", [])
                if r["approval_status"] == "Rejected"}
    if not excluded:
        return analysis
    active = dict(analysis)
    for key in ("requirements", "deliverables", "clarification_questions"):
        active[key] = [row for row in analysis.get(key, []) if row.get("requirement_code") not in excluded]
    reqs = active["requirements"]
    active["counts"] = {
        **analysis.get("counts", {}),
        **{label: sum(r["classification"] == label.upper() for r in reqs)
           for label in ("confirmed", "unclear", "missing")},
        "total": len(reqs),
        "deliverables_total": len(active["deliverables"]),
        "deliverables_completed": sum(d["completed"] for d in active["deliverables"]),
    }
    return active


def _response_text(q):
    attribution = " | ".join(filter(None, (q.get("recorded_by"), q.get("response_date"))))
    return q["response"] + (f" ({attribution})" if attribution else "")


def _decision_text(r):
    return " | ".join(filter(None, (r.get("approver_name"), r.get("decision_date"), r.get("approval_notes"))))


def build_questions_copy_text(analysis: Dict[str, Any]) -> str:
    """Generate clean copy-ready text for all clarification questions."""
    analysis = _active_scope(analysis)
    lines = [
        f"Clarification Questions – {analysis['project_name']}",
        f"Brief Version: v{analysis['current_version']}",
        "",
    ]
    questions: List[Dict[str, Any]] = analysis.get("clarification_questions", [])
    if not questions:
        lines.append("No open clarification questions recorded.")
        return "\n".join(lines)

    for idx, q in enumerate(questions, start=1):
        ref = f"[{q['requirement_code']}] " if q.get("requirement_code") else ""
        lines.append(f"{idx}. {ref}({q['priority']} Priority | {q['status']}) {q['question']}")
        if q.get("reason"):
            lines.append(f"   Why needed: {q['reason']}")
        if q.get("response"):
            lines.append(f"   Customer response: {_response_text(q)}")
        lines.append("")
    return "\n".join(lines).strip()


def build_deliverables_copy_text(analysis: Dict[str, Any]) -> str:
    """Generate clean copy-ready checklist text for deliverables."""
    analysis = _active_scope(analysis)
    lines = [
        f"Deliverables Checklist – {analysis['project_name']}",
        f"Brief Version: v{analysis['current_version']}",
        "",
    ]
    deliverables: List[Dict[str, Any]] = analysis.get("deliverables", [])
    if not deliverables:
        lines.append("No deliverables recorded yet.")
        return "\n".join(lines)

    for d in deliverables:
        box = "[x]" if d.get("completed") else "[ ]"
        ref = f" ({d['requirement_code']})" if d.get("requirement_code") else ""
        status_note = f" — {d['status']}" if d.get("status") else ""
        lines.append(f"- {box} {d['description']}{ref}{status_note}")
        if d.get("dependency_note"):
            lines.append(f"      Dependency: {d['dependency_note']}")
    return "\n".join(lines).strip()


def build_full_brief_text(analysis: Dict[str, Any]) -> str:
    """Build the 8-section structured project brief ready for copying."""
    analysis = _active_scope(analysis)
    reqs = analysis.get("requirements", [])
    confirmed = [r for r in reqs if r["classification"] == "CONFIRMED"]
    unclear = [r for r in reqs if r["classification"] == "UNCLEAR"]
    missing = [r for r in reqs if r["classification"] == "MISSING"]
    deliverables = analysis.get("deliverables", [])
    questions = analysis.get("clarification_questions", [])
    conflicts = analysis.get("conflict_notes", [])

    lines: List[str] = [
        f"# PROJECT BRIEF: {analysis['project_name']}",
        f"Generated with RTI – Requirement Traceability Intelligence | Version v{analysis['current_version']}",
        f"Last Updated: {analysis['updated_at']}",
        "Note: AI suggests; humans review and approve. Approval statuses are manually recorded.",
        "",
        "## 1. Project Overview",
        analysis.get("project_summary") or "To be confirmed.",
        "",
        "## 2. Original Customer Request (Verbatim)",
        analysis.get("original_request", ""),
        "",
        f"## 3. Confirmed Requirements ({len(confirmed)})",
    ]

    if confirmed:
        for r in confirmed:
            conflict_tag = " [Potential Conflict]" if r.get("conflict_flag") else ""
            lines.append(f"- {r['requirement_code']} – {r['title']}{conflict_tag}")
            lines.append(f"  Description: {r['description']}")
            lines.append(f"  Source: {_format_quote_line(r)}")
            lines.append(
                f"  Clarification: {r['clarification_status']} | Approval: {r['approval_status']}"
                + (" | " + _decision_text(r) if _decision_text(r) else "")
            )
    else:
        lines.append("- None confirmed yet.")

    lines.append("")
    lines.append(f"## 4. Unclear Requirements ({len(unclear)})")
    if conflicts:
        lines.append("Potential Conflicts Detected:")
        for c in conflicts:
            lines.append(f"  ! {c}")
    if unclear:
        for r in unclear:
            lines.append(f"- {r['requirement_code']} – {r['title']}")
            lines.append(f"  Description: {r['description']}")
            lines.append(f"  Source: {_format_quote_line(r)}")
            if r.get("possible_interpretations"):
                lines.append("  Possible interpretations:")
                for interp in r["possible_interpretations"]:
                    lines.append(f"    * {interp}")
            lines.append(
                f"  Clarification: {r['clarification_status']} | Approval: {r['approval_status']}"
                + (" | " + _decision_text(r) if _decision_text(r) else "")
            )
    else:
        lines.append("- No unclear requirements flagged.")

    lines.append("")
    lines.append(f"## 5. Missing Decisions ({len(missing)})")
    if missing:
        for r in missing:
            lines.append(f"- {r['requirement_code']} – {r['title']}")
            lines.append(f"  Description: {r['description']}")
            lines.append("  Source: No source wording provided.")
            lines.append(
                f"  Clarification: {r['clarification_status']} | Approval: {r['approval_status']}"
                + (" | " + _decision_text(r) if _decision_text(r) else "")
            )
    else:
        lines.append("- No missing decisions flagged.")

    lines.append("")
    lines.append(f"## 6. Deliverables Checklist ({len(deliverables)})")
    if deliverables:
        for d in deliverables:
            box = "[x]" if d.get("completed") else "[ ]"
            ref = f" [{d['requirement_code']}]" if d.get("requirement_code") else ""
            lines.append(f"- {box} {d['description']}{ref} ({d['status']})")
            if d.get("dependency_note"):
                lines.append(f"      Dependency: {d['dependency_note']}")
    else:
        lines.append("- No deliverables listed yet.")

    lines.append("")
    lines.append(f"## 7. Questions to Ask the Customer ({len(questions)})")
    if questions:
        for idx, q in enumerate(questions, start=1):
            ref = f"[{q['requirement_code']}] " if q.get("requirement_code") else ""
            lines.append(f"{idx}. {ref}({q['priority']} Priority | {q['status']}) {q['question']}")
            if q.get("reason"):
                lines.append(f"   Reason: {q['reason']}")
            if q.get("response"):
                lines.append(f"   Customer response: {_response_text(q)}")
    else:
        lines.append("- No clarification questions generated.")

    lines.append("")
    lines.append("## 8. Pending Clarifications and Approvals")
    pending = [
        r for r in reqs if r["approval_status"] != "Approved" or r["clarification_status"] == "Pending Clarification"
    ]
    approved = [r for r in reqs if r["approval_status"] == "Approved"]
    lines.append(f"Approved: {len(approved)} / {len(reqs)} | Pending Action: {len(pending)}")
    if pending:
        for r in pending:
            lines.append(
                f"- {r['requirement_code']} ({r['classification']}): "
                f"Clarification = {r['clarification_status']} | Approval = {r['approval_status']}"
            )
    elif reqs:
        lines.append("- All recorded requirements are marked Approved.")
    else:
        lines.append("- No active requirements.")

    return "\n".join(lines).strip()


def generate_brief_pdf(analysis: Dict[str, Any]) -> bytes:
    """Render a clean, professionally formatted PDF project brief using ReportLab."""
    analysis = _active_scope(analysis)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"RTI - {analysis['project_name']}",
        author="RTI",
    )

    styles = getSampleStyleSheet()
    style_brand = ParagraphStyle(
        "Brand",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        textColor=TEAL,
        spaceAfter=2,
    )
    style_title = ParagraphStyle(
        "DocTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=19,
        leading=23,
        textColor=NAVY,
        spaceAfter=4,
    )
    style_meta = ParagraphStyle(
        "Meta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=MUTED,
        spaceAfter=8,
    )
    style_h2 = ParagraphStyle(
        "SectionH2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=15,
        textColor=NAVY,
        spaceBefore=12,
        spaceAfter=5,
    )
    style_body = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=TEXT_DARK,
        spaceAfter=4,
    )
    style_small = ParagraphStyle(
        "Small",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=11,
        textColor=MUTED,
    )
    style_quote = ParagraphStyle(
        "Quote",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#334155"),
    )

    story: List[Any] = []

    # Header block
    story.append(Paragraph("RTI  |  REQUIREMENT TRACEABILITY INTELLIGENCE", style_brand))
    story.append(Paragraph(_safe_xml(analysis["project_name"]), style_title))
    story.append(
        Paragraph(
            _safe_xml(
                f"Version v{analysis['current_version']}   |   "
                f"Last Updated: {analysis['updated_at']}   |   "
                "Draft for human review (approvals are manually recorded, not e-signatures)"
            ),
            style_meta,
        )
    )
    story.append(HRFlowable(width="100%", thickness=1.5, color=TEAL, spaceAfter=8))

    # Summary KPI strip
    counts = analysis["counts"]
    kpi_data = [
        [
            Paragraph(f"<b>{counts['confirmed']}</b><br/><font size=7 color='#475569'>CONFIRMED</font>", ParagraphStyle("k1", parent=style_body, alignment=1, textColor=GREEN_TEXT, fontSize=12)),
            Paragraph(f"<b>{counts['unclear']}</b><br/><font size=7 color='#475569'>UNCLEAR</font>", ParagraphStyle("k2", parent=style_body, alignment=1, textColor=AMBER_TEXT, fontSize=12)),
            Paragraph(f"<b>{counts['missing']}</b><br/><font size=7 color='#475569'>MISSING</font>", ParagraphStyle("k3", parent=style_body, alignment=1, textColor=RED_TEXT, fontSize=12)),
            Paragraph(f"<b>{counts['approved']}/{counts['total']}</b><br/><font size=7 color='#475569'>APPROVED</font>", ParagraphStyle("k4", parent=style_body, alignment=1, textColor=NAVY, fontSize=12)),
            Paragraph(f"<b>{counts['deliverables_completed']}/{counts['deliverables_total']}</b><br/><font size=7 color='#475569'>DELIVERABLES</font>", ParagraphStyle("k5", parent=style_body, alignment=1, textColor=TEAL, fontSize=12)),
        ]
    ]
    kpi_table = Table(kpi_data, colWidths=[35.6 * mm] * 5)
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), GREEN_BG),
                ("BACKGROUND", (1, 0), (1, 0), AMBER_BG),
                ("BACKGROUND", (2, 0), (2, 0), RED_BG),
                ("BACKGROUND", (3, 0), (4, 0), NAVY_SOFT),
                ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    story.append(kpi_table)

    # 1. Project Overview
    story.append(Paragraph("1. Project Overview", style_h2))
    story.append(Paragraph(_safe_xml(analysis.get("project_summary") or "To be confirmed."), style_body))

    # 2. Original Customer Request
    story.append(Paragraph("2. Original Customer Request (Verbatim)", style_h2))
    orig_tbl = Table(
        [[Paragraph(_safe_xml(analysis.get("original_request", "")), style_quote)]],
        colWidths=[178 * mm],
    )
    orig_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), NAVY_SOFT),
                ("LINEBEFORE", (0, 0), (0, -1), 3, NAVY),
                ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(orig_tbl)

    # Conflicts callout if any
    conflicts = analysis.get("conflict_notes", [])
    if conflicts:
        conflict_text = "<b>Potential Conflicts Detected:</b><br/>" + "<br/>".join(
            f"&bull; {_safe_xml(c)}" for c in conflicts
        )
        c_tbl = Table([[Paragraph(conflict_text, style_body)]], colWidths=[178 * mm])
        c_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), AMBER_BG),
                    ("LINEBEFORE", (0, 0), (0, -1), 3, AMBER_TEXT),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                    ("LEFTPADDING", (0, 0), (-1, -1), 9),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(Spacer(1, 6))
        story.append(c_tbl)

    def _add_req_section(title: str, items: List[Dict[str, Any]], label_hex: str, bg_color: Any) -> None:
        story.append(Paragraph(f"{title} ({len(items)})", style_h2))
        if not items:
            story.append(Paragraph("None recorded.", style_small))
            return

        rows = [
            [
                Paragraph("<b>ID</b>", style_small),
                Paragraph("<b>Requirement &amp; Source Evidence</b>", style_small),
                Paragraph("<b>Status</b>", style_small),
            ]
        ]
        for r in items:
            detail_parts = [f"<b>{_safe_xml(r['title'])}</b>"]
            if r.get("conflict_flag"):
                detail_parts.append("<font color='#B45309'><b>[Conflict Flag]</b></font>")
            detail_parts.append(_safe_xml(r["description"]))
            if r.get("possible_interpretations"):
                interp_str = "; ".join(_safe_xml(i) for i in r["possible_interpretations"])
                detail_parts.append(f"<font color='#475569'><i>Interpretations:</i> {interp_str}</font>")
            detail_parts.append(f"<font color='#334155'><i>Source:</i> {_safe_xml(_format_quote_line(r))}</font>")

            status_html = (
                f"<font color='{label_hex}'><b>{r['classification']}</b></font><br/>"
                f"Clarification: {_safe_xml(r['clarification_status'])}<br/>"
                f"Approval: {_safe_xml(r['approval_status'])}"
            )
            if r.get("approval_notes"):
                detail_parts.append("Decision notes: " + _safe_xml(r["approval_notes"]))
            if r.get("decision_date"):
                status_html += "<br/>" + _safe_xml(r["decision_date"])
            if r.get("approver_name"):
                status_html += f"<br/>By: {_safe_xml(r['approver_name'])}"

            rows.append(
                [
                    Paragraph(f"<b>{_safe_xml(r['requirement_code'])}</b>", style_small),
                    Paragraph("<br/>".join(detail_parts), style_small),
                    Paragraph(status_html, style_small),
                ]
            )

        tbl = Table(rows, colWidths=[21 * mm, 114 * mm, 43 * mm], repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), bg_color),
                    ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(tbl)

    reqs = analysis.get("requirements", [])
    _add_req_section("3. Confirmed Requirements", [r for r in reqs if r["classification"] == "CONFIRMED"], "#15803D", GREEN_BG)
    _add_req_section("4. Unclear Requirements", [r for r in reqs if r["classification"] == "UNCLEAR"], "#92400E", AMBER_BG)
    _add_req_section("5. Missing Decisions", [r for r in reqs if r["classification"] == "MISSING"], "#B91C1C", RED_BG)

    # 6. Deliverables Checklist
    deliverables = analysis.get("deliverables", [])
    story.append(Paragraph(f"6. Deliverables Checklist ({len(deliverables)})", style_h2))
    if deliverables:
        d_rows = [
            [
                Paragraph("<b>Done</b>", style_small),
                Paragraph("<b>Deliverable</b>", style_small),
                Paragraph("<b>Linked ID</b>", style_small),
                Paragraph("<b>Status</b>", style_small),
            ]
        ]
        for d in deliverables:
            desc_html = _safe_xml(d["description"])
            if d.get("dependency_note"):
                desc_html += f"<br/><font color='#92400E'><i>Dependency: {_safe_xml(d['dependency_note'])}</i></font>"
            d_rows.append(
                [
                    Paragraph("YES" if d.get("completed") else "NO", style_small),
                    Paragraph(desc_html, style_small),
                    Paragraph(_safe_xml(d.get("requirement_code") or "—"), style_small),
                    Paragraph(_safe_xml(d.get("status") or ""), style_small),
                ]
            )
        d_tbl = Table(d_rows, colWidths=[14 * mm, 102 * mm, 22 * mm, 40 * mm], repeatRows=1)
        d_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), NAVY_SOFT),
                    ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(d_tbl)
    else:
        story.append(Paragraph("No deliverables recorded yet.", style_small))

    # 7. Questions to Ask the Customer
    questions = analysis.get("clarification_questions", [])
    story.append(Paragraph(f"7. Questions to Ask the Customer ({len(questions)})", style_h2))
    if questions:
        q_rows = [
            [
                Paragraph("<b>ID / Priority</b>", style_small),
                Paragraph("<b>Question &amp; Reason</b>", style_small),
                Paragraph("<b>Response / Status</b>", style_small),
            ]
        ]
        for q in questions:
            id_line = _safe_xml(q.get("requirement_code") or "General")
            q_html = f"<b>{_safe_xml(q['question'])}</b>"
            if q.get("reason"):
                q_html += f"<br/><font color='#475569'><i>Why needed:</i> {_safe_xml(q['reason'])}</font>"
            resp_html = f"<b>{_safe_xml(q['status'])}</b>"
            if q.get("response"):
                resp_html += f"<br/>{_safe_xml(_response_text(q))}"
            else:
                resp_html += "<br/><font color='#64748B'>Awaiting customer response</font>"
            q_rows.append(
                [
                    Paragraph(f"{id_line}<br/>{_safe_xml(q['priority'])}", style_small),
                    Paragraph(q_html, style_small),
                    Paragraph(resp_html, style_small),
                ]
            )
        q_tbl = Table(q_rows, colWidths=[26 * mm, 102 * mm, 50 * mm], repeatRows=1)
        q_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), NAVY_SOFT),
                    ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(q_tbl)
    else:
        story.append(Paragraph("No clarification questions recorded.", style_small))

    # 8. Pending Clarifications and Approvals Summary
    story.append(Paragraph("8. Pending Clarifications and Approvals", style_h2))
    pending = [
        r for r in reqs if r["approval_status"] != "Approved" or r["clarification_status"] == "Pending Clarification"
    ]
    approved_count = sum(1 for r in reqs if r["approval_status"] == "Approved")
    story.append(
        Paragraph(
            _safe_xml(
                f"{approved_count} of {len(reqs)} requirement(s) manually marked Approved. "
                f"{len(pending)} item(s) still require clarification or approval review."
            ),
            style_body,
        )
    )
    if pending:
        p_rows = [
            [
                Paragraph("<b>ID</b>", style_small),
                Paragraph("<b>Title</b>", style_small),
                Paragraph("<b>Classification</b>", style_small),
                Paragraph("<b>Clarification</b>", style_small),
                Paragraph("<b>Approval</b>", style_small),
            ]
        ]
        for r in pending:
            p_rows.append(
                [
                    Paragraph(_safe_xml(r["requirement_code"]), style_small),
                    Paragraph(_safe_xml(r["title"]), style_small),
                    Paragraph(_safe_xml(r["classification"]), style_small),
                    Paragraph(_safe_xml(r["clarification_status"]), style_small),
                    Paragraph(_safe_xml(r["approval_status"]), style_small),
                ]
            )
        p_tbl = Table(p_rows, colWidths=[20 * mm, 64 * mm, 26 * mm, 34 * mm, 34 * mm], repeatRows=1)
        p_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), NAVY_SOFT),
                    ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(p_tbl)

    story.append(Spacer(1, 10))
    story.append(
        Paragraph(
            "Disclaimer: AI-assisted extraction may miss context or misclassify statements. "
            "Human review is required before committing project scope. Approval statuses are "
            "recorded manually and do not constitute legally verified electronic signatures.",
            style_small,
        )
    )

    def _draw_footer(canvas: Any, _doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(16 * mm, 10 * mm, f"RTI  |  {analysis['project_name'][:60]}  |  v{analysis['current_version']}")
        canvas.drawRightString(A4[0] - 16 * mm, 10 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    return buffer.getvalue()
