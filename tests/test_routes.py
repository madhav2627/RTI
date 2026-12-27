"""End-to-end Flask route, security, resilience, and template tests for RTI.

Gemini API calls are mocked only at the service/SDK boundary so routes, CSRF,
rate limiting, owner isolation, Pydantic validation, exact quote checks, SQLite
persistence, editing, versioning, copy text, security headers, and PDF export
run for real.
"""

import json
import re
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app import create_app
from services.ai_service import GeminiServiceError, analyse_request_with_gemini
from services.requirement_service import GeminiAnalysisResult


@pytest.fixture()
def app_and_client(route_db):
    db_path = route_db
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "DATABASE_PATH": db_path,
            "SECRET_KEY": "test-secret-key",
        }
    )
    with app.test_client() as test_client:
        yield app, test_client


@pytest.fixture()
def client(app_and_client):
    _, test_client = app_and_client
    return test_client


def _mock_valid_json_text() -> str:
    return json.dumps(
        {
            "suggested_project_name": "Demo Project",
            "project_summary": "A test summary grounded in the request.",
            "conflict_notes": [],
            "requirements": [
                {
                    "ref_id": "R1",
                    "title": "User login",
                    "description": "Users can sign in.",
                    "classification": "CONFIRMED",
                    "source_quote": "user login",
                    "possible_interpretations": [],
                    "conflict_flag": False,
                }
            ],
            "clarification_questions": [],
            "deliverables": [],
        }
    )


def test_landing_and_workspace_load_without_login_and_set_security_headers(client):
    landing_resp = client.get("/")
    assert landing_resp.status_code == 200
    landing_body = landing_resp.get_data(as_text=True)
    assert "RTI" in landing_body
    assert "From client chats" in landing_body
    assert "clear briefs." in landing_body
    assert "Try sample brief" in landing_body
    assert 'action="/analyse/sample"' in landing_body
    assert "horizon.png" in landing_body
    assert "Next example" in landing_body
    assert "rti_ring_3d.js" not in landing_body
    assert "/workspace" in landing_body
    assert "id=\"faq\"" in landing_body
    assert "15\u201315,000 characters" in landing_body
    assert "<strong>01</strong> Paste" in landing_body
    assert "<strong>03</strong> Approve" in landing_body
    assert landing_resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert landing_resp.headers.get("X-Frame-Options") == "DENY"
    assert "Content-Security-Policy" in landing_resp.headers
    set_cookie = landing_resp.headers.get("Set-Cookie", "")
    assert "rti_owner=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=Lax" in set_cookie

    ws_resp = client.get("/workspace")
    assert ws_resp.status_code == 200
    ws_body = ws_resp.get_data(as_text=True)
    assert "RTI" in ws_body
    assert "Gemini" in ws_body
    assert "Privacy notice" in ws_body
    assert "noindex" in ws_body
    assert ws_resp.headers.get("Cache-Control") == "no-store"
    assert ws_resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert ws_resp.headers.get("X-Frame-Options") == "DENY"
    assert "Content-Security-Policy" in ws_resp.headers


