"""Round 3 retry/concurrency regressions. Routes exercise SQLite or isolated PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event
from unittest.mock import patch
from types import SimpleNamespace

import pytest

from app import create_app
from config import Config
from database.db import get_analysis, get_connection, init_db, list_analyses
from services.ai_service import analyse_request_with_gemini, GeminiServiceError
from services.reliability import claim_brief, finish_brief, abandon_brief, shared_ai_quota
from services.requirement_service import GeminiAnalysisResult
from tests.test_routes import _mock_valid_json_text

TEXT = "Build a customer portal with user login and a way to manage orders."
NONCE = "test-submission-000000000001"
HEADERS = {"Accept": "application/json"}


def make_app(path, **extra):
    return create_app(dict(TESTING=True, SECRET_KEY="reliability-test",
                           DATABASE_PATH=path, WTF_CSRF_ENABLED=False, **extra))


def sample(client, nonce=None):
    payload = {"submission_id": nonce} if nonce else {}
    return client.post("/analyse/sample", json=payload, headers=HEADERS)


def ai_request(client, nonce=NONCE):
    return client.post("/analyse", json={"project_name": "Fictional QA", "customer_request": TEXT,
                                         "submission_id": nonce})


def fake_extraction():
    return GeminiAnalysisResult.model_validate_json(_mock_valid_json_text()), "mock-model"


def test_sample_and_manual_replays_are_idempotent(route_db):
    app = make_app(route_db)
    with app.test_client() as c:
        first = sample(c)
        second = sample(c)
        assert first.status_code == 201 and second.status_code == 200
        assert first.json["analysis_id"] == second.json["analysis_id"]
        assert second.json["replayed"] is True
        explicit = sample(c, NONCE)
        replay = sample(c, NONCE)
        assert explicit.status_code == 201 and replay.status_code == 200
        assert explicit.json["analysis_id"] == replay.json["analysis_id"]
        assert explicit.json["analysis_id"] != first.json["analysis_id"]
        manual = {"project_name": "Manual", "customer_request": "Fictional manual brief"}
        a = c.post("/analyse/manual", json=manual)
        b = c.post("/analyse/manual", json=manual)
        assert a.status_code == 201 and b.status_code == 200
        assert a.json["analysis_id"] == b.json["analysis_id"]
        mismatch = c.post("/analyse/manual", json={**manual, "submission_id": NONCE})
        assert mismatch.status_code == 409
        assert c.post("/analyse/manual", json={**manual, "submission_id": "bad"}).status_code == 400
    with app.test_client() as another:
        assert sample(another, NONCE).json["analysis_id"] != explicit.json["analysis_id"]


def test_concurrent_ai_retry_across_two_app_instances(route_db):
    app1, app2 = make_app(route_db), make_app(route_db)
    a, b = app1.test_client(), app2.test_client()
    a.get("/workspace")
    token = a.get_cookie(Config.OWNER_COOKIE_NAME).value
    b.set_cookie(Config.OWNER_COOKIE_NAME, token)
    started, release = Event(), Event()

    def delayed(_text):
        started.set()
        assert release.wait(6)
        return fake_extraction()

    with patch("app.analyse_request_with_gemini", side_effect=delayed) as model:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(ai_request, a)
            try:
                assert started.wait(5)
                pending = ai_request(b)
                assert pending.status_code == 409
                assert "already being processed" in pending.json["error"]
            finally:
                release.set()
            first = future.result(timeout=10)
        replay = ai_request(b)
        assert first.status_code == 201 and replay.status_code == 200
        assert replay.json["analysis_id"] == first.json["analysis_id"]
        assert model.call_count == 1
    assert len(list_analyses(route_db, token)) == 1


def test_ai_failure_releases_lease_and_recovers_same_request(route_db):
    app = make_app(route_db)
    with app.test_client() as c:
        with patch("app.analyse_request_with_gemini",
                   side_effect=[GeminiServiceError("Temporary provider outage"), fake_extraction()]) as model:
            bad = ai_request(c)
            assert bad.status_code == 502
            ok = ai_request(c)
            assert ok.status_code == 201
            replay = ai_request(c)
            assert replay.status_code == 200 and replay.json["analysis_id"] == ok.json["analysis_id"]
            assert model.call_count == 2


def test_abandoned_lease_cannot_write_after_reclaim(route_db):
    init_db(route_db)
    owner = "test-owner"
    one = claim_brief(route_db, owner, "manual", "x", "text", NONCE, now=100)
    two = claim_brief(route_db, owner, "manual", "x", "text", NONCE, now=191)
    assert one.status == two.status == "new" and one.lease != two.lease
    payload = {"project_name": "x", "original_request": "text", "model_used": "manual"}
    assert finish_brief(route_db, one, owner, payload, now=192) is None
    abandon_brief(route_db, one)
    assert finish_brief(route_db, two, owner, payload, now=192) is not None


def test_shared_rolling_rate_limit_across_app_instances(route_db):
    app1 = make_app(route_db, RATELIMIT_ENABLED=True, RATELIMIT_ANALYSE="2 per minute",
                    RATELIMIT_AI_GLOBAL="10 per hour")
    app2 = make_app(route_db, RATELIMIT_ENABLED=True, RATELIMIT_ANALYSE="2 per minute",
                    RATELIMIT_AI_GLOBAL="10 per hour")
    a, b = app1.test_client(), app2.test_client()
    a.get("/workspace")
    b.set_cookie(Config.OWNER_COOKIE_NAME, a.get_cookie(Config.OWNER_COOKIE_NAME).value)
    with patch("app.analyse_request_with_gemini", return_value=fake_extraction()) as model:
        assert ai_request(a).status_code == 201
        assert ai_request(b).status_code == 200  # replay does not spend quota
        assert ai_request(b, "test-submission-000000000002").status_code == 201
        limited = ai_request(a, "test-submission-000000000003")
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) > 0
        assert model.call_count == 2
    assert sample(a).status_code == 201  # offline sample remains available


def test_global_quota_applies_across_owners_and_ips(route_db):
    init_db(route_db)
    opts = dict(user_limits="8 per minute", global_limits="2 per minute")
    assert shared_ai_quota(route_db, "a", "ip1", **opts, now=100) == 0
    assert shared_ai_quota(route_db, "b", "ip2", **opts, now=101) == 0
    assert shared_ai_quota(route_db, "c", "ip3", **opts, now=102) == 58
    assert shared_ai_quota(route_db, "c", "ip3", **opts, now=160) == 0


def test_deliverable_update_versions_and_prevents_stale_save(route_db):
    app = make_app(route_db)
    with app.test_client() as c:
        aid = sample(c).json["analysis_id"]
        analysis = c.get(f"/analysis/{aid}?format=json").json["analysis"]
        did = analysis["deliverables"][0]["id"]
        path = f"/api/analysis/{aid}/deliverables"
        update = {"deliverable_id": did, "completed": True, "base_version": 1}
        first = c.post(path, json=update)
        assert first.status_code == 200 and first.json["current_version"] == 2
        assert c.post(path, json=update).status_code == 409
        assert c.post(path, json={**update, "base_version": 2}).json["current_version"] == 2
        stale = c.post(f"/analysis/{aid}/save", json={"project_name": "Old version", "base_version": 1})
        assert stale.status_code == 409
        assert c.post(f"/analysis/{aid}/save", json={"project_name": "Missing base version"}).status_code == 400
        refreshed = c.get(f"/analysis/{aid}?format=json").json["analysis"]
        assert refreshed["project_name"] == analysis["project_name"]
        assert refreshed["deliverables"][0]["completed"] is True
        assert refreshed["current_version"] == 2
        assert c.post(f"/analysis/{aid}/save", json=["not dict"]).status_code == 400


def test_fallback_reserve_even_when_primary_times_out(monkeypatch):
    monkeypatch.setattr(Config, "GEMINI_TIMEOUT_SECONDS", 25)
    with patch("services.ai_service.genai.Client") as sdk, patch("services.ai_service.time") as clock:
        clock.monotonic.side_effect = [0, 1, 14]
        create = sdk.return_value.__enter__.return_value.interactions.create
        create.side_effect = [TimeoutError("timed out"), SimpleNamespace(output_text=_mock_valid_json_text())]
        _, model = analyse_request_with_gemini(TEXT, api_key="dummy", model_name="primary",
                                              fallback_models=["fallback"])
        assert model == "fallback"
        assert [call.kwargs["timeout"] for call in create.call_args_list] == [12, 11]



class InternalServerError(Exception):
    """Replicate Interactions SDK transient failure seen in production."""


@pytest.mark.parametrize("first_error", [TimeoutError("timed out"), InternalServerError("503 Service Unavailable")])
def test_fallback_503_retried_once_within_original_budget(monkeypatch, first_error):
    monkeypatch.setattr(Config, "GEMINI_TIMEOUT_SECONDS", 25)
    with patch("services.ai_service.genai.Client") as sdk, patch("services.ai_service.time") as clock:
        clock.monotonic.side_effect = [0, 1, 14, 15, 15.6]
        create = sdk.return_value.__enter__.return_value.interactions.create
        create.side_effect = [first_error, InternalServerError("503 Service Unavailable"),
                              SimpleNamespace(output_text=_mock_valid_json_text())]
        _, model = analyse_request_with_gemini(TEXT, api_key="dummy", model_name="primary",
                                              fallback_models=["fallback"])
        assert model == "fallback"
        assert [c.kwargs["model"] for c in create.call_args_list] == ["primary", "fallback", "fallback"]
        assert [c.kwargs["timeout"] for c in create.call_args_list] == pytest.approx([12, 11, 9.4])
        clock.sleep.assert_called_once_with(0.6)


@pytest.mark.parametrize("status", [401, 403, 404, 429])
def test_permanent_upstream_error_is_not_retried(status):
    error = InternalServerError("Upstream error")
    error.status_code = status
    with patch("services.ai_service.genai.Client") as sdk:
        create = sdk.return_value.__enter__.return_value.interactions.create
        create.side_effect = error
        with pytest.raises(GeminiServiceError):
            analyse_request_with_gemini(TEXT, api_key="dummy", model_name="primary",
                                        fallback_models=[])
        assert create.call_count == 1


def test_persistent_503_ends_after_single_retry():
    error = InternalServerError("503 Service Unavailable")
    error.status_code = 503
    with patch("services.ai_service.genai.Client") as sdk:
        create = sdk.return_value.__enter__.return_value.interactions.create
        create.side_effect = error
        with pytest.raises(GeminiServiceError):
            analyse_request_with_gemini(TEXT, api_key="dummy", model_name="primary",
                                        fallback_models=["fallback"], retry_delay_seconds=0)
        assert create.call_count == 3
