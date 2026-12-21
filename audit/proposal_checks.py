"""Run from project root with python -m pytest audit/proposal_checks.py -q -rx.
Only temporary databases and fictional inputs.
"""
from unittest.mock import patch
from types import SimpleNamespace

import pytest
from app import create_app
from services.requirement_service import GeminiAnalysisResult
from services.ai_service import analyse_request_with_gemini, GeminiValidationError


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    app = create_app(dict(TESTING=True, DATABASE_PATH=str(tmp_path / "audit.db"),
                          SECRET_KEY="test-only", WTF_CSRF_ENABLED=False))
    with patch("services.ai_service.genai.Client", side_effect=AssertionError("offline audit")):
        with app.test_client() as c:
            yield c


def sample(c):
    url = c.post("/analyse/sample").headers["Location"]
    return url, c.get(url + "?format=json").get_json()["analysis"]


def tracking(data, key="requirements"):
    return next(r for r in data[key] if r["requirement_code"] == "REQ-005")


def save(c, url, data, note):
    payload = {k: data[k] for k in ("project_name", "project_summary", "requirements",
                                   "clarification_questions", "deliverables")}
    payload["change_summary"] = note
    return c.post(url + "/save", json=payload)


def revised(c):
    url, data = sample(c)
    tracking(data).update(description="Order-status updates only", approval_status="Approved",
                          clarification_status="Clarified", approver_name="Test reviewer")
    tracking(data, "clarification_questions").update(response="Order-status updates only")
    v2 = save(c, url, data, "Customer call").get_json()["analysis"]
    assert tracking(v2)["approval_status"] == "Approved"
    assert tracking(v2)["approver_name"] == "Test reviewer"
    tracking(v2)["description"] = "Show a live GPS map"
    result = save(c, url, v2, "Scope revised by email")
    assert result.status_code == 200
    return url, result.get_json()["analysis"]


def test_history_and_stable_links(client):
    url, data = revised(client)
    history = client.get(url + "/history?format=json").get_json()["versions"]
    assert [v["version_number"] for v in history] == [3, 2, 1]
    assert tracking(history[1]["snapshot"])["description"] == "Order-status updates only"
    assert tracking(data)["description"] == "Show a live GPS map"
    assert history[0]["change_summary"] == "Scope revised by email"
    assert tracking(data, "clarification_questions")["response"] == "Order-status updates only"
    assert tracking(data, "deliverables")["description"] == "Customer order tracking view"
    assert data["original_request"] == history[2]["snapshot"]["original_request"]


def test_edit_needs_new_approval(client):
    _, data = revised(client)
    assert tracking(data)["approval_status"] != "Approved"


def test_explicit_rejection(client):
    url, data = sample(client)
    tracking(data)["approval_status"] = "Rejected"
    result = save(client, url, data, "Customer rejected GPS")
    assert result.status_code == 200, result.get_json()


def test_no_unsupported_confirmation(client):
    fake = GeminiAnalysisResult(suggested_project_name="Shop", project_summary="Online shop",
        requirements=[dict(ref_id="R1", title="Unsupported CRM", description="Install a CRM",
                           classification="CONFIRMED", source_quote="Install a CRM")],
        conflict_notes=[], clarification_questions=[], deliverables=[])
    with patch("app.analyse_request_with_gemini", return_value=(fake, "test")):
        response = client.post("/analyse", json={"customer_request":"Build an online shop for books."})
    assert response.status_code == 201
    aid = response.get_json()["analysis_id"]
    brief = client.get(f"/api/analysis/{aid}/copy").get_json()["brief"]
    assert "Unsupported CRM" not in brief.split("## 3. Confirmed Requirements")[1].split("## 4.")[0]


def test_asked_becomes_answered(client):
    url, data = sample(client)
    tracking(data, "clarification_questions").update(status="Asked", response="Status updates only")
    result = save(client, url, data, "Call").get_json()["analysis"]
    assert tracking(result, "clarification_questions")["status"] == "Answered"