def test_workspace_banner_visibility_matches_api_key_state(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    no_key_html = client.get("/workspace").get_data(as_text=True)
    assert "rti-status-banner" in no_key_html
    assert "Open sample brief" in no_key_html
    assert 'id="openSampleBtn"' in no_key_html
    assert 'class="studio-action" hidden disabled' in no_key_html
    assert 'id="textFile"' in no_key_html
    assert 'id="undoInsert"' in no_key_html
    assert no_key_html.count("data-sample-text=") == 4
    assert "GEMINI_API_KEY" not in no_key_html
    assert ".env" not in no_key_html

    monkeypatch.setenv("GEMINI_API_KEY", "test-configured-key-placeholder")
    with_key_html = client.get("/workspace").get_data(as_text=True)
    assert "rti-status-banner" not in with_key_html
    assert 'id="analyseBtn"' in with_key_html
    assert 'class="studio-action" hidden disabled' not in with_key_html
    assert with_key_html.count('id="openSampleBtn"') == 1


def test_empty_and_short_requests_do_not_call_gemini(client):
    with patch("app.analyse_request_with_gemini") as mock_ai:
        resp_empty = client.post(
            "/analyse",
            json={"project_name": "Empty", "customer_request": "   "},
            headers={"Accept": "application/json"},
        )
        assert resp_empty.status_code == 400
        assert resp_empty.get_json()["ok"] is False

        resp_short = client.post(
            "/analyse",
            data={"project_name": "Short", "customer_request": "Build app"},
        )
        assert resp_short.status_code == 400
        assert "too short" in resp_short.get_data(as_text=True).lower()
        mock_ai.assert_not_called()


def test_gemini_api_failure_returns_friendly_error_and_preserves_input(client):
    req_text = "Build a delivery application where users can order food and track delivery."
    with patch(
        "app.analyse_request_with_gemini",
        side_effect=GeminiServiceError("Live AI analysis is temporarily unavailable. Please try again."),
    ):
        resp_html = client.post(
            "/analyse",
            data={"project_name": "Food App", "customer_request": req_text},
        )
        assert resp_html.status_code == 502
        html = resp_html.get_data(as_text=True)
        assert "temporarily unavailable" in html.lower()
        assert req_text in html
        assert "REQ-001" not in html

        resp_json = client.post(
            "/analyse",
            json={"project_name": "Food App", "customer_request": req_text},
        )
        assert resp_json.status_code == 502
        assert resp_json.get_json()["ok"] is False


def test_sample_brief_works_with_no_api_key(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    resp = client.post("/analyse/sample", follow_redirects=False)
    assert resp.status_code == 302
    target = resp.headers["Location"]

    page = client.get(target)
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Sample" in html
    assert "Conflict detected" in html
    assert "Verified verbatim source" in html
    assert "pill-sample" in html

    # Saved page shows browser-only notice and Sample badge
    saved_html = client.get("/saved").get_data(as_text=True)
    assert "this browser only" in saved_html
    assert "pill-sample" in saved_html


def test_owner_isolation_blocks_cross_browser_access(app_and_client):
    app, _ = app_and_client
    client_a = app.test_client()
    client_b = app.test_client()

    create_resp = client_a.post(
        "/analyse/sample",
        headers={"Accept": "application/json"},
    )
    assert create_resp.status_code == 201
    aid = create_resp.get_json()["analysis_id"]

    # Owner A sees their own brief
    assert client_a.get(f"/analysis/{aid}").status_code == 200
    assert "Online Clothing Store" in client_a.get("/saved").get_data(as_text=True)

    # Owner B gets 404 everywhere and cannot list Owner A's brief
    assert client_b.get(f"/analysis/{aid}").status_code == 404
    assert client_b.get(f"/analysis/{aid}?format=json").status_code == 404
    assert client_b.get(f"/analysis/{aid}/history").status_code == 404
    assert client_b.get(f"/api/analysis/{aid}/copy").status_code == 404
    assert client_b.post(f"/analysis/{aid}/save", json={"project_name": "Hijack"}).status_code == 404
    assert client_b.post(f"/api/analysis/{aid}/deliverables", json={"deliverable_id": 1, "completed": True}).status_code == 404
    assert client_b.post(f"/analysis/{aid}/export").status_code == 404
    assert client_b.get(f"/analysis/{aid}/export").status_code == 404
    assert client_b.post(f"/analysis/{aid}/delete").status_code == 404
    assert "Online Clothing Store" not in client_b.get("/saved").get_data(as_text=True)


def test_rate_limiting_enforced_when_enabled(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "RATELIMIT_ENABLED": True,
            "RATELIMIT_ANALYSE": "2 per minute",
            "DATABASE_PATH": str(tmp_path / "limit.db"),
            "SECRET_KEY": "limit-secret",
        }
    )
    with app.test_client() as c:
        assert c.post("/analyse", json={"customer_request": "short"}).status_code == 400
        assert c.post("/analyse", json={"customer_request": "short"}).status_code == 400

        resp_json = c.post("/analyse", json={"customer_request": "short"})
        assert resp_json.status_code == 429
        assert resp_json.get_json()["ok"] is False
        assert "too many requests" in resp_json.get_json()["error"].lower()

        resp_html = c.post("/analyse", data={"customer_request": "short"})
        assert resp_html.status_code == 429
        assert "going a bit fast" in resp_html.get_data(as_text=True).lower()


def test_csrf_rejects_post_without_token_and_accepts_valid_token(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": True,
            "DATABASE_PATH": str(tmp_path / "csrf.db"),
            "SECRET_KEY": "csrf-secret",
        }
    )
    with app.test_client() as c:
        blocked = c.post("/analyse/sample", headers={"Accept": "application/json"})
        assert blocked.status_code == 400
        assert "session expired" in blocked.get_json()["error"].lower()

        blocked_html = c.post("/analyse/sample")
        assert blocked_html.status_code == 400
        assert "session expired" in blocked_html.get_data(as_text=True).lower()

        ws_html = c.get("/workspace").get_data(as_text=True)
        match = re.search(r'name="csrf-token"\s+content="([^"]+)"', ws_html)
        assert match is not None
        token = match.group(1)

        ok_resp = c.post(
            "/analyse/sample",
            headers={"X-CSRFToken": token, "Accept": "application/json"},
        )
        assert ok_resp.status_code == 201
        assert ok_resp.get_json()["ok"] is True


