import re
from database.db import get_connection
from contextlib import closing

import pytest

from app import create_app
from services.impact import dependency_graph, trace_changes
from services.sample_data import build_sample_analysis_payload


@pytest.fixture
def site(route_db):
    return create_app(dict(TESTING=True, SECRET_KEY="test", DATABASE_PATH=route_db,
                           RATELIMIT_ENABLED=False, WTF_CSRF_ENABLED=True))


def submit(browser, url, action, **fields):
    html = browser.get("/workspace").data
    csrf = re.search(rb'name="csrf-token" content="([^"]+)"', html)[1].decode()
    return browser.post(url, data=dict(action=action, csrf_token=csrf, **fields))


def signup(browser, name):
    assert submit(browser, "/account", "register", name=name, password="long-test-password",
                  **{"import": "on"}).status_code == 302


TEAM = "/analysis/1/team"


def test_direct_demo_entry(site):
    judge = site.test_client()
    landing = judge.get("/").data
    assert b"Judge demo" not in landing and b"judge-launch" not in landing
    account = judge.get("/account").data
    assert b"Use demo account" in account
    csrf = re.search(rb'name="csrf_token" value="([^"]+)"', account)[1].decode()
    response = judge.post("/account", data=dict(action="demo", csrf_token=csrf))
    assert response.location == TEAM
    page = judge.get("/analysis/1").data
    assert b"Team dashboard" in page and b"Share with client" in page
    assert b"Judge demo" in judge.get(TEAM).data
    assert b'button class="judge-launch"' not in judge.get("/").data


def test_judge_demo(site):
    judge, other = site.test_client(), site.test_client()
    submit(judge, "/analyse/sample", "sample")
    page = judge.get("/account").data
    assert b"Use demo account" in page
    creds = dict(name="judge.demo", password="ArrowDemo26!")
    for value in creds.values():
        assert value.encode() in page
    assert submit(judge, "/account", "login", name="judge.demo", password="wrong").status_code == 401
    first = submit(judge, "/account", "login", **creds, **{"import": "on"}).location
    assert first == "/analysis/2/team"
    dashboard = judge.get(first).data
    assert b"Judge demo" in dashboard and b'data-group="mine"' in dashboard
    assert b"Reviewer" in dashboard and b"Editor" in dashboard
    assert judge.get(TEAM).status_code == 404
    assert submit(other, "/account", "login", **creds).location != first
    assert other.get(first).status_code == 404
    submit(judge, "/account", "logout")
    assert judge.get(TEAM).status_code == 200
    assert submit(judge, "/account", "login", **creds).location == first


def test_team(site):
    owner, teammate = site.test_client(), site.test_client()
    submit(owner, "/analyse/sample", "sample")
    signup(owner, "alice")
    signup(teammate, "bob")
    assert teammate.get(TEAM).status_code == 404
    assert submit(owner, TEAM, "member", username="bob", role="Reviewer").status_code == 302
    assert TEAM.encode() in teammate.get("/account").data
    assert b"Team dashboard" in owner.get("/analysis/1").data
    assert b"My work" in teammate.get(TEAM).data
    assert submit(teammate, TEAM, "assign", username="bob", code="REQ-001").status_code == 403
    assert teammate.get(TEAM + "?panel=share").status_code == 403
    assert submit(teammate, TEAM, "comment", code="REQ-001", comment="internal").status_code == 302
    assert submit(teammate, TEAM, "share").status_code == 403
    edit = dict(code="REQ-001", description="Launch in two weeks", version=1)
    assert submit(teammate, TEAM, "edit", **edit).status_code == 403
    submit(owner, TEAM, "member", username="bob", role="Editor")
    submit(owner, TEAM, "assign", username="bob", code="REQ-001")
    assert b'data-group="mine"' in teammate.get(TEAM).data
    assert b'data-group="other"' in owner.get(TEAM).data
    assert submit(teammate, TEAM, "edit", **edit).status_code == 302
    assert submit(owner, TEAM, "edit", **edit).status_code == 409
    assert b"Schedule risk" in owner.get(TEAM).data
    assert b"Schedule risk" in owner.get("/analysis/1/history").data
    assert teammate.get("/analysis/1").status_code == 404
    submit(owner, TEAM, "remove", username="bob")
    assert teammate.get(TEAM).status_code == 404
    assert owner.get(TEAM).data.count(b'data-group="free"') == 8
    assert submit(owner, TEAM, "assign", username="alice", code="REQ-001").status_code == 302
    assert b'data-group="mine"' in owner.get(TEAM).data
    assert b"Owner" in owner.get("/account").data
    assert submit(owner, TEAM, "unassign", code="REQ-001").status_code == 302
    assert b'data-group="mine"' not in owner.get(TEAM).data
    submit(owner, "/account", "logout")
    assert owner.get(TEAM).status_code == 404
    submit(owner, "/account", "login", name="alice", password="long-test-password")
    assert b"internal" in owner.get(TEAM).data


