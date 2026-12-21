"""Requirement schemas, traceability ID assignment, source-quote verification, and edit validation."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field

ClassificationType = Literal["CONFIRMED", "UNCLEAR", "MISSING"]
ClarificationStatusType = Literal["Not Required", "Pending Clarification", "Clarified"]
ApprovalStatusType = Literal[
    "Pending Review",
    "Needs Clarification",
    "Ready for Approval",
    "Approved",
    "Rejected",
]
PriorityType = Literal["High", "Medium", "Low"]
QuestionStatusType = Literal["Open", "Asked", "Answered", "Resolved"]

ALLOWED_CLASSIFICATIONS = {"CONFIRMED", "UNCLEAR", "MISSING"}
ALLOWED_CLARIFICATION_STATUSES = {"Not Required", "Pending Clarification", "Clarified"}
ALLOWED_APPROVAL_STATUSES = {
    "Pending Review",
    "Needs Clarification",
    "Ready for Approval",
    "Approved",
    "Rejected",
}
ALLOWED_PRIORITIES = {"High", "Medium", "Low"}
ALLOWED_QUESTION_STATUSES = {"Open", "Asked", "Answered", "Resolved"}
ALLOWED_DELIVERABLE_STATUSES = {
    "Confirmed Scope",
    "Pending Clarification",
    "Blocked by Missing Decision",
    "Completed",
}


# ---------------------------------------------------------------------------
# Pydantic schemas passed to Gemini structured JSON output & validated back
# ---------------------------------------------------------------------------

# Short keys reduce generated tokens for every row. Keep the descriptive
# Python names for stored records, sample fixtures and legacy responses.
_WIRE_NAMES = {
    "ref_id": "id", "description": "text", "classification": "kind",
    "source_quote": "quote", "possible_interpretations": "options",
    "conflict_flag": "conflict", "requirement_ref": "ref",
    "dependency_note": "depends",
}


class _ExtractionRow(BaseModel):
    model_config = ConfigDict(populate_by_name=True, alias_generator=lambda key: _WIRE_NAMES.get(key, key))


class ExtractedRequirement(_ExtractionRow):
    ref_id: str = Field(
        description="Short temporary identifier like R1, R2, R3 used to link questions and deliverables."
    )
    title: str = Field(
        description="Concise requirement title (2-8 words)."
    )
    description: str = Field(
        description=(
            "Clear factual description of what is confirmed, what is ambiguous, "
            "or what decision is missing. Never invent customer facts."
        )
    )
    classification: ClassificationType = Field(
        description=(
            "CONFIRMED only when explicitly and unambiguously stated; "
            "UNCLEAR when mentioned but vague, ambiguous, or contradictory; "
            "MISSING for important project decisions not mentioned at all."
        )
    )
    source_quote: str = Field(
        default="",
        description=(
            "For CONFIRMED or UNCLEAR items, an EXACT verbatim substring copied "
            "character-for-character from the customer request. For MISSING items, leave empty."
        ),
    )
    possible_interpretations: List[str] = Field(
        default_factory=list,
        description=(
            "For UNCLEAR items, list distinct plausible interpretations without choosing one. "
            "Empty list for CONFIRMED or MISSING items."
        ),
    )
    conflict_flag: bool = Field(
        default=False,
        description="True if this statement contradicts or conflicts with another statement in the request.",
    )


class ExtractedQuestion(_ExtractionRow):
    requirement_ref: str = Field(
        default="",
        description="Matching id from requirements (e.g. R2) that this question resolves.",
    )
    priority: PriorityType = Field(
        default="Medium",
        description="High for blockers or contradictions, Medium for scope clarification, Low for nice-to-clarify details.",
    )
    question: str = Field(
        description="Specific, easy-to-understand question to ask the customer."
    )
    reason: str = Field(
        description="Brief explanation of why this answer is needed before starting work."
    )


class ExtractedDeliverable(_ExtractionRow):
    requirement_ref: str = Field(
        default="",
        description="Matching id from requirements (e.g. R1) that supports this deliverable.",
    )
    description: str = Field(
        description="Concrete deliverable grounded in the customer request. Do not invent large unrequested features."
    )
    dependency_note: str = Field(
        default="",
        description="If this deliverable depends on an unclear requirement or missing decision, briefly note it here.",
    )


class GeminiAnalysisResult(BaseModel):
    suggested_project_name: str = Field(
        default="",
        description="Short descriptive project title inferred from the request (3-7 words).",
    )
    project_summary: str = Field(
        description="Neutral 2-3 sentence summary strictly grounded in what the customer wrote, noting key gaps."
    )
    conflict_notes: List[str] = Field(
        default_factory=list,
        description="Any potential contradictions or access-rule conflicts detected in the request. Empty if none.",
    )
    requirements: List[ExtractedRequirement] = Field(
        default_factory=list,
        description="Extracted requirements classified as CONFIRMED, UNCLEAR, or MISSING.",
    )
    clarification_questions: List[ExtractedQuestion] = Field(
        default_factory=list,
        description="Prioritised, non-repetitive questions for unclear and missing items.",
    )
    deliverables: List[ExtractedDeliverable] = Field(
        default_factory=list,
        description="Deliverables checklist derived from stated requirements and clearly flagged pending items.",
    )


# ---------------------------------------------------------------------------
# Strict source-quotation verification
# ---------------------------------------------------------------------------

_QUOTE_PAIRS = [
    ('"', '"'),
    ("'", "'"),
    ("\u201c", "\u201d"),
    ("\u2018", "\u2019"),
]


def _strip_outer_quotes(text: str) -> str:
    cleaned = text.strip()
    for left, right in _QUOTE_PAIRS:
        if len(cleaned) >= 2 and cleaned.startswith(left) and cleaned.endswith(right):
            cleaned = cleaned[1:-1].strip()
    return cleaned


def verify_source_quote(
    original_request: str,
    candidate_quote: str,
    classification: str,
) -> Tuple[str, bool, str, Optional[int], Optional[int]]:
    """
    Validate that a quoted phrase is an exact substring of the original request.

    Returns:
        (verified_quote, quote_verified, quote_status, source_start, source_end)
        - quote_status: 'verified' | 'unverified' | 'none'

    Fabricated or paraphrased quotes are NEVER returned as verified evidence.
    """
    if classification == "MISSING":
        return ("", False, "none", None, None)

    raw = (candidate_quote or "").strip()
    if not raw:
        return ("", False, "none", None, None)

    # First attempt exact substring check
    idx = original_request.find(raw)
    if idx != -1:
        end = idx + len(raw)
        return (original_request[idx:end], True, "verified", idx, end)

    # Strip accidental wrapping quotes added by the model and check again
    unquoted = _strip_outer_quotes(raw)
    if unquoted:
        idx = original_request.find(unquoted)
        if idx != -1:
            end = idx + len(unquoted)
            return (original_request[idx:end], True, "verified", idx, end)

        # Case-insensitive exact slice match: returns original text verbatim
        lower_orig = original_request.lower()
        lower_cand = unquoted.lower()
        idx = lower_orig.find(lower_cand)
        if idx != -1 and len(unquoted) >= 3:
            end = idx + len(unquoted)
            return (original_request[idx:end], True, "verified", idx, end)

    # Not present in original request — reject as unverified evidence
    return ("", False, "unverified", None, None)


# ---------------------------------------------------------------------------
# Traceability builder (assigns REQ-###, separates clarification & approval)
# ---------------------------------------------------------------------------

def _clean_text(value: Any, max_len: int = 2000) -> str:
    if value is None:
        return ""
    return str(value).strip()[:max_len]


def _default_statuses(classification: str, conflict_flag: bool) -> Tuple[str, str]:
    """Return initial (clarification_status, approval_status) kept strictly distinct."""
    if classification == "CONFIRMED" and not conflict_flag:
        return ("Not Required", "Pending Review")
    return ("Pending Clarification", "Needs Clarification")


def _default_deliverable_status(
    classification: Optional[str],
    dependency_note: str,
) -> str:
    if classification == "MISSING":
        return "Blocked by Missing Decision"
    if classification == "UNCLEAR" or dependency_note:
        return "Pending Clarification"
    return "Confirmed Scope"


def _derive_project_name(provided_name: str, suggested_name: str, original_request: str) -> str:
    name = _clean_text(provided_name, 120)
    if name:
        return name
    suggested = _clean_text(suggested_name, 120)
    if suggested:
        return suggested
    first_line = original_request.strip().splitlines()[0][:60].strip()
    return first_line or "Untitled Project Request"


def build_traceable_analysis(
    original_request: str,
    project_name_input: str,
    extraction: GeminiAnalysisResult,
    model_used: str,
) -> Dict[str, Any]:
    """Convert validated Gemini extraction into a traceable analysis payload for SQLite."""
    project_name = _derive_project_name(
        project_name_input,
        extraction.suggested_project_name,
        original_request,
    )

    order_rank = {"CONFIRMED": 0, "UNCLEAR": 1, "MISSING": 2}
    sorted_raw_reqs = sorted(
        extraction.requirements,
        key=lambda item: (order_rank.get(item.classification, 3), 0 if item.conflict_flag else 1),
    )

    ref_to_code: Dict[str, str] = {}
    code_to_class: Dict[str, str] = {}
    requirements: List[Dict[str, Any]] = []

    for idx, item in enumerate(sorted_raw_reqs, start=1):
        code = f"REQ-{idx:03d}"
        classification = item.classification if item.classification in ALLOWED_CLASSIFICATIONS else "UNCLEAR"
        title = _clean_text(item.title, 180) or f"Requirement {idx}"
        description = _clean_text(item.description, 2000) or title
        conflict_flag = bool(item.conflict_flag)

        verified_quote, quote_verified, quote_status, start, end = verify_source_quote(
            original_request,
            item.source_quote,
            classification,
        )

        if classification == "CONFIRMED" and not quote_verified:
            classification = "UNCLEAR"

        # Keep possible interpretations only for UNCLEAR (or conflicting) items
        interpretations: List[str] = []
        if classification == "UNCLEAR" or conflict_flag:
            seen_interp = set()
            for interp in item.possible_interpretations:
                text = _clean_text(interp, 300)
                if text and text.lower() not in seen_interp:
                    seen_interp.add(text.lower())
                    interpretations.append(text)

        clar_status, appr_status = _default_statuses(classification, conflict_flag)

        ref_clean = _clean_text(item.ref_id, 40).upper()
        if ref_clean:
            ref_to_code[ref_clean] = code
        ref_to_code[code] = code
        ref_to_code[title.upper()] = code
        code_to_class[code] = classification

        requirements.append(
            {
                "requirement_code": code,
                "title": title,
                "description": description,
                "classification": classification,
                "source_quote": verified_quote,
                "quote_verified": quote_verified,
                "quote_status": quote_status,
                "source_start": start,
                "source_end": end,
                "possible_interpretations": interpretations,
                "conflict_flag": conflict_flag,
                "clarification_status": clar_status,
                "approval_status": appr_status,
                "approver_name": "",
                "approval_notes": "",
            }
        )

    # Deduplicate clarification questions and map links to assigned REQ-### codes
    questions: List[Dict[str, Any]] = []
    seen_questions = set()
    priority_rank = {"High": 0, "Medium": 1, "Low": 2}
    sorted_questions = sorted(
        extraction.clarification_questions,
        key=lambda q: priority_rank.get(q.priority, 1),
    )

    for q in sorted_questions:
        q_text = _clean_text(q.question, 1000)
        if not q_text:
            continue
        norm_key = " ".join(q_text.lower().split())
        if norm_key in seen_questions:
            continue
        seen_questions.add(norm_key)

        raw_ref = _clean_text(q.requirement_ref, 180).upper()
        req_code = ref_to_code.get(raw_ref, "")
        priority = q.priority if q.priority in ALLOWED_PRIORITIES else "Medium"
        reason = _clean_text(q.reason, 800)

        questions.append(
            {
                "requirement_code": req_code,
                "priority": priority,
                "question": q_text,
                "reason": reason,
                "response": "",
                "status": "Open",
            }
        )

    # Deduplicate deliverables and map links + dependency status
    deliverables: List[Dict[str, Any]] = []
    seen_deliverables = set()

    for d in extraction.deliverables:
        d_text = _clean_text(d.description, 500)
        if not d_text:
            continue
        norm_key = " ".join(d_text.lower().split())
        if norm_key in seen_deliverables:
            continue
        seen_deliverables.add(norm_key)

        raw_ref = _clean_text(d.requirement_ref, 180).upper()
        req_code = ref_to_code.get(raw_ref, "")
        dep_note = _clean_text(d.dependency_note, 400)
        req_class = code_to_class.get(req_code)

        deliverables.append(
            {
                "requirement_code": req_code,
                "description": d_text,
                "completed": False,
                "status": _default_deliverable_status(req_class, dep_note),
                "dependency_note": dep_note,
            }
        )

    conflict_notes = []
    seen_conflicts = set()
    for note in extraction.conflict_notes:
        cleaned = _clean_text(note, 500)
        if cleaned and cleaned.lower() not in seen_conflicts:
            seen_conflicts.add(cleaned.lower())
            conflict_notes.append(cleaned)

    return {
        "project_name": project_name,
        "original_request": original_request,
        "project_summary": _clean_text(extraction.project_summary, 2000),
        "conflict_notes": conflict_notes,
        "model_used": model_used,
        "raw_validated_json": extraction.model_dump(),
        "requirements": requirements,
        "clarification_questions": questions,
        "deliverables": deliverables,
    }


# ---------------------------------------------------------------------------
# Input & edit validation helpers
# ---------------------------------------------------------------------------

def validate_customer_request(
    project_name: str,
    customer_request: str,
    min_length: int = 15,
    max_length: int = 15000,
    max_name_length: int = 120,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Validate customer request submission before calling Gemini.

    Returns (clean_project_name, clean_request, error_message).
    """
    clean_name = (project_name or "").strip()
    clean_req = (customer_request or "").replace("\r\n", "\n").strip()

    if len(clean_name) > max_name_length:
        return (
            None,
            None,
            f"Project name must be {max_name_length} characters or fewer.",
        )

    if not clean_req:
        return (
            None,
            None,
            "Please paste the customer's project request before analysing.",
        )

    if len(clean_req) < min_length:
        return (
            None,
            None,
            (
                f"The request is too short ({len(clean_req)} characters). "
                f"Please enter at least {min_length} characters describing what the customer wants."
            ),
        )

    if len(clean_req) > max_length:
        return (
            None,
            None,
            (
                f"The request exceeds the maximum allowed length of {max_length:,} characters. "
                "Please trim it or split it into smaller requests."
            ),
        )

    return (clean_name, clean_req, None)