def test_ai_service_fallback_model_and_transient_retry():
    class FakeStatusError(Exception):
        def __init__(self, msg, code):
            super().__init__(msg)
            self.code = code

    calls = []

    class FakeClientFallback:
        def __init__(self, api_key, http_options=None):
            self.interactions = SimpleNamespace(create=self._create)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def _create(self, **kwargs):
            calls.append(kwargs["model"])
            if kwargs["model"] == "primary-model":
                raise FakeStatusError("model not found", 404)
            return SimpleNamespace(output_text=_mock_valid_json_text())

    with patch("services.ai_service.genai.Client", FakeClientFallback):
        result, model_used = analyse_request_with_gemini(
            "Build a portal with user login.",
            api_key="dummy-key",
            model_name="primary-model",
            fallback_models=["fallback-model"],
            retry_delay_seconds=0.0,
        )
    assert model_used == "fallback-model"
    assert calls == ["primary-model", "fallback-model"]
    assert result.requirements[0].title == "User login"

    retry_calls = []

    class FakeClientRetry:
        def __init__(self, api_key, http_options=None):
            self.interactions = SimpleNamespace(create=self._create)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def _create(self, **kwargs):
            retry_calls.append(kwargs["model"])
            if len(retry_calls) == 1:
                raise TimeoutError("request timed out")
            return SimpleNamespace(output_text=_mock_valid_json_text())

    with patch("services.ai_service.genai.Client", FakeClientRetry):
        result2, model_used2 = analyse_request_with_gemini(
            "Build a portal with user login.",
            api_key="dummy-key",
            model_name="primary-model",
            fallback_models=[],
            retry_delay_seconds=0.0,
        )
    assert model_used2 == "primary-model"
    assert len(retry_calls) == 2
    assert result2.requirements[0].title == "User login"


