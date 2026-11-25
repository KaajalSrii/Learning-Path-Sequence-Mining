"""Teacher dashboard: modules, content management, student progress, grading, Sequence Analytics."""
from __future__ import annotations

from datetime import datetime

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from app import repo, research_view
from app.db import execute, query
from app.security import log_action, role_required
from app.storage import UploadError

bp = Blueprint("teacher", __name__, url_prefix="/teacher")
teacher_only = role_required("teacher")


def my_course_or_403(code):
    c = query("SELECT * FROM courses WHERE code = ?", (code.upper(),), one=True)
    if c is None:
        abort(404)
    if not repo.teacher_teaches(g.user["id"], c["id"]):
        abort(403)
    return c


def owned(table, id_, col="created_by"):
    row = query(f"SELECT t.*, c.code FROM {table} t JOIN courses c ON c.id = t.course_id WHERE t.id = ?", (id_,), one=True)  # noqa: S608 (table is a constant)
    if row is None:
        abort(404)
    if not repo.teacher_teaches(g.user["id"], row["course_id"]) or row[col] != g.user["id"]:
        abort(403)
    return row


def clean_deadline(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace(" ", "T")).strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return "invalid"


@bp.get("")
@teacher_only
def home():
    uid = g.user["id"]
    k = query("SELECT COUNT(DISTINCT e.student_id) students, COUNT(e.id) enrolments, "
              "SUM(e.completed_at IS NOT NULL) completed FROM enrolments e JOIN course_teachers t ON t.course_id = e.course_id "
              "WHERE t.teacher_id = ?", (uid,), one=True)
    mods = query("SELECT c.code, (SELECT COUNT(*) FROM enrolments e WHERE e.course_id = c.id) n, "
                 "(SELECT COUNT(*) FROM enrolments e WHERE e.course_id = c.id AND e.completed_at IS NOT NULL) done "
                 "FROM courses c JOIN course_teachers t ON t.course_id = c.id WHERE t.teacher_id = ? ORDER BY c.code", (uid,))
    pending = query("SELECT COUNT(*) c FROM submissions s JOIN assignments a ON a.id = s.assignment_id "
                    "JOIN course_teachers t ON t.course_id = a.course_id WHERE t.teacher_id = ? AND s.score IS NULL", (uid,), one=True)["c"]
    recent = query("SELECT u.full_name, a.title, s.submitted_at FROM submissions s JOIN assignments a ON a.id = s.assignment_id "
                   "JOIN users u ON u.id = s.student_id JOIN course_teachers t ON t.course_id = a.course_id "
                   "WHERE t.teacher_id = ? ORDER BY s.submitted_at DESC LIMIT 6", (uid,))
    return render_template("teacher/home.html", k=k, mods=mods, pending=pending, recent=recent)


@bp.get("/modules")
@teacher_only
def modules():
    rows = query("SELECT c.*, EXISTS(SELECT 1 FROM course_teachers t WHERE t.course_id = c.id AND t.teacher_id = ?) AS mine "
                 "FROM courses c WHERE c.is_active = 1 ORDER BY c.code", (g.user["id"],))
    return render_template("teacher/modules.html", rows=rows)


@bp.post("/modules/<code>/teach")
@teacher_only
def teach(code):
    c = query("SELECT * FROM courses WHERE code = ? AND is_active = 1", (code.upper(),), one=True)
    if c is None:
        abort(404)
    if request.form.get("action") == "leave":
        execute("DELETE FROM course_teachers WHERE course_id = ? AND teacher_id = ?", (c["id"], g.user["id"]))
        flash(f"You no longer manage module {c['code']}.", "success")
    else:
        execute("INSERT OR IGNORE INTO course_teachers(course_id, teacher_id) VALUES (?,?)", (c["id"], g.user["id"]))
        flash(f"You now manage module {c['code']}.", "success")
    return redirect(url_for("teacher.modules"))


