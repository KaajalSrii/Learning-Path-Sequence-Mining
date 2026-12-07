"""Administrator dashboard: users, roles, courses, research-engine analytics, logs, system status."""
from __future__ import annotations

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from app import research_view, security
from app.db import execute, query
from app.security import log_action, role_required

bp = Blueprint("admin", __name__, url_prefix="/admin")
admin_only = role_required("admin")


@bp.get("")
@admin_only
def home():
    one = lambda sql: query(sql, one=True)[0]                                              # noqa: E731
    k = {"users": one("SELECT COUNT(*) FROM users"), "active": one("SELECT COUNT(*) FROM users WHERE is_active = 1"),
         "courses": one("SELECT COUNT(*) FROM courses"), "enrolments": one("SELECT COUNT(*) FROM enrolments"),
         "certificates": one("SELECT COUNT(*) FROM certificates"), "uploads": one("SELECT COUNT(*) FROM resources"),
         "submissions": one("SELECT COUNT(*) FROM submissions")}
    roles = query("SELECT role, COUNT(*) n FROM users GROUP BY role ORDER BY role")
    logs = query("SELECT l.*, u.email FROM audit_logs l LEFT JOIN users u ON u.id = l.user_id ORDER BY l.id DESC LIMIT 8")
    store = current_app.extensions["research"]
    research_kpis = None
    if store.available():
        ctx = research_view.build(store, None)
        if ctx.get("available"):
            research_kpis = {
                "enrolment_records": ctx["summary"]["dataset"].get("enrolment_records", "—"),
                "unique_learners": ctx["summary"]["dataset"].get("unique_learners", "—"),
                "quarantined_learners": ctx["summary"]["dataset"].get("quarantined_learners", "—"),
                "n_eligible_learners": ctx.get("level_summary", {}).get("n_eligible_learners", "—"),
                "n_frequent_pairs": ctx.get("level_summary", {}).get("n_frequent_pairs", "—"),
            }
    return render_template("admin/home.html", k=k, roles=roles, logs=logs, research_ok=store.available(),
                           generated=store.manifest().get("generated_utc"), research_kpis=research_kpis)


@bp.get("/users")
@admin_only
def users():
    q = request.args.get("q", "").strip()[:60]
    sql, args = "SELECT * FROM users", []
    if q:
        sql += " WHERE email LIKE ? OR full_name LIKE ?"
        args = [f"%{q}%"] * 2
    return render_template("admin/users.html", rows=query(sql + " ORDER BY id", args), q=q, roles=security.ROLES)


@bp.post("/users/<int:uid>/role")
@admin_only
def set_role(uid):
    role = request.form.get("role", "")
    u = query("SELECT * FROM users WHERE id = ?", (uid,), one=True)
    if u is None:
        abort(404)
    if role not in security.ROLES:
        flash("Choose a valid role.", "error")
    elif uid == g.user["id"]:
        flash("You cannot change your own role.", "error")
    else:
        execute("UPDATE users SET role = ? WHERE id = ?", (role, uid))
        if role == "institution" and not query("SELECT 1 FROM institutions WHERE user_id = ?", (uid,), one=True):
            execute("INSERT INTO institutions(user_id, name) VALUES (?,?)", (uid, u["full_name"]))
        log_action("role_changed", f"user={uid} {u['role']}->{role}")
        flash(f"Role for {u['email']} is now {role}.", "success")
    return redirect(url_for("admin.users"))


@bp.post("/users/<int:uid>/active")
@admin_only
def set_active(uid):
    u = query("SELECT * FROM users WHERE id = ?", (uid,), one=True)
    if u is None:
        abort(404)
    if uid == g.user["id"]:
        flash("You cannot deactivate your own account.", "error")
    else:
        new = 0 if u["is_active"] else 1
        execute("UPDATE users SET is_active = ? WHERE id = ?", (new, uid))
        log_action("account_active_changed", f"user={uid} active={new}")
        flash(f"{u['email']} is now {'active' if new else 'deactivated'}.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/courses", methods=["GET", "POST"])
@admin_only
def courses():
    if request.method == "POST":
        c = query("SELECT * FROM courses WHERE id = ?", (request.form.get("course_id", type=int),), one=True)
        if c is None:
            abort(404)
        if request.form.get("action") == "toggle":
            execute("UPDATE courses SET is_active = ? WHERE id = ?", (0 if c["is_active"] else 1, c["id"]))
        else:
            execute("UPDATE courses SET description = ? WHERE id = ?", (request.form.get("description", "")[:1000], c["id"]))
        log_action("course_changed", f"course={c['code']}")
        flash("Module updated.", "success")
        return redirect(url_for("admin.courses"))
    rows = query("SELECT c.*, (SELECT COUNT(*) FROM enrolments e WHERE e.course_id = c.id) n_enrol, "
                 "(SELECT COUNT(*) FROM course_teachers t WHERE t.course_id = c.id) n_teachers FROM courses c ORDER BY c.code")
    return render_template("admin/courses.html", rows=rows)


@bp.get("/research")
@admin_only
def research():
    store = current_app.extensions["research"]
    ctx = research_view.build(store, request.args.get("level"))
    return render_template("admin/research.html", r=ctx, manifest=store.manifest(), prep=store.preprocessing())


@bp.get("/logs")
@admin_only
def logs():
    action = request.args.get("action", "").strip()[:40]
    sql, args = "SELECT l.*, u.email FROM audit_logs l LEFT JOIN users u ON u.id = l.user_id", []
    if action:
        sql += " WHERE l.action = ?"
        args = [action]
    rows = query(sql + " ORDER BY l.id DESC LIMIT 200", args)
    actions = [r["action"] for r in query("SELECT DISTINCT action FROM audit_logs ORDER BY action")]
    return render_template("admin/logs.html", rows=rows, actions=actions, action=action)


@bp.get("/system")
@admin_only
def system():
    cfg = current_app.config
    info = {
        "Environment": cfg["ENV"],
        "Maximum upload (MB)": cfg["MAX_CONTENT_LENGTH"] // (1024 * 1024),
        "Secure cookies": cfg["SESSION_COOKIE_SECURE"],
        "Chatbot mode": "Gemini live" if cfg["GEMINI_API_KEY"] else "Built-in FAQ (no API key)",
    }
    store = current_app.extensions["research"]
    listing = store.output_listing() if store.available() else []
    return render_template("admin/system.html", info=info, listing=listing)
