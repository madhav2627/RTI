"""Account workspaces, project membership and limited client review sessions."""
import hashlib
import re
import secrets
from datetime import datetime, timezone
import time
from services.impact import dependency_graph
from services.sample_data import build_sample_analysis_payload
from contextlib import closing

from flask import abort, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database.db import (StaleVersion, _hydrate_analysis, get_connection, create_analysis,
                         save_analysis_edits, utc_now_iso, is_postgres)

# Public demo credentials select a browser-specific workspace, never a real login.
DEMO_NAME = "judge.demo"
DEMO_PASSWORD = "ArrowDemo26!"


def open_demo(db, path, guest_token):
    workspace = "demo:" + hashlib.sha256(guest_token.encode()).hexdigest()
    db.execute("BEGIN IMMEDIATE")
    if is_postgres(path):
        db.execute("SELECT pg_advisory_xact_lock(hashtext(?))", (workspace,))
    user = db.execute("SELECT id,name FROM accounts WHERE workspace=?", (workspace,)).fetchone()
    if user:
        uid = user["id"]
    else:
        name = "Judge." + secrets.token_hex(5)
        uid = db.execute("INSERT INTO accounts(name,password_hash,workspace) VALUES(?, '!', ?) RETURNING id",
                         (name, workspace)).fetchone()["id"]
    existing = db.execute("""SELECT id FROM analyses WHERE owner_token=? AND model_used='sample-data'
                             ORDER BY id LIMIT 1""", (workspace,)).fetchone()
    if existing:
        return uid, existing["id"]

    project = create_analysis(path, build_sample_analysis_payload(), workspace, connection=db)
    pid = project["id"]
    for prefix, role, codes in (("Mira", "Editor", ["REQ-001", "REQ-002"]),
                                ("Dev", "Reviewer", ["REQ-007"])):
        teammate = prefix + "." + secrets.token_hex(5)
        account = db.execute("INSERT INTO accounts(name,password_hash,workspace) VALUES(?, '!', ?) RETURNING id",
                             (teammate, "sample:" + secrets.token_urlsafe(32))).fetchone()["id"]
        db.execute("INSERT INTO members VALUES(?,?,?)", (pid, account, role))
        db.executemany("INSERT INTO assignments VALUES(?,?,?)", [(pid, code, account) for code in codes])
    db.execute("INSERT INTO members VALUES(?,?,'Editor')", (pid, uid))
    db.execute("INSERT INTO assignments VALUES(?, 'REQ-004', ?)", (pid, uid))
    db.execute("INSERT INTO activity(project,actor,detail,stamp) VALUES(?,?,?,?)",
               (pid, "Demo setup", "Assigned REQ-004 to you. Review the access rules and their impact on checkout.", utc_now_iso()))
    return uid, pid


def field(key, limit=120):
    value = request.form.get(key, "").strip()
    if not value or len(value) > limit:
        abort(400)
    return value