@bp.get("/modules/<code>")
@teacher_only
def manage(code):
    c = my_course_or_403(code)
    uid = g.user["id"]
    lessons = query("SELECT * FROM lessons WHERE course_id = ? ORDER BY position, id", (c["id"],))
    res = query("SELECT * FROM resources WHERE course_id = ? ORDER BY created_at", (c["id"],))
    assigns = query("SELECT a.*, (SELECT COUNT(*) FROM submissions s WHERE s.assignment_id = a.id) n_sub, "
                    "(SELECT COUNT(*) FROM submissions s WHERE s.assignment_id = a.id AND s.score IS NULL) n_pending "
                    "FROM assignments a WHERE course_id = ? ORDER BY a.deadline IS NULL, a.deadline", (c["id"],))
    stu = []
    for r in query("SELECT u.id, u.full_name, u.email, e.enrolled_at, e.completed_at FROM enrolments e "
                   "JOIN users u ON u.id = e.student_id WHERE e.course_id = ? ORDER BY u.full_name", (c["id"],)):
        p = repo.course_progress(r["id"], c["id"])
        age = (datetime.now() - datetime.fromisoformat(r["enrolled_at"])).days if r["enrolled_at"] else 0
        stu.append({**dict(r), "progress": p, "needs_support": (not r["completed_at"]) and p["percent"] < 25 and age >= 7})
    return render_template("teacher/manage.html", c=c, lessons=lessons, res=res, assigns=assigns, students=stu, uid=uid)


@bp.post("/modules/<code>/lessons")
@teacher_only
def add_lesson(code):
    c = my_course_or_403(code)
    title = request.form.get("title", "").strip()
    if not 1 <= len(title) <= 150:
        flash("Enter a lesson title (up to 150 characters).", "error")
    else:
        pos = query("SELECT COALESCE(MAX(position), 0) + 1 p FROM lessons WHERE course_id = ?", (c["id"],), one=True)["p"]
        execute("INSERT INTO lessons(course_id, title, content, position, created_by) VALUES (?,?,?,?,?)",
                (c["id"], title, request.form.get("content", "")[:10000], pos, g.user["id"]))
        flash("Lesson added.", "success")
    return redirect(url_for("teacher.manage", code=c["code"]))


@bp.post("/lessons/<int:lid>/edit")
@teacher_only
def edit_lesson(lid):
    l = owned("lessons", lid)
    title = request.form.get("title", "").strip()
    if 1 <= len(title) <= 150:
        execute("UPDATE lessons SET title = ?, content = ? WHERE id = ?", (title, request.form.get("content", "")[:10000], lid))
        flash("Lesson updated.", "success")
    else:
        flash("Enter a lesson title (up to 150 characters).", "error")
    return redirect(url_for("teacher.manage", code=l["code"]))


@bp.post("/lessons/<int:lid>/delete")
@teacher_only
def delete_lesson(lid):
    l = owned("lessons", lid)
    execute("DELETE FROM lessons WHERE id = ?", (lid,))
    flash("Lesson deleted.", "success")
    return redirect(url_for("teacher.manage", code=l["code"]))


@bp.post("/modules/<code>/resources")
@teacher_only
def add_resource(code):
    c = my_course_or_403(code)
    back = redirect(url_for("teacher.manage", code=c["code"]))
    kind = request.form.get("kind", "material")
    title = request.form.get("title", "").strip()
    f = request.files.get("file")
    lesson_id = request.form.get("lesson_id") or None
    if kind not in ("video", "material") or not 1 <= len(title) <= 150 or not f or not f.filename:
        flash("Enter a title, choose video or material, and select a file.", "error")
        return back
    if lesson_id and not query("SELECT 1 FROM lessons WHERE id = ? AND course_id = ?", (lesson_id, c["id"]), one=True):
        flash("That lesson does not belong to this module.", "error")
        return back
    try:
        meta = current_app.extensions["storage"].save(f, kind)
    except UploadError as e:
        flash(str(e), "error")
        return back
    execute("INSERT INTO resources(course_id, lesson_id, title, kind, stored_name, original_name, size_bytes, uploaded_by) "
            "VALUES (?,?,?,?,?,?,?,?)", (c["id"], lesson_id, title, kind, meta["stored_name"], meta["original_name"],
                                         meta["size_bytes"], g.user["id"]))
    log_action("upload", f"{kind} {meta['original_name']} -> {c['code']}")
    flash("File uploaded.", "success")
    return back


@bp.post("/resources/<int:rid>/delete")
@teacher_only
def delete_resource(rid):
    r = owned("resources", rid, col="uploaded_by")
    try:
        current_app.extensions["storage"].path_for(r["stored_name"]).unlink(missing_ok=True)
    except (UploadError, OSError):
        pass
    execute("DELETE FROM resources WHERE id = ?", (rid,))
    flash("File deleted.", "success")
    return redirect(url_for("teacher.manage", code=r["code"]))


