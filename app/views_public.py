"""Landing page, registration, login, logout."""
from __future__ import annotations

from flask import Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, session, url_for

from app import research_view, security
from app.db import execute, query
from app.security import log_action

bp = Blueprint("public", __name__)


def safe_next(target):
    return target if target and target.startswith("/") and not target.startswith("//") and "\\" not in target else None


@bp.get("/")
def landing():
    ctx = research_view.build(current_app.extensions["research"])
    return render_template("landing.html", r=ctx, courses=query("SELECT * FROM courses WHERE is_active = 1 ORDER BY code"))


@bp.get("/health")
def health():
    return jsonify(status="ok", research_available=current_app.extensions["research"].available())


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(security.home_url_for(g.user))
    if request.method == "POST":
        f = request.form
        name, email = f.get("full_name", "").strip(), f.get("email", "").strip().lower()
        pw, pw2, role = f.get("password", ""), f.get("confirm", ""), f.get("role", "student")
        org = f.get("organisation", "").strip()
        errors = []
        if not 1 <= len(name) <= 100:
            errors.append("Enter your name (up to 100 characters).")
        if not security.validate_email(email):
            errors.append("Enter a valid email address.")
        if role not in security.SELF_REGISTER_ROLES:
            errors.append("Choose student, teacher or institution.")
        if pw != pw2:
            errors.append("The two passwords do not match.")
        pe = security.validate_password(pw)
        if pe:
            errors.append(pe)
        if role == "institution" and not 2 <= len(org) <= 150:
            errors.append("Enter the institution name (2 to 150 characters).")
        if not errors and query("SELECT 1 FROM users WHERE email = ?", (email,), one=True):
            errors.append("An account with this email already exists. Log in instead.")
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("register.html", form=f), 400
        uid = execute("INSERT INTO users(email, password_hash, full_name, role) VALUES (?,?,?,?)",
                      (email, security.hash_password(pw), name, role))
        if role == "institution":
            execute("INSERT INTO institutions(user_id, name) VALUES (?,?)", (uid, org))
        user = query("SELECT * FROM users WHERE id = ?", (uid,), one=True)
        security.log_action("register", f"role={role}", user_id=uid)
        security.login_user(user)
        flash("Welcome! Your account is ready.", "success")
        return redirect(security.home_url_for(user))
    return render_template("register.html", form={})


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(security.home_url_for(g.user))
    if request.method == "POST":
        cfg = current_app.config
        email = request.form.get("email", "").strip().lower()
        key = f"login:{request.remote_addr}:{email}"
        if security.rate_limited(key, cfg["LOGIN_MAX_FAILURES"], cfg["LOGIN_WINDOW_SECONDS"], record=False):
            security.log_action("login_blocked", email)
            return render_template("error.html", code=429, title="Too many attempts",
                                   text="Too many failed log-ins. Wait a few minutes and try again."), 429
        u = query("SELECT * FROM users WHERE email = ?", (email,), one=True)
        ok = u is not None and security.verify_password(u["password_hash"], request.form.get("password", ""))
        if ok and u["is_active"]:
            nxt = safe_next(request.form.get("next"))
            security.login_user(u)
            security.log_action("login", user_id=u["id"])
            return redirect(nxt or security.home_url_for(u))
        security.rate_limited(key, 10 ** 9, cfg["LOGIN_WINDOW_SECONDS"], record=True)   # record a failure
        security.log_action("login_failed", email)
        flash("Email or password is incorrect, or the account is inactive.", "error")
        return render_template("login.html", email=email, next=request.form.get("next", "")), 401
    return render_template("login.html", email="", next=request.args.get("next", ""))


@bp.post("/logout")
def logout():
    if g.user:
        security.log_action("logout")
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("public.landing"))
