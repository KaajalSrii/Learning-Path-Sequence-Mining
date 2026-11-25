"""Authentication helpers, CSRF, rate limiting and role-based access control (backend-enforced)."""
from __future__ import annotations

import re
import secrets
import time
from collections import defaultdict, deque
from functools import wraps

from flask import abort, current_app, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import execute, query

ROLES = ("student", "teacher", "institution", "admin")
SELF_REGISTER_ROLES = ("student", "teacher", "institution")      # admins are created by CLI only
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


# ---------------------------------------------------------------- passwords
def hash_password(pw: str) -> str:
    return generate_password_hash(pw, method=current_app.config["PASSWORD_HASH_METHOD"])


def verify_password(stored: str, pw: str) -> bool:
    return check_password_hash(stored, pw)


def validate_password(pw: str) -> str | None:
    if len(pw) < 8:
        return "Use at least 8 characters."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Include at least one letter and one digit."
    if len(pw) > 128:
        return "Use at most 128 characters."
    return None


def validate_email(email: str) -> bool:
    return bool(EMAIL_RE.match(email)) and len(email) <= 254


# ---------------------------------------------------------------- CSRF
def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def check_csrf():
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token", "")
        if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
            abort(400, "Your session expired or the form was invalid. Reload the page and try again.")


# ---------------------------------------------------------------- rate limiting (in memory)
_HITS: dict = defaultdict(deque)


def rate_limited(key: str, limit: int, window: int, record: bool = True) -> bool:
    now = time.monotonic()
    q = _HITS[key]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        return True
    if record:
        q.append(now)
    return False


def reset_rate_limits():
    _HITS.clear()


# ---------------------------------------------------------------- sessions and users
def log_action(action: str, detail: str = "", user_id=None):
    uid = user_id if user_id is not None else (g.user["id"] if getattr(g, "user", None) else None)
    execute("INSERT INTO audit_logs(user_id, action, detail, ip) VALUES (?,?,?,?)",
            (uid, action, detail[:500], request.remote_addr or ""))


def load_user():
    g.user = None
    uid = session.get("uid")
    if uid:
        u = query("SELECT * FROM users WHERE id = ? AND is_active = 1", (uid,), one=True)
        if u is None:
            session.clear()
        g.user = u


def login_user(user):
    session.clear()                                  # prevents session fixation
    session["uid"] = user["id"]
    session.permanent = True
    execute("UPDATE users SET last_login_at = datetime('now') WHERE id = ?", (user["id"],))


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if g.user is None:
            return redirect(url_for("public.login", next=request.path))
        return view(*a, **kw)
    return wrapped


def role_required(*roles):
    def deco(view):
        @wraps(view)
        def wrapped(*a, **kw):
            if g.user is None:
                return redirect(url_for("public.login", next=request.path))
            if g.user["role"] not in roles:
                log_action("access_denied", f"{request.path} (role={g.user['role']})")
                abort(403)
            return view(*a, **kw)
        return wrapped
    return deco


HOME = {"student": "student.home", "teacher": "teacher.home",
        "institution": "institution.home", "admin": "admin.home"}


def home_url_for(user) -> str:
    return url_for(HOME[user["role"]])