@bp.post("/modules/<code>/assignments")
@teacher_only
def add_assignment(code):
    c = my_course_or_403(code)
    title, dl = request.form.get("title", "").strip(), clean_deadline(request.form.get("deadline", "").strip())
    try:
        mx = int(request.form.get("max_score", "100"))
    except ValueError:
        mx = 0
    if not 1 <= len(title) <= 150 or dl == "invalid" or not 1 <= mx <= 1000:
        flash("Enter a title, a valid deadline (or none) and a maximum score between 1 and 1000.", "error")
    else:
        execute("INSERT INTO assignments(course_id, title, description, deadline, max_score, created_by) VALUES (?,?,?,?,?,?)",
                (c["id"], title, request.form.get("description", "")[:5000], dl, mx, g.user["id"]))
        flash("Assignment created.", "success")
    return redirect(url_for("teacher.manage", code=c["code"]))


@bp.post("/assignments/<int:aid>/edit")
@teacher_only
def edit_assignment(aid):
    a = owned("assignments", aid)
    title, dl = request.form.get("title", "").strip(), clean_deadline(request.form.get("deadline", "").strip())
    if 1 <= len(title) <= 150 and dl != "invalid":
        execute("UPDATE assignments SET title = ?, description = ?, deadline = ? WHERE id = ?",
                (title, request.form.get("description", "")[:5000], dl, aid))
        flash("Assignment updated.", "success")
    else:
        flash("Enter a title and a valid deadline (or none).", "error")
    return redirect(url_for("teacher.manage", code=a["code"]))


@bp.post("/assignments/<int:aid>/delete")
@teacher_only
def delete_assignment(aid):
    a = owned("assignments", aid)
    execute("DELETE FROM assignments WHERE id = ?", (aid,))
    flash("Assignment deleted.", "success")
    return redirect(url_for("teacher.manage", code=a["code"]))


@bp.get("/assignments/<int:aid>/submissions")
@teacher_only
def submissions(aid):
    a = query("SELECT a.*, c.code FROM assignments a JOIN courses c ON c.id = a.course_id WHERE a.id = ?", (aid,), one=True)
    if a is None:
        abort(404)
    if not repo.teacher_teaches(g.user["id"], a["course_id"]):
        abort(403)
    rows = query("SELECT s.*, u.full_name FROM submissions s JOIN users u ON u.id = s.student_id "
                 "WHERE s.assignment_id = ? ORDER BY s.submitted_at", (aid,))
    return render_template("teacher/submissions.html", a=a, rows=rows)


@bp.post("/submissions/<int:sid>/grade")
@teacher_only
def grade(sid):
    s = query("SELECT s.*, a.course_id, a.max_score, a.id aid FROM submissions s JOIN assignments a ON a.id = s.assignment_id "
              "WHERE s.id = ?", (sid,), one=True)
    if s is None:
        abort(404)
    if not repo.teacher_teaches(g.user["id"], s["course_id"]):
        abort(403)
    try:
        score = int(request.form.get("score", ""))
    except ValueError:
        score = -1
    if not 0 <= score <= s["max_score"]:
        flash(f"Enter a score between 0 and {s['max_score']}.", "error")
    else:
        execute("UPDATE submissions SET score = ?, feedback = ?, graded_by = ?, graded_at = datetime('now') WHERE id = ?",
                (score, request.form.get("feedback", "")[:2000], g.user["id"], sid))
        log_action("graded", f"submission {sid}")
        flash("Grade and feedback saved.", "success")
        # Trigger deferred certificate issuance: if this was the last ungraded submission
        # for the student's course, maybe_complete will now pass the grading check.
        repo.maybe_complete(s["student_id"], s["course_id"])
    return redirect(url_for("teacher.submissions", aid=s["aid"]))


@bp.get("/analytics")
@teacher_only
def analytics():
    store = current_app.extensions["research"]
    ctx = research_view.build(store, request.args.get("level"))
    mine = query("SELECT c.code, (SELECT COUNT(*) FROM enrolments e WHERE e.course_id = c.id) n FROM courses c "
                 "JOIN course_teachers t ON t.course_id = c.id WHERE t.teacher_id = ? ORDER BY c.code", (g.user["id"],))
    return render_template("teacher/analytics.html", r=ctx, mine=mine)