def test_vague_request_full_workflow_edit_copy_history_pdf_and_delete(client):
    req_text = "Build a delivery application where users can order food and track delivery."
    mock_extraction = GeminiAnalysisResult(
        suggested_project_name="Food Delivery App",
        project_summary="Food ordering app with undefined tracking method and missing payment details.",
        conflict_notes=[],
        requirements=[
            {
                "ref_id": "R1",
                "title": "Food ordering",
                "description": "Users must be able to order food.",
                "classification": "CONFIRMED",
                "source_quote": "order food",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
            {
                "ref_id": "R2",
                "title": "Delivery tracking",
                "description": "Type of delivery tracking is unspecified.",
                "classification": "UNCLEAR",
                "source_quote": "track delivery",
                "possible_interpretations": ["Order-status updates", "Live GPS tracking"],
                "conflict_flag": False,
            },
            {
                "ref_id": "R3",
                "title": "Payment gateway",
                "description": "Payment method is not mentioned.",
                "classification": "MISSING",
                "source_quote": "",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
        ],
        clarification_questions=[
            {
                "requirement_ref": "R2",
                "priority": "High",
                "question": "Do customers need basic order-status updates or live GPS tracking?",
                "reason": "The request does not define the tracking experience.",
            }
        ],
        deliverables=[
            {
                "requirement_ref": "R1",
                "description": "Customer food ordering flow",
                "dependency_note": "",
            },
            {
                "requirement_ref": "R2",
                "description": "Delivery tracking feature",
                "dependency_note": "Clarify order-status vs live GPS.",
            },
        ],
    )

    with patch("app.analyse_request_with_gemini", return_value=(mock_extraction, "gemini-3.8-flash")):
        resp = client.post(
            "/analyse",
            json={"project_name": "", "customer_request": req_text},
        )
    assert resp.status_code == 201
    created = resp.get_json()
    aid = created["analysis_id"]
    assert created["redirect_url"] == f"/analysis/{aid}"

    page = client.get(f"/analysis/{aid}")
    assert page.status_code == 200
    assert page.headers.get("Cache-Control") == "no-store"
    html = page.get_data(as_text=True)
    assert "REQ-001" in html
    assert "REQ-002" in html
    assert "REQ-003" in html
    assert "order food" in html
    assert "track delivery" in html
    assert "Verified verbatim source" in html
    assert "No source wording provided" in html
    assert "miniSummaryBar" in html
    assert html.count('class="req-disclosure"') == 3
    assert 'class="req-caption"' in html
    assert '<select id="reqFilterBar"' in html
    assert 'aria-label="More actions"' in html
    assert 'class="kpi-tile' not in html
    assert "noindex" in html

    data = client.get(f"/analysis/{aid}?format=json").get_json()["analysis"]
    d_id = data["deliverables"][0]["id"]

    toggle_resp = client.post(
        f"/api/analysis/{aid}/deliverables",
        json={"deliverable_id": d_id, "completed": True, "base_version": data["current_version"]},
    )
    assert toggle_resp.status_code == 200
    assert toggle_resp.get_json()["counts"]["deliverables_completed"] == 1

    with patch("app.analyse_request_with_gemini") as mock_ai:
        save_resp = client.post(
            f"/analysis/{aid}/save",
            json={
                "base_version": toggle_resp.get_json()["current_version"],
                "project_name": "QuickBite Food Delivery",
                "project_summary": "Updated overview after discovery call.",
                "change_summary": "Added tracking clarification note",
                "requirements": [
                    {
                        "id": r["id"],
                        "title": r["title"],
                        "description": r["description"] + (" (Confirmed order-status updates)" if r["requirement_code"] == "REQ-002" else ""),
                        "classification": r["classification"],
                        "clarification_status": "Clarified" if r["requirement_code"] == "REQ-002" else r["clarification_status"],
                        "approval_status": r["approval_status"],
                    }
                    for r in data["requirements"]
                ],
                "clarification_questions": [
                    {
                        "requirement_code": "REQ-002",
                        "priority": "High",
                        "question": "Do customers need basic order-status updates or live GPS tracking?",
                        "reason": "The request does not define the tracking experience.",
                        "response": "Order-status updates for MVP.",
                        "status": "Open",
                    }
                ],
                "deliverables": [
                    {
                        "requirement_code": d["requirement_code"],
                        "description": d["description"],
                        "completed": d["id"] == d_id,
                        "status": d["status"],
                        "dependency_note": d["dependency_note"],
                    }
                    for d in data["deliverables"]
                ],
            },
        )
        mock_ai.assert_not_called()

    assert save_resp.status_code == 200
    saved_json = save_resp.get_json()
    assert saved_json["analysis"]["current_version"] == 3
    assert "QuickBite Food Delivery" in saved_json["copy_payload"]["brief"]
    assert "Order-status updates for MVP." in saved_json["copy_payload"]["questions"]
    assert "[x] Customer food ordering flow" in saved_json["copy_payload"]["deliverables"]

    copy_resp = client.get(f"/api/analysis/{aid}/copy")
    assert copy_resp.status_code == 200
    assert "QuickBite Food Delivery" in copy_resp.get_json()["brief"]

    hist_resp = client.get(f"/analysis/{aid}/history")
    assert hist_resp.status_code == 200
    hist_html = hist_resp.get_data(as_text=True)
    assert "v3" in hist_html and "v2" in hist_html and "v1" in hist_html
    assert "Added tracking clarification note" in hist_html

    saved_page = client.get("/saved")
    assert saved_page.status_code == 200
    assert "QuickBite Food Delivery" in saved_page.get_data(as_text=True)

    pdf_resp = client.post(f"/analysis/{aid}/export")
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    assert pdf_resp.headers.get("Cache-Control") == "no-store"
    assert pdf_resp.data.startswith(b"%PDF-")
    assert len(pdf_resp.data) > 1500

    del_resp = client.post(f"/analysis/{aid}/delete", json={})
    assert del_resp.status_code == 200
    assert client.get(f"/analysis/{aid}").status_code == 404


def test_fabricated_quote_never_shown_as_verified_evidence(client):
    req_text = "Create a website for my business."
    mock_extraction = GeminiAnalysisResult(
        suggested_project_name="Business Website",
        project_summary="Very short request lacking features, pages, audience, and deadline.",
        conflict_notes=[],
        requirements=[
            {
                "ref_id": "R1",
                "title": "Hallucinated CRM",
                "description": "Claims customer requested Salesforce CRM.",
                "classification": "CONFIRMED",
                "source_quote": "integrate with Salesforce CRM",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
            {
                "ref_id": "R2",
                "title": "Target audience",
                "description": "Target users and business type are not specified.",
                "classification": "MISSING",
                "source_quote": "",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
        ],
        clarification_questions=[
            {
                "requirement_ref": "R2",
                "priority": "High",
                "question": "What does your business offer and who are your primary visitors?",
                "reason": "Defines structure, content, and functionality.",
            }
        ],
        deliverables=[],
    )

    with patch("app.analyse_request_with_gemini", return_value=(mock_extraction, "gemini-3.8-flash")):
        resp = client.post("/analyse", json={"customer_request": req_text})
    aid = resp.get_json()["analysis_id"]

    page_html = client.get(f"/analysis/{aid}").get_data(as_text=True)
    assert "integrate with Salesforce CRM" not in page_html
    assert "Unverified wording" in page_html
    assert "could not be found exactly" in page_html.lower()
    assert "Verified verbatim source" not in page_html


def test_contradictory_request_flags_conflict_clearly(client):
    req_text = "Make the website public, but only registered users should be able to access any page."
    mock_extraction = GeminiAnalysisResult(
        suggested_project_name="Website Access Control",
        project_summary="Request contains an access-rule conflict between public access and login-only pages.",
        conflict_notes=[
            "The request asks for a public website while simultaneously restricting every page to registered users."
        ],
        requirements=[
            {
                "ref_id": "R1",
                "title": "Public vs login-only access",
                "description": "Access rule is contradictory and must be clarified.",
                "classification": "UNCLEAR",
                "source_quote": "Make the website public, but only registered users should be able to access any page.",
                "possible_interpretations": [
                    "Public landing pages with login required for member features",
                    "Completely private portal requiring login for every page",
                ],
                "conflict_flag": True,
            }
        ],
        clarification_questions=[
            {
                "requirement_ref": "R1",
                "priority": "High",
                "question": "Which pages should be visible publicly without signing in, and which require login?",
                "reason": "Resolves the direct contradiction in access rules.",
            }
        ],
        deliverables=[],
    )

    with patch("app.analyse_request_with_gemini", return_value=(mock_extraction, "gemini-3.8-flash")):
        resp = client.post("/analyse", json={"customer_request": req_text})
    aid = resp.get_json()["analysis_id"]

    html = client.get(f"/analysis/{aid}").get_data(as_text=True)
    assert "Conflict detected" in html
    assert "Jump to conflicting items" in html
    assert "Conflict Flag" in html
    assert "Public landing pages" in html


def test_health_endpoint_shape_and_never_leaks_secrets_or_model(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-do-not-leak-value")
    resp = client.get("/health")
    assert resp.status_code == 200
    raw = resp.get_data(as_text=True)
    assert "super-secret-do-not-leak-value" not in raw
    payload = resp.get_json()
    assert payload["status"] == "ok"
    assert payload["app"] == "RTI"
    assert payload["db"] == "ok"
    assert payload["gemini_configured"] is True
    assert "model" not in payload


def test_detailed_bookstore_and_xss_escaping_and_manual_requirement_addition(client):
    req_text = (
        "Create an online bookstore. Users can register, log in, browse books, "
        "search by title, add books to the cart, pay using UPI and receive email "
        "order confirmation. Admins can add, edit and remove books. <script>alert(1)</script>"
    )
    mock_extraction = GeminiAnalysisResult(
        suggested_project_name="Online Bookstore",
        project_summary="Full online bookstore with UPI payments and admin book catalog management.",
        conflict_notes=[],
        requirements=[
            {
                "ref_id": "R1",
                "title": "UPI Payment",
                "description": "Users can pay using UPI.",
                "classification": "CONFIRMED",
                "source_quote": "pay using UPI",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
            {
                "ref_id": "R2",
                "title": "Admin Catalog Management",
                "description": "Admins can add, edit, and remove books.",
                "classification": "CONFIRMED",
                "source_quote": "Admins can add, edit and remove books.",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
            {
                "ref_id": "R3",
                "title": "Delivery & Refund Policy",
                "description": "Shipping charges, delivery timelines, and refund rules are unspecified.",
                "classification": "MISSING",
                "source_quote": "",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
        ],
        clarification_questions=[
            {
                "requirement_ref": "R3",
                "priority": "Medium",
                "question": "What are the delivery charges, timelines, and refund rules?",
                "reason": "Needed before checkout and policy pages can be finalized.",
            }
        ],
        deliverables=[
            {
                "requirement_ref": "R1",
                "description": "UPI payment integration",
                "dependency_note": "",
            },
            {
                "requirement_ref": "R2",
                "description": "Admin book CRUD panel",
                "dependency_note": "",
            },
        ],
    )

    with patch("app.analyse_request_with_gemini", return_value=(mock_extraction, "gemini-3.8-flash")):
        resp = client.post("/analyse", json={"customer_request": req_text})
    aid = resp.get_json()["analysis_id"]

    html = client.get(f"/analysis/{aid}").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "pay using UPI" in html
    assert "Admins can add, edit and remove books." in html

    data = client.get(f"/analysis/{aid}?format=json").get_json()["analysis"]
    save_resp = client.post(
        f"/analysis/{aid}/save",
        json={
            "project_name": data["project_name"],
            "project_summary": data["project_summary"],
            "base_version": data["current_version"],
            "change_summary": "Added manual requirement",
            "requirements": [
                {
                    "id": r["id"],
                    "title": r["title"],
                    "description": r["description"],
                    "classification": r["classification"],
                    "clarification_status": r["clarification_status"],
                    "approval_status": r["approval_status"],
                }
                for r in data["requirements"]
            ]
            + [
                {
                    "is_new": True,
                    "title": "Mobile App",
                    "description": "Check if an Android app is needed.",
                    "classification": "UNCLEAR",
                    "source_quote": "build a native Android app",
                    "clarification_status": "Pending Clarification",
                    "approval_status": "Needs Clarification",
                }
            ],
        },
    )
    assert save_resp.status_code == 200
    saved_reqs = save_resp.get_json()["analysis"]["requirements"]
    manual_req = [r for r in saved_reqs if r["title"] == "Mobile App"][0]
    assert manual_req["requirement_code"] == "REQ-004"
    assert manual_req["quote_verified"] is False
    assert manual_req["source_quote"] == ""
    assert manual_req["quote_status"] == "unverified"

    # Missing ID returns 404 glass error page with both recovery actions
    err_page = client.get("/analysis/999999")
    assert err_page.status_code == 404
    err_html = err_page.get_data(as_text=True)
    assert "Back to workspace" in err_html
    assert "Open sample brief" in err_html
    assert client.get("/analysis/999999?format=json").status_code == 404


def test_real_ai_service_missing_key_raises_config_error(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    from services.ai_service import GeminiConfigError

    with pytest.raises(GeminiConfigError):
        analyse_request_with_gemini("Build an e-commerce website with login and checkout.")


def test_thinking_level_is_scoped_to_supported_model(monkeypatch):
    from services.ai_service import _call_model_once, Config

    monkeypatch.setattr(Config, "GEMINI_THINKING_LEVEL", "low")
    client = SimpleNamespace(interactions=SimpleNamespace(create=lambda **kwargs: kwargs))
    for name in ("gemini-3.8-flash", "models/gemini-3.8-flash"):
        request = _call_model_once(client, name, "test", {})
        assert request["generation_config"]["thinking_level"] == "low"
    other = _call_model_once(client, "other-model", "test", {})
    assert "thinking_level" not in other["generation_config"]
    monkeypatch.setattr(Config, "GEMINI_THINKING_LEVEL", "medium")
    request = _call_model_once(client, "gemini-3.8-flash", "test", {})
    assert request["generation_config"]["thinking_level"] == "medium"


def test_fast_model_compact_response_and_shared_budget(monkeypatch):
    from config import Config
    from services.requirement_service import build_traceable_analysis

    monkeypatch.setattr(Config, "GEMINI_TIMEOUT_SECONDS", 25)
    monkeypatch.setattr(Config, "GEMINI_THINKING_LEVEL", "low")
    compact = {
        "project_summary": "Tracking needs clarification.",
        "requirements": [{"id": "R1", "title": "Tracking", "text": "Track orders",
                          "kind": "UNCLEAR", "quote": "Track orders", "conflict": True,
                          "options": ["GPS", "Status"]}],
        "clarification_questions": [{"ref": "R1", "priority": "High", "question": "Use GPS?",
                                     "reason": "Resolve conflicting scope"}],
        "deliverables": [{"ref": "R1", "text": "Tracking view", "depends": "Tracking choice"}],
        "conflict_notes": ["Tracking conflict"],
    }
    with patch("services.ai_service.genai.Client") as sdk, patch("services.ai_service.time") as clock:
        clock.monotonic.side_effect = [0, 1, 4]
        create = sdk.return_value.__enter__.return_value.interactions.create
        create.side_effect = [Exception("model not found"), SimpleNamespace(output_text=json.dumps(compact))]
        result, model = analyse_request_with_gemini("Track orders", api_key="dummy",
            model_name="gemini-3.5-flash-lite", fallback_models=["gemini-4-hydrogen"])
        assert sdk.call_args.kwargs["http_options"]["retry_options"]["attempts"] == 1
        primary, fallback = [call.kwargs for call in create.call_args_list]
        assert "thinking_level" not in primary["generation_config"]
        assert fallback["generation_config"]["thinking_level"] == "low"
        assert [primary["timeout"], fallback["timeout"]] == [12, 21]
        assert "quote" in primary["response_format"]["schema"]["$defs"]["ExtractedRequirement"]["properties"]
    analysis = build_traceable_analysis("Track orders", "", result, model)
    req = analysis["requirements"][0]
    assert req["quote_verified"] and req["conflict_flag"]
    assert req["possible_interpretations"] == ["GPS", "Status"]
    for key in ("clarification_questions", "deliverables"):
        assert analysis[key][0]["requirement_code"] == req["requirement_code"]


def test_slow_timeout_is_not_retried_after_budget(monkeypatch):
    from config import Config
    monkeypatch.setattr(Config, "GEMINI_TIMEOUT_SECONDS", 25)
    with patch("services.ai_service.genai.Client") as sdk, patch("services.ai_service.time") as clock:
        clock.monotonic.side_effect = [0, 1, 26]
        create = sdk.return_value.__enter__.return_value.interactions.create
        create.side_effect = TimeoutError("timed out")
        with pytest.raises(GeminiServiceError, match="timed out"):
            analyse_request_with_gemini("Track orders", api_key="dummy", fallback_models=[])
        assert create.call_count == 1