def test_no_key_new_request(client):
    response = client.post("/analyse", json={"customer_request":"Build a simple shop for my books."})
    assert response.status_code == 503
    assert not response.get_json()["ok"]
    url, data = sample(client)
    assert save(client, url, data, "Offline edit").status_code == 200


def test_malformed_and_empty_ai_output():
    with patch("services.ai_service.genai.Client") as sdk:
        create = sdk.return_value.__enter__.return_value.interactions.create
        for raw in ["", "not JSON", '{"requirements":[]}']:
            create.return_value = SimpleNamespace(output_text=raw)
            with pytest.raises(GeminiValidationError):
                analyse_request_with_gemini("Build an online shop.", api_key="dummy", fallback_models=[])


def test_priorities_and_evidence(client):
    _, data = sample(client)
    codes = [r["requirement_code"] for r in data["requirements"]]
    assert len(set(codes)) == len(codes) == 8
    ranks = [("High", "Medium", "Low").index(q["priority"]) for q in data["clarification_questions"]]
    assert ranks == sorted(ranks)
    assert all(q["requirement_code"] in codes for q in data["clarification_questions"])
    for r in data["requirements"]:
        if r["classification"] == "MISSING":
            assert not r["source_quote"]
        else:
            assert r["quote_verified"] and r["source_quote"] in data["original_request"]


def test_change_impact(client):
    url, data = sample(client)
    tracking(data).update(description="Status updates", approval_status="Approved")
    tracking(data, "deliverables").update(completed=True, status="Completed", dependency_note="")
    v2 = save(client, url, data, "Status updates delivered").get_json()["analysis"]
    before = tracking(v2, "deliverables")
    tracking(v2)["description"] = "Add a live GPS map for the courier"
    reply = save(client, url, v2, "New scope").get_json()
    after = tracking(reply["analysis"], "deliverables")
    assert any(before[k] != after[k] for k in ("completed", "dependency_note", "status")) or reply.get("impact")


def test_clarification_audit_fields(client):
    _, data = revised(client)
    answer = tracking(data, "clarification_questions")
    assert answer.get("response_date") and answer.get("recorded_by")


def test_manual_without_ai(client):
    for body in ({}, {"project_name": "Shop", "customer_request": "Simple shop"}):
        response = client.post("/analyse/manual", data=body)
        assert response.status_code == 302
        url = response.headers["Location"]
        assert client.get(url).status_code == 200
        project = client.get(url + "?format=json").get_json()["analysis"]
        assert project["model_used"] == "manual" and project["requirements"] == []
        assert project["original_request"] == body.get("customer_request", "")
        project["requirements"].append(dict(is_new=True, title="Catalog", description="Browse"))
        assert save(client, url, project, "Manual scope").get_json()["analysis"]["requirements"][0]["requirement_code"] == "REQ-001"


def test_decision_and_response_history(client):
    url, data = sample(client)
    tracking(data).update(approval_status="Approved", approver_name="Robin", approval_notes="Agreed by email")
    tracking(data, "clarification_questions").update(response="Status only", recorded_by="Sam")
    saved = save(client, url, data, "Accepted").get_json()["analysis"]
    assert tracking(saved)["decision_date"]
    assert tracking(saved, "clarification_questions")["recorded_by"] == "Sam"
    tracking(saved).update(approval_status="Rejected", approval_notes="Outside scope")
    result = save(client, url, saved, "Declined").get_json()
    assert tracking(result["analysis"])["approval_status"] == "Rejected"
    assert tracking(result["analysis"])["approver_name"] == ""
    for output in result["copy_payload"].values():
        assert "REQ-005" not in output
    assert client.get(url + "/export").data.startswith(b"%PDF")
    history = client.get(url + "/history").data
    for text in (b"Compare requirements", b"Agreed by email", b"Outside scope", b"Sam"):
        assert text in history
