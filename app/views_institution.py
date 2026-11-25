"""Institution dashboard: members, offered modules, platform analytics and Learning Path Insights."""
from __future__ import annotations

import csv
import io

from flask import Blueprint, Response, abort, current_app, flash, g, redirect, render_template, request, url_for

from app import charts, repo, research_view
from app.db import execute, query
from app.security import log_action, role_required

bp = Blueprint("institution", __name__, url_prefix="/institution")
inst_only = role_required("institution")


def my_institution():
    i = repo.institution_for_user(g.user["id"])
    if i is None:
        abort(404)
    return i


def safe_cell(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


def member_stats(inst_id):
    per_module = query(
        "SELECT c.code, COUNT(e.id) enrolled, COALESCE(SUM(e.completed_at IS NOT NULL), 0) completed FROM enrolments e "
        "JOIN courses c ON c.id = e.course_id JOIN institution_members m ON m.user_id = e.student_id "
        "AND m.institution_id = ? AND m.member_role = 'student' GROUP BY c.code ORDER BY c.code", (inst_id,))
    monthly = query("SELECT strftime('%Y-%m', e.enrolled_at) m, COUNT(*) n FROM enrolments e JOIN institution_members m "
                    "ON m.user_id = e.student_id AND m.institution_id = ? AND m.member_role = 'student' GROUP BY m ORDER BY m", (inst_id,))
    done = query("SELECT strftime('%Y-%m', e.completed_at) m, COUNT(*) n FROM enrolments e JOIN institution_members m "
                 "ON m.user_id = e.student_id AND m.institution_id = ? AND m.member_role = 'student' "
                 "WHERE e.completed_at IS NOT NULL GROUP BY m ORDER BY m", (inst_id,))
    return per_module, monthly, done


@bp.get("")
@inst_only
def home():
    i = my_institution()
    cnt = lambda role: query("SELECT COUNT(*) c FROM institution_members WHERE institution_id = ? AND member_role = ?",   # noqa: E731
                             (i["id"], role), one=True)["c"]
    per_module, monthly, done = member_stats(i["id"])
    offered = query("SELECT COUNT(*) c FROM institution_courses WHERE institution_id = ?", (i["id"],), one=True)["c"]
    certs = query("SELECT COUNT(*) c FROM certificates ce JOIN institution_members m ON m.user_id = ce.student_id "
                  "AND m.institution_id = ? AND m.member_role = 'student'", (i["id"],), one=True)["c"]
    ch = {"enrol": charts.hbar([(r["m"], r["n"]) for r in monthly], "Platform enrolments by month (your students)", color=charts.ROYAL),
          "done": charts.hbar([(r["m"], r["n"]) for r in done], "Platform completions by month (your students)", color=charts.TEAL),
          "mod": charts.hbar([(r["code"], r["enrolled"]) for r in per_module], "Platform enrolments by module (your students)", color=charts.NAVY)}
    return render_template("institution/home.html", i=i, teachers=cnt("teacher"), students=cnt("student"), offered=offered,
                           certs=certs, per_module=per_module, charts=ch)


@bp.post("/profile")
@inst_only
def profile():
    i = my_institution()
    name = request.form.get("name", "").strip()
    if 2 <= len(name) <= 150:
        execute("UPDATE institutions SET name = ?, description = ? WHERE id = ?", (name, request.form.get("description", "")[:1000], i["id"]))
        flash("Institution profile updated.", "success")
    else:
        flash("Enter an institution name (2 to 150 characters).", "error")
    return redirect(url_for("institution.home"))


@bp.get("/people")
@inst_only
def people():
    i = my_institution()
    rows = query("SELECT u.id, u.full_name, u.email, m.member_role, m.added_at, "
                 "(SELECT COUNT(*) FROM enrolments e WHERE e.student_id = u.id) enrolments, "
                 "(SELECT COUNT(*) FROM enrolments e WHERE e.student_id = u.id AND e.completed_at IS NOT NULL) completed "
                 "FROM institution_members m JOIN users u ON u.id = m.user_id WHERE m.institution_id = ? "
                 "ORDER BY m.member_role, u.full_name", (i["id"],))
    return render_template("institution/people.html", rows=rows)


@bp.post("/people/add")
@inst_only
def add_member():
    i = my_institution()
    email = request.form.get("email", "").strip().lower()
    u = query("SELECT * FROM users WHERE email = ? AND is_active = 1 AND role IN ('student','teacher')", (email,), one=True)
    if u is None:
        flash("No active student or teacher account matches that email.", "error")
    else:
        execute("INSERT OR IGNORE INTO institution_members(institution_id, user_id, member_role) VALUES (?,?,?)",
                (i["id"], u["id"], u["role"]))
        log_action("institution_add_member", f"institution={i['id']} user={u['id']}")
        flash(f"{u['full_name']} was added as a {u['role']}.", "success")
    return redirect(url_for("institution.people"))


@bp.post("/people/<int:uid>/remove")
@inst_only
def remove_member(uid):
    i = my_institution()
    execute("DELETE FROM institution_members WHERE institution_id = ? AND user_id = ?", (i["id"], uid))
    flash("Member removed.", "success")
    return redirect(url_for("institution.people"))


@bp.route("/courses", methods=["GET", "POST"])
@inst_only
def courses():
    i = my_institution()
    if request.method == "POST":
        chosen = set(request.form.getlist("code"))
        valid = {r["code"]: r["id"] for r in query("SELECT id, code FROM courses WHERE is_active = 1")}
        execute("DELETE FROM institution_courses WHERE institution_id = ?", (i["id"],))
        for code in chosen & set(valid):
            execute("INSERT INTO institution_courses(institution_id, course_id) VALUES (?,?)", (i["id"], valid[code]))
        flash("Offered modules updated.", "success")
        return redirect(url_for("institution.courses"))
    rows = query("SELECT c.*, EXISTS(SELECT 1 FROM institution_courses ic WHERE ic.course_id = c.id AND ic.institution_id = ?) offered "
                 "FROM courses c WHERE c.is_active = 1 ORDER BY c.code", (i["id"],))
    per_module, _, _ = member_stats(i["id"])
    return render_template("institution/courses.html", rows=rows, stats={r["code"]: r for r in per_module})


@bp.get("/insights")
@inst_only
def insights():
    ctx = research_view.build(current_app.extensions["research"], request.args.get("level"))
    i = my_institution()
    offered = [r["code"] for r in query("SELECT c.code FROM institution_courses ic JOIN courses c ON c.id = ic.course_id "
                                        "WHERE ic.institution_id = ? ORDER BY c.code", (i["id"],))]
    return render_template("institution/insights.html", r=ctx, offered=offered)


def _csv(rows, header, name):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow([safe_cell(v) for v in r])
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={name}"})


@bp.get("/report/sequences.csv")
@inst_only
def report_sequences():
    ctx = research_view.build(current_app.extensions["research"], request.args.get("level"))
    if not ctx["available"]:
        abort(404)
    cols = ["rank", "pattern", "support_count", "support_rel", "confidence_completion", "lift_completion",
            "withdrawal_rate", "withdrawal_lift", "failure_rate", "q_completion"]
    return _csv([[r.get(c) for c in cols] for r in ctx["ranked"]], cols, f"ranked_sequences_L{ctx['level']}.csv")


@bp.get("/report/platform.csv")
@inst_only
def report_platform():
    i = my_institution()
    per_module, _, _ = member_stats(i["id"])
    return _csv([[r["code"], r["enrolled"], r["completed"]] for r in per_module],
                ["module", "platform_enrolments", "platform_completions"], "platform_members.csv")