def test_client(site):
    owner, client = site.test_client(), site.test_client()
    submit(owner, "/analyse/sample", "sample")
    submit(owner, TEAM, "comment", comment="private comment")
    page = submit(owner, TEAM, "share")
    token = re.search(rb'/review#([\w-]+)', page.data)[1].decode()
    submit(client, "/review", "open", token=token)
    review = client.get("/review").data
    assert b"Submit answer" in review and b"private comment" not in review
    assert b"Team dashboard" not in review and b"My work" not in review
    assert b"graphData" not in review and b"graphData" in owner.get(TEAM).data
    assert client.get(TEAM).status_code == 404
    args = dict(project=1, name="Sam", code="REQ-004")
    assert submit(client, "/review", "approve", version=1, **args).status_code == 400
    assert submit(client, "/review", "answer", version=1, qid=1, response="Public", **args).status_code == 302
    assert submit(client, "/review", "approve", version=2, **args).status_code == 302
    assert b"Client approved REQ-004" in owner.get(TEAM).data
    assert b"Public" in owner.get("/analysis/1").data
    submit(owner, TEAM, "edit", code="REQ-004", description="New scope", version=3)
    assert b"needs fresh approval" in owner.get(TEAM).data
    submit(owner, TEAM, "revoke")
    assert client.get("/review").status_code == 404
    replacement = submit(owner, TEAM, "share")
    fresh_token = re.search(rb'/review#([\w-]+)', replacement.data)[1].decode()
    submit(client, "/review", "open", token=fresh_token)
    assert client.get("/review").status_code == 200
    with closing(get_connection(site.config["DATABASE_PATH"])) as db, db:
        db.execute("UPDATE review_links SET expires=0")
        assert db.execute("SELECT digest FROM review_links").fetchone()["digest"] != token
    assert client.get("/review").status_code == 404


def test_share_panel(site):
    owner, client = site.test_client(), site.test_client()
    submit(owner, "/analyse/sample", "sample")
    panel = TEAM + "?panel=share"
    assert b"Share with client" in owner.get("/analysis/1").data
    assert b"No active review link" in owner.get(panel).data
    assert submit(owner, panel, "share", days="365").status_code == 400
    result = submit(owner, panel, "share", days="1")
    token = re.search(rb'/review#([\w-]+)', result.data)[1].decode()
    assert b"Expires" in result.data and token.encode() not in owner.get(panel).data
    submit(client, "/review", "open", token=token)
    assert b"Review progress" in client.get("/review").data
    assert b"Replace link" in submit(owner, panel, "share", days="30").data
    assert client.get("/review").status_code == 404
    assert b"No active review link" in submit(owner, panel, "revoke").data


def test_dependency_risks():
    project = build_sample_analysis_payload()
    graph = dependency_graph(project)
    assert graph["REQ-004"]["children"] == ["REQ-001"]
    assert graph["REQ-004"]["risk"] == "High"
    assert graph["REQ-001"]["risk"] == "Medium"
    assert graph["REQ-003"]["risk"] == "Low"
    assert graph["REQ-006"]["schedule"]
    project["requirements"][0]["description"] = "Uses REQ-002 and REQ-099."
    cycle = dependency_graph(project)
    assert "Circular dependency" in cycle["REQ-002"]["reasons"]
    assert "Circular dependency" not in cycle["REQ-007"]["reasons"]
    assert "Unresolved reference REQ-099" in cycle["REQ-001"]["reasons"]


def test_removed_edge_is_historical_only():
    before = build_sample_analysis_payload()
    after = build_sample_analysis_payload()
    after["deliverables"][0]["dependency_note"] = ""
    assert not dependency_graph(after)["REQ-004"]["children"]
    assert any("REQ-001 references REQ-004" in line for line in trace_changes(before, after, {"REQ-004"}))


def test_impact_chain():
    project = dict(requirements=[dict(requirement_code="REQ-002", title="Pay", description="Uses REQ-001")],
                   deliverables=[dict(requirement_code="REQ-003", description="Release checkout",
                                      dependency_note="Depends on REQ-002")])
    report = " ".join(trace_changes(project, project, {"REQ-001"}))
    assert all(word in report for word in ["REQ-003", "Schedule risk", "Dependency", "Release checkout"])


def test_repeated_submission_and_bad_input(site):
    owner = site.test_client()
    submit(owner, "/analyse/sample", "sample")
    page = owner.get(TEAM).data
    nonce = re.search(rb'name="submission_id" value="([^"]+)"', page)[1].decode()
    for _ in range(2):
        assert submit(owner, TEAM, "comment", submission_id=nonce, comment="Only once").status_code == 302
    assert owner.get(TEAM).data.count(b"Only once") == 1
    token = re.search(rb'name="csrf-token" content="([^"]+)"', page)[1].decode()
    for path, payload in [
        ("/analyse", ["bad"]), ("/analyse/manual", {"project_name": []}),
        ("/api/analysis/1/deliverables", {"deliverable_id": 1, "completed": "false"}),
        ("/api/analysis/1/deliverables", {"deliverable_id": "9"*100, "completed": True}),
    ]:
        assert owner.post(path, json=payload, headers={"X-CSRFToken": token}).status_code == 400


def test_concurrent_save_preserves_winner(site):
    from concurrent.futures import ThreadPoolExecutor
    from database.db import get_analysis, save_analysis_edits, StaleVersion
    owner = site.test_client()
    submit(owner, "/analyse/sample", "sample")
    token = owner.get_cookie(site.config["OWNER_COOKIE_NAME"]).value
    path = site.config["DATABASE_PATH"]

    def save(title):
        try:
            save_analysis_edits(path, 1, {"base_version": 1, "project_name": title}, token)
            return title
        except StaleVersion:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        winners = list(filter(None, pool.map(save, ["Alpha", "Beta"])))
    current = get_analysis(path, 1, token)
    assert winners == [current["project_name"]]
    assert current["current_version"] == 2