def install_collaboration(app, limiter):
    path = app.config["DATABASE_PATH"]
    app.jinja_env.globals["submission_id"] = lambda: secrets.token_urlsafe(18)

    @app.template_filter("display_name")
    def display_name(name):
        # Only generated demo usernames contain a period.
        return name.split(".", 1)[0] + " (demo)" if "." in name else name

    @app.before_request
    def identify():
        g.user = None
        if session.get("uid") and request.endpoint not in ("static", "health"):
            with closing(get_connection(path)) as db:
                g.user = db.execute("SELECT id,name,workspace FROM accounts WHERE id=?",
                                    (session["uid"],)).fetchone()
            if g.user:
                g.rti_owner_token = g.user["workspace"]
                g.rti_owner_cookie_new = False

    @app.errorhandler(StaleVersion)
    def stale(_):
        message = "A newer revision is available. Reload before saving your changes."
        if request.is_json:
            return jsonify(ok=False, error=message), 409
        return render_template("collab.html", error=message), 409

    @app.route("/account", methods=["GET", "POST"])
    @limiter.limit("12 per minute", methods=["POST"])
    def account():
        with closing(get_connection(path)) as db, db:
            if request.method == "POST":
                action = field("action")
                if action == "logout":
                    session.clear()
                    return redirect(url_for("index"))
                if g.user or action not in ("register", "login", "demo"):
                    abort(400)
                name = field("name", 32) if action != "demo" else DEMO_NAME
                password = request.form.get("password", "")
                if action == "demo" or (action == "login" and name.lower() == DEMO_NAME):
                    if action == "login" and password != DEMO_PASSWORD:
                        return render_template("collab.html", error="Incorrect demo password."), 401
                    uid, pid = open_demo(db, path, g.rti_owner_token)
                    session.clear()
                    session["uid"] = uid
                    if request.form.get("start") == "brief":
                        return redirect(url_for("view_analysis", analysis_id=pid))
                    return redirect(url_for("team", pid=pid))
                if not re.fullmatch(r"[a-zA-Z0-9_-]{3,32}", name) or not 10 <= len(password) <= 128:
                    abort(400)
                if action == "register":
                    workspace = "account:" + secrets.token_urlsafe(32)
                    created = db.execute("""INSERT INTO accounts(name,password_hash,workspace) VALUES(?,?,?)
                                            ON CONFLICT DO NOTHING RETURNING id""",
                                         (name, generate_password_hash(password), workspace)).fetchone()
                    if not created:
                        return render_template("collab.html", error="Username already taken."), 409
                    uid = created["id"]
                else:
                    user = db.execute("SELECT * FROM accounts WHERE lower(name)=lower(?)", (name,)).fetchone()
                    if not user or not check_password_hash(user["password_hash"], password):
                        return render_template("collab.html", error="Incorrect username or password."), 401
                    uid, workspace = user["id"], user["workspace"]
                if request.form.get("import"):
                    db.execute("UPDATE analyses SET owner_token=? WHERE owner_token=?",
                               (workspace, g.rti_owner_token))
                session.clear()
                session["uid"] = uid
                return redirect(url_for("account"))
            projects = db.execute("""SELECT a.id,a.project_name,
                CASE WHEN a.owner_token=? THEN 'Owner' ELSE m.role END AS role FROM analyses a
                LEFT JOIN members m ON m.project=a.id AND m.account=?
                WHERE a.owner_token=? OR m.role IS NOT NULL ORDER BY a.updated_at DESC""",
                (g.rti_owner_token, session.get("uid"), g.rti_owner_token)).fetchall()
            return render_template("collab.html", projects=projects,
                                   demo_name=DEMO_NAME, demo_password=DEMO_PASSWORD)

    @app.route("/review", methods=["GET", "POST"])
    @limiter.limit("60 per minute", methods=["POST"])
    def review():
        if request.method == "POST" and "token" in request.form:
            session.pop("review_name", None)
            session["review"] = hashlib.sha256(field("token").encode()).hexdigest()
            return redirect(url_for("review"))
        if not session.get("review"):
            return render_template("collab.html", error="Open your full review link to continue.")
        return project_page(None)

    @app.route("/analysis/<int:pid>/team", methods=["GET", "POST"])
    @limiter.limit("60 per minute", methods=["POST"])
    def team(pid):
        return project_page(pid)

    def project_page(pid):
        client = pid is None
        panel = request.args.get("panel") == "share" and not client
        with closing(get_connection(path)) as db, db:
            db.execute("BEGIN IMMEDIATE" if request.method == "POST" else "BEGIN")
            lock = " FOR UPDATE" if is_postgres(path) and request.method == "POST" else ""
            if client:
                row = db.execute("""SELECT a.* FROM analyses a JOIN review_links l ON a.id=l.project
                    WHERE digest=? AND expires>?""" + lock, (session["review"], time.time())).fetchone()
                if not row:
                    return render_template("collab.html", error="This review link has expired or been revoked."), 404
                pid, role = row["id"], "Client"
            else:
                row = db.execute("SELECT * FROM analyses WHERE id=?" + lock, (pid,)).fetchone()
                if not row:
                    abort(404)
                member = db.execute("SELECT role FROM members WHERE project=? AND account=?",
                                    (pid, session.get("uid"))).fetchone()
                role = "Owner" if row["owner_token"] == g.rti_owner_token else member and member["role"]
                if not role:
                    abort(404)
                if panel and role != "Owner":
                    abort(403)
            project = _hydrate_analysis(db, row)
            reqs = {r["requirement_code"]: r for r in project["requirements"]}
            link = None
            if request.method == "POST":
                action = field("action")
                if panel and action not in ("share", "revoke"):
                    abort(400)
                if client and request.form.get("project", type=int) != pid:
                    raise StaleVersion
                actor = (role + " · " + field("name", 60) if client else
                         role + (" · " + g.user["name"] if g.user else ""))
                code = request.form.get("code", "")
                req = reqs.get(code)
                if code and not req:
                    abort(400)
                if action in ("approve", "answer", "edit"):
                    if request.form.get("version", type=int) != project["current_version"]:
                        raise StaleVersion
                    updates = {"requirements": project["requirements"], "edited_by": actor}
                    if action == "edit" and role in ("Editor", "Owner") and req:
                        req["description"] = field("description", app.config["MAX_FIELD_LENGTH"])
                        detail = "Edited " + code
                    elif action == "approve" and client and req and req["approval_status"] not in ("Rejected", "Approved"):
                        if req["clarification_status"] == "Pending Clarification" or any(
                            q["requirement_code"] == code and q["status"] in ("Open", "Asked")
                            for q in project["clarification_questions"]):
                            abort(400)
                        req.update(approval_status="Approved", approver_name=actor, approval_notes="")
                        detail = "Client approved " + code
                    elif action == "answer" and client:
                        questions = project["clarification_questions"]
                        q = next((x for x in questions if x["id"] == request.form.get("qid", type=int)), None)
                        if not q or q["status"] not in ("Open", "Asked"):
                            abort(400)
                        q.update(response=field("response", 1500), recorded_by=actor, status="Answered")
                        updates["clarification_questions"] = questions
                        related = reqs.get(q["requirement_code"])
                        if related and related["approval_status"] != "Rejected":
                            if not any(x["requirement_code"] == q["requirement_code"] and
                                       x["status"] in ("Open", "Asked") for x in questions):
                                related["clarification_status"] = "Clarified"
                            related.update(approval_status="Pending Review", approver_name="", approval_notes="")
                        detail = "Answered " + q["question"]
                    else:
                        abort(403)
                    updates["change_summary"] = detail
                    save_analysis_edits(path, pid, updates, row["owner_token"], connection=db, actor=actor)
                    if client:
                        session["review_name"] = field("name", 60)
                        anchor = code if action == "approve" else "questions"
                        return redirect(url_for("review", _anchor=anchor))
                    return redirect(request.path)
                if client:
                    abort(403)
                nonce = request.form.get("submission_id")
                if nonce and action in ("comment", "share", "revoke", "assign", "unassign", "member", "remove"):
                    if not re.fullmatch(r"[A-Za-z0-9_-]{24}", nonce):
                        abort(400)
                    recorded = db.execute("""INSERT INTO project_submissions VALUES(?,?)
                                             ON CONFLICT DO NOTHING""", (pid, nonce))
                    if not recorded.rowcount:
                        return redirect(request.full_path)
                if action == "comment":
                    detail = (code or "Project") + " · " + field("comment", 1500)
                elif role != "Owner":
                    abort(403)
                elif action in ("share", "revoke"):
                    days = request.form.get("days", "7")
                    if days not in ("1", "7", "30"):
                        abort(400)
                    db.execute("DELETE FROM review_links WHERE project=?", (pid,))
                    detail = "Revoked client access"
                    if action == "share":
                        token = secrets.token_urlsafe(32)
                        db.execute("INSERT INTO review_links VALUES(?,?,?)",
                                   (pid, hashlib.sha256(token.encode()).hexdigest(), int(time.time()) + int(days)*86400))
                        link = url_for("review", _external=True) + "#" + token
                        detail = f"Created a {days}-day client link"
                elif action in ("member", "remove", "assign") and g.user:
                    user = db.execute("SELECT id,name FROM accounts WHERE lower(name)=lower(?)", (field("username",32),)).fetchone()
                    if not user or (user["id"] == g.user["id"] and action != "assign"):
                        return render_template("collab.html", error="Choose another registered username."), 400
                    pair = (pid, user["id"])
                    if action == "member":
                        access = field("role")
                        if access not in ("Reviewer", "Editor"):
                            abort(400)
                        db.execute("""INSERT INTO members VALUES(?,?,?) ON CONFLICT(project,account)
                                      DO UPDATE SET role=excluded.role""", (*pair, access))
                        detail = "Set " + user["name"] + " to " + access
                    elif action == "remove":
                        if not db.execute("DELETE FROM members WHERE project=? AND account=?", pair).rowcount:
                            abort(400)
                        detail = "Removed " + user["name"]
                    else:
                        # The owner has implicit access. Add a membership only to
                        # satisfy the assignment FK. Ownership always takes precedence.
                        if user["id"] == g.user["id"]:
                            db.execute("INSERT INTO members VALUES(?,?,'Editor') ON CONFLICT DO NOTHING", pair)
                        if not req or not db.execute("SELECT 1 FROM members WHERE project=? AND account=?", pair).fetchone():
                            abort(400)
                        db.execute("""INSERT INTO assignments VALUES(?,?,?) ON CONFLICT(project,code)
                                      DO UPDATE SET account=excluded.account""", (pid,code,user["id"]))
                        detail = code + " assigned to " + user["name"]
                elif action == "unassign" and req:
                    db.execute("DELETE FROM assignments WHERE project=? AND code=?", (pid, code))
                    detail = "Unassigned " + code
                else:
                    abort(400)
                db.execute("INSERT INTO activity(project,actor,detail,stamp) VALUES(?,?,?,?)",
                           (pid,actor,detail,utc_now_iso()))
                if not link and not panel:
                    anchor = {"comment": "activity", "assign": "workload", "unassign": "workload",
                              "member": "team", "remove": "team"}.get(action)
                    return redirect(url_for("team", pid=pid, _anchor=anchor))
            if client:
                pending = {q["requirement_code"] for q in project["clarification_questions"]
                           if q["status"] in ("Open","Asked")}
                return render_template("collab.html", p=project, role=role, pending=pending)
            active = db.execute("""SELECT expires
                                   FROM review_links WHERE project=? AND expires>?""",
                                (pid, time.time())).fetchone()
            if active:
                active = {"expiry": datetime.fromtimestamp(active["expires"], timezone.utc).strftime("%Y-%m-%d %H:%M")}
            if panel:
                return render_template("share.html", p=project, active=active, link=link)
            members = db.execute("""
                SELECT a.name, CASE WHEN a.workspace=? THEN 'Owner' ELSE m.role END AS role
                FROM accounts a LEFT JOIN members m ON m.account=a.id AND m.project=?
                WHERE a.workspace=? OR m.account IS NOT NULL
                ORDER BY a.workspace=? DESC, a.name
            """, (row["owner_token"], pid, row["owner_token"], row["owner_token"])).fetchall()
            assigned = {r["code"]: r["name"] for r in db.execute(
                "SELECT code,name FROM assignments JOIN accounts ON account=id WHERE project=?", (pid,))}
            events = db.execute("SELECT * FROM activity WHERE project=? ORDER BY id DESC", (pid,)).fetchall()
            return render_template("collab.html", p=project, role=role, members=members, assigned=assigned,
                                   events=events, link=link, active=active, graph=dependency_graph(project))