def validate_edit_payload(
    data: Dict[str, Any],
    existing: Dict[str, Any],
    max_field_length: int = 2000,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Validate and sanitize user edits submitted to POST /analysis/<id>/save."""
    if not isinstance(data, dict):
        return (None, "Invalid request payload format.")

    project_name = _clean_text(data.get("project_name", existing["project_name"]), 120)
    if not project_name:
        return (None, "Project name cannot be empty.")

    project_summary = _clean_text(data.get("project_summary", existing["project_summary"]), max_field_length)
    change_summary = _clean_text(data.get("change_summary", ""), 300) or "Updated project brief and traceability records"

    existing_req_by_id = {r["id"]: r for r in existing["requirements"]}
    used_codes = {r["requirement_code"] for r in existing["requirements"]}
    next_code_num = len(existing["requirements"]) + 1
    while f"REQ-{next_code_num:03d}" in used_codes:
        next_code_num += 1

    cleaned_reqs: Optional[List[Dict[str, Any]]] = None
    if "requirements" in data:
        if not isinstance(data["requirements"], list):
            return (None, "Requirements must be a list.")
        cleaned_reqs = []
        for req_in in data["requirements"]:
            if not isinstance(req_in, dict):
                return (None, "Each requirement entry must be an object.")
            title = _clean_text(req_in.get("title"), 180)
            description = _clean_text(req_in.get("description"), max_field_length)
            if not title or not description:
                return (None, "Every requirement must have both a title and a description.")

            classification = str(req_in.get("classification", "UNCLEAR")).upper().strip()
            if classification not in ALLOWED_CLASSIFICATIONS:
                return (None, f"Invalid classification: {classification}.")

            clar_status = str(req_in.get("clarification_status", "Pending Clarification")).strip()
            if clar_status not in ALLOWED_CLARIFICATION_STATUSES:
                return (None, f"Invalid clarification status: {clar_status}.")

            appr_status = str(req_in.get("approval_status", "Pending Review")).strip()
            if appr_status not in ALLOWED_APPROVAL_STATUSES:
                return (None, f"Invalid approval status: {appr_status}.")

            raw_id = req_in.get("id")
            if raw_id is not None and str(raw_id).isdigit() and int(raw_id) in existing_req_by_id:
                existing_r = existing_req_by_id[int(raw_id)]
                if any(r.get("id") == int(raw_id) for r in cleaned_reqs):
                    return (None, "Duplicate requirement ID.")
                interps = req_in.get("possible_interpretations")
                if isinstance(interps, list):
                    clean_interps = [_clean_text(x, 300) for x in interps if _clean_text(x, 300)]
                else:
                    clean_interps = existing_r["possible_interpretations"]

                cleaned_reqs.append(
                    {
                        "id": int(raw_id),
                        "title": title,
                        "description": description,
                        "classification": classification,
                        "possible_interpretations": clean_interps,
                        "clarification_status": clar_status,
                        "approval_status": appr_status,
                        "approver_name": _clean_text(req_in.get("approver_name", ""), 120),
                        "approval_notes": _clean_text(req_in.get("approval_notes", ""), 500),
                    }
                )
            elif req_in.get("is_new"):
                # Manual addition by user; quote must still be verified against original_request
                raw_quote = _clean_text(req_in.get("source_quote", ""), 600)
                vq, q_ver, q_stat, q_start, q_end = verify_source_quote(
                    existing["original_request"], raw_quote, classification
                )
                code = f"REQ-{next_code_num:03d}"
                next_code_num += 1
                used_codes.add(code)
                cleaned_reqs.append(
                    {
                        "is_new": True,
                        "requirement_code": code,
                        "title": title,
                        "description": description,
                        "classification": classification,
                        "source_quote": vq,
                        "quote_verified": q_ver,
                        "quote_status": q_stat,
                        "source_start": q_start,
                        "source_end": q_end,
                        "possible_interpretations": [],
                        "conflict_flag": False,
                        "clarification_status": clar_status,
                        "approval_status": appr_status,
                        "approver_name": _clean_text(req_in.get("approver_name", ""), 120),
                        "approval_notes": _clean_text(req_in.get("approval_notes", ""), 500),
                    }
                )

    cleaned_deliverables: Optional[List[Dict[str, Any]]] = None
    if "deliverables" in data:
        if not isinstance(data["deliverables"], list):
            return (None, "Deliverables must be a list.")
        cleaned_deliverables = []
        for d_in in data["deliverables"]:
            if not isinstance(d_in, dict):
                return (None, "Each deliverable must be an object.")
            desc = _clean_text(d_in.get("description"), 500)
            if not desc:
                continue
            status = _clean_text(d_in.get("status", "Confirmed Scope"), 60)
            if status not in ALLOWED_DELIVERABLE_STATUSES:
                status = "Confirmed Scope"
            cleaned_deliverables.append(
                {
                    "requirement_code": _clean_text(d_in.get("requirement_code", ""), 20).upper(),
                    "description": desc,
                    "completed": bool(d_in.get("completed", False)),
                    "status": status,
                    "dependency_note": _clean_text(d_in.get("dependency_note", ""), 400),
                }
            )

    cleaned_questions: Optional[List[Dict[str, Any]]] = None
    if "clarification_questions" in data:
        if not isinstance(data["clarification_questions"], list):
            return (None, "Clarification questions must be a list.")
        cleaned_questions = []
        for q_in in data["clarification_questions"]:
            if not isinstance(q_in, dict):
                return (None, "Each clarification question must be an object.")
            q_text = _clean_text(q_in.get("question"), 1000)
            if not q_text:
                continue
            priority = _clean_text(q_in.get("priority", "Medium"), 20)
            if priority not in ALLOWED_PRIORITIES:
                priority = "Medium"
            status = _clean_text(q_in.get("status", "Open"), 20)
            if status not in ALLOWED_QUESTION_STATUSES:
                status = "Open"
            response = _clean_text(q_in.get("response", ""), 1500)
            # Recording a customer response moves an Open/Asked question to Answered,
            # while NEVER automatically approving the linked requirement.
            if response and status in ("Open", "Asked"):
                status = "Answered"
            cleaned_questions.append(
                {
                    "requirement_code": _clean_text(q_in.get("requirement_code", ""), 20).upper(),
                    "priority": priority,
                    "id": q_in.get("id") if type(q_in.get("id")) is int else None,
                    "recorded_by": _clean_text(q_in.get("recorded_by", ""), 120),
                    "question": q_text,
                    "reason": _clean_text(q_in.get("reason", ""), 800),
                    "response": response,
                    "status": status,
                }
            )

    cleaned_conflicts = existing["conflict_notes"]
    if isinstance(data.get("conflict_notes"), list):
        cleaned_conflicts = [_clean_text(x, 500) for x in data["conflict_notes"] if _clean_text(x, 500)]

    result: Dict[str, Any] = {
        "project_name": project_name,
        "project_summary": project_summary,
        "conflict_notes": cleaned_conflicts,
        "change_summary": change_summary,
        "edited_by": _clean_text(data.get("edited_by", ""), 120),
        "change_source": _clean_text(data.get("change_source", ""), 160),
    }
    if cleaned_reqs is not None:
        result["requirements"] = cleaned_reqs
    if cleaned_deliverables is not None:
        result["deliverables"] = cleaned_deliverables
    if cleaned_questions is not None:
        result["clarification_questions"] = cleaned_questions
    return (result, None)


def build_highlighted_request_segments(
    original_request: str,
    requirements: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Split `original_request` into plain-text and highlighted source-evidence segments
    using only verified exact substring offsets. Handles overlapping spans cleanly.
    """
    spans: List[Tuple[int, int, str, str]] = []
    for req in requirements:
        if (
            req.get("quote_verified")
            and req.get("source_start") is not None
            and req.get("source_end") is not None
        ):
            s = int(req["source_start"])
            e = int(req["source_end"])
            if 0 <= s < e <= len(original_request):
                spans.append((s, e, req["requirement_code"], req["classification"]))

    if not spans:
        return [{"text": original_request, "highlighted": False}]

    # Sort by start ascending, longer spans first on tie
    spans.sort(key=lambda x: (x[0], -(x[1] - x[0])))

    segments: List[Dict[str, Any]] = []
    cursor = 0
    for start, end, code, cls in spans:
        if start < cursor:
            # Skip overlapping duplicate span to preserve exact verbatim text once
            continue
        if start > cursor:
            segments.append({"text": original_request[cursor:start], "highlighted": False})
        segments.append(
            {
                "text": original_request[start:end],
                "highlighted": True,
                "requirement_code": code,
                "classification": cls,
            }
        )
        cursor = end

    if cursor < len(original_request):
        segments.append({"text": original_request[cursor:], "highlighted": False})

    return segments
