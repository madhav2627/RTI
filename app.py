"""RTI – Requirement Traceability Intelligence (Flask application)."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
from time import perf_counter
from pathlib import Path
from typing import Any, Dict

from flask import (
    Flask,
    Response,
    abort,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from services.collaboration import install_collaboration
from services.impact import dependency_graph
from services.reliability import claim_brief, abandon_brief, finish_brief, shared_ai_quota
from database.db import (
    is_postgres,
    check_db_health,
    create_analysis,
    delete_analysis,
    get_analysis,
    get_version_history,
    init_db,
    list_analyses,
    save_analysis_edits,
    toggle_deliverable,
)
from services.ai_service import (
    GeminiConfigError,
    GeminiServiceError,
    GeminiValidationError,
    analyse_request_with_gemini,
)
from services.brief_service import (
    build_deliverables_copy_text,
    build_full_brief_text,
    build_questions_copy_text,
    generate_brief_pdf,
)
from services.requirement_service import (
    ALLOWED_CLARIFICATION_STATUSES,
    ALLOWED_DELIVERABLE_STATUSES,
    build_highlighted_request_segments,
    build_traceable_analysis,
    validate_customer_request,
    validate_edit_payload,
)
from services.sample_data import build_sample_analysis_payload

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

_OWNER_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,128}$")
_STATIC_DIR = Path(__file__).resolve().parent / "static"


def _compute_asset_version() -> str:
    """Compute a deterministic cache-busting token from static asset mtimes."""
    digest = hashlib.sha256()
    if _STATIC_DIR.exists():
        for path in sorted(_STATIC_DIR.rglob("*")):
            if path.is_file():
                stat = path.stat()
                digest.update(f"{path.relative_to(_STATIC_DIR)}:{stat.st_mtime_ns}:{stat.st_size}".encode("utf-8"))
    return digest.hexdigest()[:10] or "1"


def _wants_json() -> bool:
    """Return True if the caller explicitly expects a JSON API response."""
    if request.is_json:
        return True
    if request.headers.get("X-Requested-With") in ("fetch", "XMLHttpRequest"):
        return True
    if request.args.get("format") == "json":
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def _safe_filename(project_name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", (project_name or "project-brief")).strip("-").lower()
    return f"rti-{slug[:48] or 'project-brief'}.pdf"


def create_app(test_config: Dict[str, Any] | None = None) -> Flask:
    """Application factory for RTI."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
        # Keep tests fast and deterministic unless a test explicitly enables limiting
        if "RATELIMIT_ENABLED" not in test_config and test_config.get("TESTING"):
            app.config["RATELIMIT_ENABLED"] = False

    if not app.config.get("DEBUG") and not app.config.get("TESTING") and not Config.SECRET_KEY_FROM_ENV:
        logger.warning(
            "SECRET_KEY environment variable is not set. Using a random per-process key; "
            "CSRF tokens and sessions will break across multiple Gunicorn workers or restarts."
        )

    # Trust one reverse-proxy hop for accurate client IP & HTTPS detection
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)  # type: ignore[method-assign]

    csrf = CSRFProtect(app)
    limiter = Limiter(
        key_func=get_remote_address,
        app=app,
        storage_uri=app.config.get("RATELIMIT_STORAGE_URI", "memory://"),
        default_limits=[],
        enabled=bool(app.config.get("RATELIMIT_ENABLED", True)),
    )
    # Retain strong references so Flask-Limiter 4.x weakrefs never expire after create_app() returns
    app.extensions["rti_csrf"] = csrf
    app.extensions["rti_limiter"] = limiter

    asset_version = _compute_asset_version()
    analyse_limit = str(
        (test_config.get("RATELIMIT_ANALYSE") if test_config else None)
        or os.getenv("RATELIMIT_ANALYSE")
        or app.config.get("RATELIMIT_ANALYSE")
        or "8 per hour;2 per minute"
    )
    sample_limit = str(app.config.get("RATELIMIT_SAMPLE", "20 per hour"))
    default_post_limit = str(app.config.get("RATELIMIT_DEFAULT_POST", "60 per minute"))

    # Ensure database, WAL settings, and safe column migrations exist on startup
    init_db(app.config["DATABASE_PATH"])

    # ------------------------------------------------------------------
    # Per-browser anonymous owner token (no login required)
    # ------------------------------------------------------------------

    @app.before_request
    def _ensure_owner_token() -> None:
        g.rti_owner_cookie_new = False
        if request.endpoint in ("static", "health"):
            g.rti_owner_token = None
            return
        raw_token = request.cookies.get(app.config["OWNER_COOKIE_NAME"], "")
        if raw_token and _OWNER_TOKEN_RE.match(raw_token):
            g.rti_owner_token = raw_token
        else:
            g.rti_owner_token = secrets.token_urlsafe(32)
            g.rti_owner_cookie_new = True

    install_collaboration(app, limiter)

    @app.after_request
    def _set_security_headers(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "; ".join(
                [
                    "default-src 'self'",
                    "script-src 'self' https://cdn.jsdelivr.net",
                    "style-src 'self' https://cdn.jsdelivr.net https://fonts.googleapis.com",
                    "font-src 'self' https://fonts.gstatic.com",
                    "img-src 'self' data:",
                    "connect-src 'self'",
                    "frame-ancestors 'none'",
                    "base-uri 'self'",
                    "form-action 'self'",
                ]
            ),
        )

        # Keep personal/dynamic analysis pages out of shared caches
        if request.endpoint not in ("static", "health"):
            response.headers["Cache-Control"] = "no-store"

        # Issue anonymous per-browser owner cookie on first HTML/API visit
        if getattr(g, "rti_owner_cookie_new", False) and getattr(g, "rti_owner_token", None):
            response.set_cookie(
                app.config["OWNER_COOKIE_NAME"],
                g.rti_owner_token,
                max_age=int(app.config["OWNER_COOKIE_MAX_AGE"]),
                httponly=True,
                samesite="Lax",
                secure=bool(request.is_secure),
            )
        return response

    @app.context_processor
    def _inject_brand_meta() -> Dict[str, Any]:
        return {
            "app_name": app.config["APP_NAME"],
            "app_subtitle": app.config["APP_SUBTITLE"],
            "max_request_length": app.config["MAX_REQUEST_LENGTH"],
            "min_request_length": app.config["MIN_REQUEST_LENGTH"],
            "asset_v": asset_version,
            "csrf_enabled": bool(app.config.get("WTF_CSRF_ENABLED", True)),
            "draft_scope": hashlib.sha256((getattr(g,"rti_owner_token",None) or "").encode()).hexdigest(),
        }

    # ------------------------------------------------------------------
    # Health & main views
    # ------------------------------------------------------------------

    @app.route("/health", methods=["GET"])
    def health() -> tuple[Response, int]:
        db_ok = check_db_health(app.config["DATABASE_PATH"])
        status_code = 200 if db_ok else 503
        return (
            jsonify(
                {
                    "status": "ok" if db_ok else "degraded",
                    "app": app.config["APP_NAME"],
                    "db": "ok" if db_ok else "error",
                    "storage": "postgresql" if is_postgres(app.config["DATABASE_PATH"]) else "sqlite",
                    "gemini_configured": Config.is_gemini_configured(),
                }
            ),
            status_code,
        )

    def _creation_response(saved, replayed=False):
        target_url = url_for("view_analysis", analysis_id=saved["id"])
        if _wants_json():
            return jsonify(ok=True, analysis_id=saved["id"], redirect_url=target_url,
                           counts=saved["counts"], replayed=replayed), 200 if replayed else 201
        return redirect(target_url)

    def _creation_claim(action, name, text, data):
        nonce = data.get("submission_id")
        if nonce == "":
            nonce = None
        try:
            claim = claim_brief(app.config["DATABASE_PATH"], g.rti_owner_token, action, name, text, nonce)
        except ValueError as exc:
            return None, _render_or_json_analyse_error(str(exc), 400, name, text)
        except Exception as exc:
            logger.warning("Brief receipt storage unavailable (%s)", type(exc).__name__)
            return None, _render_or_json_analyse_error("Brief storage is temporarily unavailable. Your input is preserved; please retry.", 503, name, text)
        if claim.status == "replay":
            saved = get_analysis(app.config["DATABASE_PATH"], claim.analysis_id, g.rti_owner_token)
            if saved:
                return None, _creation_response(saved, replayed=True)
            return None, _render_or_json_analyse_error("That brief is no longer available. Reload to start a new brief.", 409, name, text)
        if claim.status == "pending":
            return None, _render_or_json_analyse_error(
                "This request is already being processed. Wait a few seconds, then retry to open the same brief.", 409, name, text)
        if claim.status == "conflict":
            return None, _render_or_json_analyse_error(
                "This submission identifier belongs to a different request. Reload the workspace to start a new brief.", 409, name, text)
        return claim, None

    def _release_creation(claim):
        try:
            abandon_brief(app.config["DATABASE_PATH"], claim)
        except Exception as exc:
            logger.warning("Could not release failed request lease (%s); it will expire.", type(exc).__name__)

    def _complete_creation(claim, payload, name, text):
        saved = finish_brief(app.config["DATABASE_PATH"], claim, g.rti_owner_token, payload)
        if saved is None:
            return _render_or_json_analyse_error(
                "This request took too long. Your text is preserved; retry to open or create the brief.", 409, name, text)
        return _creation_response(saved)

    def _check_ai_quota(name, text, include_global=True):
        if not app.config.get("RATELIMIT_ENABLED", True):
            return None
        try:
            wait = shared_ai_quota(app.config["DATABASE_PATH"], g.rti_owner_token,
                get_remote_address(), analyse_limit, app.config.get("RATELIMIT_AI_GLOBAL", ""),
                include_global=include_global)
        except Exception:
            logger.exception("Shared AI rate limiter unavailable; not calling Gemini.")
            return _render_or_json_analyse_error(
                "AI analysis is temporarily unavailable. Your input is preserved; try again or create a manual brief.", 503, name, text)
        if not wait:
            return None
        response = app.make_response(_render_or_json_analyse_error(
            "Too many requests — you're going a bit fast. Please wait before trying again, or create a manual brief.", 429, name, text))
        response.headers["Retry-After"] = str(wait)
        return response

    @app.route("/", methods=["GET"])
    def landing() -> str:
        return render_template("landing.html")

    @app.route("/workspace", methods=["GET"])
    def index() -> str:
        recent = list_analyses(app.config["DATABASE_PATH"], owner_token=g.rti_owner_token, limit=5)
        return render_template(
            "index.html",
            recent_analyses=recent,
            gemini_configured=Config.is_gemini_configured(),
            form_project_name="",
            form_customer_request="",
            error_message=None,
            deleted=request.args.get("deleted") == "1",
        )

    @app.route("/saved", methods=["GET"])
    def saved_analyses() -> str:
        analyses = list_analyses(app.config["DATABASE_PATH"], owner_token=g.rti_owner_token, limit=100)
        return render_template("saved.html", analyses=analyses)

    # ------------------------------------------------------------------
    # Sample brief route (works with no Gemini API key)
    # ------------------------------------------------------------------

    @app.route("/analyse/sample", methods=["POST"])
    @limiter.limit(sample_limit)
    def analyse_sample() -> Any:
        data = request.get_json(silent=True) if request.is_json else request.form
        if not isinstance(data, dict) and request.is_json:
            abort(400)
        claim, response = _creation_claim("sample", "", "", data)
        if response is not None:
            return response
        try:
            return _complete_creation(claim, build_sample_analysis_payload(), "", "")
        except Exception:
            _release_creation(claim)
            raise

    # ------------------------------------------------------------------
    # Core Gemini analysis endpoint
    # ------------------------------------------------------------------

    @app.post("/analyse/manual")
    @limiter.limit(default_post_limit)
    def manual_brief() -> Any:
        data = request.get_json(silent=True) if request.is_json else request.form
        if not isinstance(data, dict):
            abort(400)
        if any(not isinstance(data.get(k, ""), str) for k in ("project_name", "customer_request")):
            abort(400)
        name = str(data.get("project_name", "")).strip()
        original = str(data.get("customer_request", "")).replace("\r\n", "\n").strip()
        if len(name) > app.config["MAX_PROJECT_NAME_LENGTH"] or len(original) > app.config["MAX_REQUEST_LENGTH"]:
            abort(400)
        claim, response = _creation_claim("manual", name, original, data)
        if response is not None:
            return response
        try:
            return _complete_creation(claim, {
                "project_name": name or "Untitled project",
                "original_request": original,
                "model_used": "manual",
            }, name, original)
        except Exception:
            _release_creation(claim)
            raise

    @app.route("/analyse", methods=["POST"])
    def analyse() -> Any:
        if request.is_json:
            payload = request.get_json(silent=True)
            if not isinstance(payload, dict) or any(
                not isinstance(payload.get(k, ""), str) for k in ("project_name", "customer_request")
            ):
                abort(400)
            raw_name = str(payload.get("project_name", ""))
            raw_request = str(payload.get("customer_request", ""))
        else:
            payload = request.form
            raw_name = payload.get("project_name", "")
            raw_request = payload.get("customer_request", "")

        clean_name, clean_request, validation_err = validate_customer_request(
            raw_name,
            raw_request,
            min_length=app.config["MIN_REQUEST_LENGTH"],
            max_length=app.config["MAX_REQUEST_LENGTH"],
            max_name_length=app.config["MAX_PROJECT_NAME_LENGTH"],
        )

        if validation_err:
            limited = _check_ai_quota(raw_name, raw_request, include_global=False)
            if limited is not None:
                return limited
            if _wants_json():
                return jsonify({"ok": False, "error": validation_err}), 400
            recent = list_analyses(app.config["DATABASE_PATH"], owner_token=g.rti_owner_token, limit=5)
            return (
                render_template(
                    "index.html",
                    recent_analyses=recent,
                    gemini_configured=Config.is_gemini_configured(),
                    form_project_name=raw_name,
                    form_customer_request=raw_request,
                    error_message=validation_err,
                    deleted=False,
                ),
                400,
            )

        assert clean_request is not None and clean_name is not None

        claim, response = _creation_claim("ai", clean_name, clean_request, payload)
        if response is not None:
            return response
        limited = _check_ai_quota(raw_name, raw_request)
        if limited is not None:
            _release_creation(claim)
            return limited

        started = perf_counter()
        try:
            extraction, model_used = analyse_request_with_gemini(clean_request)
        except GeminiConfigError as exc:
            _release_creation(claim)
            logger.warning("Gemini request skipped: API key is not configured.")
            return _render_or_json_analyse_error(str(exc), 503, raw_name, raw_request)
        except (GeminiServiceError, GeminiValidationError) as exc:
            _release_creation(claim)
            return _render_or_json_analyse_error(str(exc), 502, raw_name, raw_request)
        except Exception:
            _release_creation(claim)
            logger.exception("Unhandled error during /analyse")
            return _render_or_json_analyse_error(
                "An unexpected error occurred while analysing the request. "
                "Your input has been preserved below—please try again.",
                500,
                raw_name,
                raw_request,
            )

        gemini_done = perf_counter()
        try:
            traceable = build_traceable_analysis(
                original_request=clean_request, project_name_input=clean_name,
                extraction=extraction, model_used=model_used)
            response = _complete_creation(claim, traceable, raw_name, raw_request)
            logger.info("Analysis latency: Gemini %.2fs, validation and storage %.2fs",
                        gemini_done - started, perf_counter() - gemini_done)
            return response
        except Exception:
            _release_creation(claim)
            logger.exception("Unable to store the completed analysis")
            return _render_or_json_analyse_error(
                "Could not save the analysis. Your input is preserved; please retry.", 503, raw_name, raw_request)

    def _render_or_json_analyse_error(
        message: str,
        status_code: int,
        raw_name: str,
        raw_request: str,
    ) -> Any:
        if _wants_json():
            return jsonify({"ok": False, "error": message}), status_code
        recent = list_analyses(app.config["DATABASE_PATH"], owner_token=g.rti_owner_token, limit=5)
        return (
            render_template(
                "index.html",
                recent_analyses=recent,
                gemini_configured=Config.is_gemini_configured(),
                form_project_name=raw_name,
                form_customer_request=raw_request,
                error_message=message,
                deleted=False,
            ),
            status_code,
        )

    # ------------------------------------------------------------------
    # Results workspace, editing, history, export, deletion (owner-scoped)
    # ------------------------------------------------------------------

    @app.route("/analysis/<int:analysis_id>", methods=["GET"])
    def view_analysis(analysis_id: int) -> Any:
        analysis = get_analysis(app.config["DATABASE_PATH"], analysis_id, owner_token=g.rti_owner_token)
        if analysis is None:
            abort(404)

        if _wants_json():
            return jsonify({"ok": True, "analysis": analysis})

        segments = build_highlighted_request_segments(
            analysis["original_request"],
            analysis["requirements"],
        )
        copy_payload = {
            "brief": build_full_brief_text(analysis),
            "questions": build_questions_copy_text(analysis),
            "deliverables": build_deliverables_copy_text(analysis),
        }
        conflicting_codes = [
            r["requirement_code"] for r in analysis["requirements"] if r.get("conflict_flag")
        ]

        return render_template(
            "result.html",
            graph=dependency_graph(analysis),
            analysis=analysis,
            request_segments=segments,
            copy_payload=copy_payload,
            conflicting_codes=conflicting_codes,
            clarification_options=sorted(ALLOWED_CLARIFICATION_STATUSES),
            approval_options=["Pending Review", "Needs Clarification", "Ready for Approval", "Approved", "Rejected"],
            priority_options=["High", "Medium", "Low"],
            question_status_options=["Open", "Asked", "Answered", "Resolved"],
            deliverable_status_options=[
                "Confirmed Scope",
                "Pending Clarification",
                "Blocked by Missing Decision",
                "Completed",
            ],
        )

    @app.route("/analysis/<int:analysis_id>/save", methods=["POST"])
    @limiter.limit(default_post_limit)
    def save_analysis(analysis_id: int) -> Response:
        existing = get_analysis(app.config["DATABASE_PATH"], analysis_id, owner_token=g.rti_owner_token)
        if existing is None:
            return jsonify({"ok": False, "error": "Analysis not found."}), 404

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"ok": False, "error": "Expected a JSON object."}), 400

        base_version = data.get("base_version")
        if type(base_version) is not int or base_version < 1:
            return jsonify(ok=False, error="Reload the brief before saving; a valid base version is required."), 400
        if base_version != existing["current_version"]:
            return jsonify(ok=False, error="A newer revision is available. Your edits were not saved; reload the latest brief."), 409
        cleaned, err = validate_edit_payload(
            data,
            existing,
            max_field_length=app.config["MAX_FIELD_LENGTH"],
        )
        if err or cleaned is None:
            return jsonify({"ok": False, "error": err or "Invalid edit data."}), 400

        cleaned["base_version"] = base_version
        updated = save_analysis_edits(
            app.config["DATABASE_PATH"],
            analysis_id,
            cleaned,
            owner_token=g.rti_owner_token,
        )
        if updated is None:
            return jsonify({"ok": False, "error": "Analysis not found."}), 404

        return jsonify(
            {
                "ok": True,
                "message": f"Saved as version v{updated['current_version']}.",
                "analysis": updated,
                "graph": dependency_graph(updated),
                "impact": updated.get("impact", []),
                "copy_payload": {
                    "brief": build_full_brief_text(updated),
                    "questions": build_questions_copy_text(updated),
                    "deliverables": build_deliverables_copy_text(updated),
                },
            }
        )

    @app.route("/analysis/<int:analysis_id>/history", methods=["GET"])
    def analysis_history(analysis_id: int) -> Any:
        analysis = get_analysis(app.config["DATABASE_PATH"], analysis_id, owner_token=g.rti_owner_token)
        if analysis is None:
            abort(404)

        versions = get_version_history(app.config["DATABASE_PATH"], analysis_id, owner_token=g.rti_owner_token)
        if _wants_json():
            return jsonify(
                {
                    "ok": True,
                    "analysis_id": analysis_id,
                    "project_name": analysis["project_name"],
                    "current_version": analysis["current_version"],
                    "versions": versions,
                }
            )
        return render_template("history.html", analysis=analysis, versions=versions)

    @app.route("/analysis/<int:analysis_id>/export", methods=["GET", "POST"])
    @limiter.limit(default_post_limit, methods=["POST"])
    def export_analysis_pdf(analysis_id: int) -> Response:
        analysis = get_analysis(app.config["DATABASE_PATH"], analysis_id, owner_token=g.rti_owner_token)
        if analysis is None:
            abort(404)

        try:
            pdf_bytes = generate_brief_pdf(analysis)
        except Exception:
            logger.exception("PDF export failed for analysis_id=%s", analysis_id)
            return jsonify({"ok": False, "error": "Could not generate the PDF right now."}), 500

        filename = _safe_filename(analysis["project_name"])
        return Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    @app.route("/api/analysis/<int:analysis_id>/deliverables", methods=["POST"])
    @limiter.limit(default_post_limit)
    def update_deliverable_api(analysis_id: int) -> Response:
        analysis = get_analysis(app.config["DATABASE_PATH"], analysis_id, owner_token=g.rti_owner_token)
        if analysis is None:
            return jsonify({"ok": False, "error": "Analysis not found."}), 404

        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("completed"), bool):
            abort(400)
        raw_id = data.get("deliverable_id")
        if not re.fullmatch(r"[1-9][0-9]{0,9}", str(raw_id)) or int(raw_id) > 2147483647:
            return jsonify({"ok": False, "error": "A valid deliverable_id is required."}), 400

        completed = bool(data.get("completed", False))
        status_in = data.get("status")
        if status_in is not None:
            status_in = str(status_in).strip()
            if status_in not in ALLOWED_DELIVERABLE_STATUSES:
                return jsonify({"ok": False, "error": "Invalid deliverable status."}), 400

        base_version = data.get("base_version")
        if type(base_version) is not int or base_version < 1:
            return jsonify(ok=False, error="Reload the brief before saving; a valid base version is required."), 400
        updated_item = toggle_deliverable(
            app.config["DATABASE_PATH"],
            analysis_id,
            int(raw_id),
            completed=completed,
            owner_token=g.rti_owner_token,
            status=status_in,
            base_version=base_version,
        )
        if updated_item is None:
            return jsonify({"ok": False, "error": "Deliverable not found."}), 404

        refreshed = get_analysis(app.config["DATABASE_PATH"], analysis_id, owner_token=g.rti_owner_token)
        assert refreshed is not None
        return jsonify(
            {
                "ok": True,
                "deliverable": updated_item,
                "current_version": updated_item["current_version"],
                "updated_at": refreshed["updated_at"],
                "graph": dependency_graph(refreshed),
                "counts": refreshed["counts"],
                "copy_payload": {
                    "brief": build_full_brief_text(refreshed),
                    "deliverables": build_deliverables_copy_text(refreshed),
                },
            }
        )

    @app.route("/api/analysis/<int:analysis_id>/copy", methods=["GET"])
    def get_copy_texts(analysis_id: int) -> Response:
        analysis = get_analysis(app.config["DATABASE_PATH"], analysis_id, owner_token=g.rti_owner_token)
        if analysis is None:
            return jsonify({"ok": False, "error": "Analysis not found."}), 404
        return jsonify(
            {
                "ok": True,
                "brief": build_full_brief_text(analysis),
                "questions": build_questions_copy_text(analysis),
                "deliverables": build_deliverables_copy_text(analysis),
            }
        )

    @app.route("/analysis/<int:analysis_id>/delete", methods=["POST"])
    @limiter.limit(default_post_limit)
    def remove_analysis(analysis_id: int) -> Any:
        deleted = delete_analysis(app.config["DATABASE_PATH"], analysis_id, owner_token=g.rti_owner_token)
        if not deleted:
            if _wants_json():
                return jsonify({"ok": False, "error": "Analysis not found."}), 404
            abort(404)
        if _wants_json():
            return jsonify({"ok": True, "redirect_url": url_for("index", deleted=1)})
        return redirect(url_for("index", deleted=1))

    # ------------------------------------------------------------------
    # Clean error handlers (never expose internal tracebacks)
    # ------------------------------------------------------------------

    @app.errorhandler(CSRFError)
    def handle_csrf_error(_err: CSRFError) -> Any:
        msg = "Your session expired. Refresh the page and try again."
        if _wants_json():
            return jsonify({"ok": False, "error": msg}), 400
        return render_template(
            "error.html",
            status_code=400,
            title="Session expired",
            message=msg,
        ), 400

    @app.errorhandler(400)
    def handle_400(_err: Any) -> Any:
        msg = "That request could not be processed. Please check your input and try again."
        if _wants_json():
            return jsonify({"ok": False, "error": msg}), 400
        return render_template(
            "error.html",
            status_code=400,
            title="Bad request",
            message=msg,
        ), 400

    @app.errorhandler(404)
    def handle_404(_err: Any) -> Any:
        if _wants_json():
            return jsonify({"ok": False, "error": "Resource not found."}), 404
        return render_template(
            "error.html",
            status_code=404,
            title="Page or analysis not found",
            message="The requested project brief may have been deleted, belongs to another browser, or the URL is incorrect.",
        ), 404

    @app.errorhandler(413)
    def handle_413(_err: Any) -> Any:
        msg = "The submitted data is too large. Please shorten your request and try again."
        if _wants_json():
            return jsonify({"ok": False, "error": msg}), 413
        return render_template(
            "error.html",
            status_code=413,
            title="Request too large",
            message=msg,
        ), 413

    @app.errorhandler(429)
    def handle_429(_err: Any) -> Any:
        if _wants_json():
            return jsonify({"ok": False, "error": "Too many requests. Please wait a minute and try again."}), 429
        return render_template(
            "error.html",
            status_code=429,
            title="Slow down a little",
            message="You’re going a bit fast. Please try again in a minute.",
        ), 429

    @app.errorhandler(500)
    def handle_500(_err: Any) -> Any:
        msg = "Something unexpected went wrong on the server. Please try again."
        if _wants_json():
            return jsonify({"ok": False, "error": msg}), 500
        return render_template(
            "error.html",
            status_code=500,
            title="Server error",
            message=msg,
        ), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(
        host=Config.HOST,
        port=Config.PORT,
        debug=Config.DEBUG,
    )
