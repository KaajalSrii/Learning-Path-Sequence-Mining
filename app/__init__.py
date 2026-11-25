"""Learning Path Sequence Mining for Capacity Building - web application factory."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import Flask, g, jsonify, render_template, request

from app import security
from app.config import load_config
from app.db import close_db, execute, migrate, query
from app.research_store import ResearchStore
from app.storage import get_storage

SEVEN_MODULES = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG"]   # documented OULAD module codes


def seed_courses(app):
    """Catalogue = OULAD module codes. Descriptions come from the research catalogue when present."""
    store: ResearchStore = app.extensions["research"]
    cat = {r["code_module"]: r for r in store.catalogue().to_dict("records")} if len(store.catalogue()) else {}
    codes = sorted(cat) or SEVEN_MODULES
    for code in codes:
        info = cat.get(code)
        desc = ("Anonymised Open University module. Offered in presentations " + str(info["presentations"]) + "."
                if info else "Anonymised Open University module code; no course name is published in OULAD.")
        if query("SELECT 1 FROM courses WHERE code = ?", (code,), one=True) is None:
            execute("INSERT INTO courses(code, title, description) VALUES (?,?,?)", (code, f"OULAD module {code}", desc))


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(load_config(overrides))
    migrate(app.config["DATABASE"])
    app.extensions["research"] = ResearchStore(app.config["RESEARCH_DIR"])
    app.extensions["storage"] = get_storage(app)
    with app.app_context():
        seed_courses(app)

    if not app.testing:
        h = RotatingFileHandler(Path(app.config["INSTANCE_DIR"]) / "app.log", maxBytes=1_000_000, backupCount=3)
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        app.logger.addHandler(h)
        app.logger.setLevel(logging.INFO)

    app.teardown_appcontext(close_db)
    app.jinja_env.globals["csrf_token"] = security.csrf_token     # visible inside imported macros

    @app.before_request
    def _before():
        security.load_user()
        security.check_csrf()

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Content-Security-Policy",
                                "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                                "script-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        return resp

    @app.context_processor
    def _ctx():
        return {"user": g.get("user"),
                "chat_mode": "live" if app.config["GEMINI_API_KEY"] else "faq"}

    @app.template_filter("dt")
    def _dt(v):
        return (v or "")[:16].replace("T", " ")

    from app import views_account, views_admin, views_api, views_institution, views_public, views_student, views_teacher
    for m in (views_public, views_account, views_student, views_teacher, views_institution, views_admin, views_api):
        app.register_blueprint(m.bp)

    def _err(code, title, text):
        def handler(e):
            msg = getattr(e, "description", text) if code == 400 else text
            if request.path.startswith("/api/"):
                return jsonify(error=msg), code
            return render_template("error.html", code=code, title=title, text=msg), code
        return handler

    for code, title, text in ((400, "Request not accepted", "The request could not be processed."),
                              (403, "Access denied", "Your account does not have access to this page."),
                              (404, "Page not found", "That page does not exist or is not available to you."),
                              (413, "File too large", "The uploaded file is larger than the allowed limit."),
                              (429, "Too many attempts", "Please wait a few minutes and try again."),
                              (500, "Something went wrong", "An unexpected error occurred. It has been logged.")):
        app.register_error_handler(code, _err(code, title, text))
    return app
