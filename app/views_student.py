"""Student dashboard, courses, learning progress, certificates and Learning Path Discovery."""
from __future__ import annotations

from datetime import datetime

from flask import (Blueprint, Response, abort, current_app, flash, g, redirect, render_template, request, url_for)

from app import repo, research_view, security
from app.db import execute, query
from app.recommend_bridge import recommendations_for
from app.security import role_required
from app.storage import UploadError

bp = Blueprint("student", __name__, url_prefix="/student")
student_only = role_required("student")


def course_or_404(code):
    c = query("SELECT * FROM courses WHERE code = ? AND is_active = 1", (code.upper(),), one=True)
    if c is None:
        abort(404)
    return c


def parse_deadline(s):
    try:
        return datetime.fromisoformat(s.replace(" ", "T")) if s else None
    except ValueError:
        return None


@bp.get("")
@student_only
def home():
    uid = g.user["id"]
    rows = query("SELECT e.*, c.code, c.title FROM enrolments e JOIN courses c ON c.id = e.course_id "
                 "WHERE e.student_id = ? ORDER BY e.enrolled_at DESC", (uid,))
    enrolled = [{**dict(r), "progress": repo.course_progress(uid, r["course_id"])} for r in rows]
    done = [e for e in enrolled if e["completed_at"]]
    activity = [dict(r) for r in query(
        "SELECT 'Completed lesson: ' || l.title AS text, lp.completed_at AS at FROM lesson_progress lp "
        "JOIN lessons l ON l.id = lp.lesson_id WHERE lp.student_id = ? "
        "UNION ALL SELECT 'Submitted: ' || a.title, s.submitted_at FROM submissions s "
        "JOIN assignments a ON a.id = s.assignment_id WHERE s.student_id = ? ORDER BY at DESC LIMIT 6", (uid, uid))]
    kpis = {"enrolled": len(enrolled), "completed": len(done), "in_progress": len(enrolled) - len(done),
            "overall": round(sum(e["progress"]["percent"] for e in enrolled) / len(enrolled)) if enrolled else 0,
            "badges": query("SELECT COUNT(*) c FROM student_badges WHERE student_id = ?", (uid,), one=True)["c"],
            "certificates": query("SELECT COUNT(*) c FROM certificates WHERE student_id = ?", (uid,), one=True)["c"]}
    return render_template("student/home.html", enrolled=enrolled, kpis=kpis, activity=activity)


@bp.get("/courses")
@student_only
def courses():
    q = request.args.get("q", "").strip()[:50]
    sql, args = "SELECT * FROM courses WHERE is_active = 1", []
    if q:
        sql += " AND (code LIKE ? OR title LIKE ? OR description LIKE ?)"
        args = [f"%{q}%"] * 3
    rows = query(sql + " ORDER BY code", args)
    mine = repo.enrolled_module_codes(g.user["id"])
    pop = {r["code_module"]: r for r in current_app.extensions["research"].popularity().to_dict("records")}
    return render_template("student/courses.html", courses=rows, mine=mine, q=q, pop=pop)


@bp.get("/courses/<code>")
@student_only
def course(code):
    c = course_or_404(code)
    uid = g.user["id"]
    enrolled = repo.student_enrolled(uid, c["id"])
    data = {}
    if enrolled:
        lessons = query("SELECT l.*, (SELECT 1 FROM lesson_progress p WHERE p.lesson_id = l.id AND p.student_id = ?) AS done "
                        "FROM lessons l WHERE course_id = ? ORDER BY position, id", (uid, c["id"]))
        res = query("SELECT * FROM resources WHERE course_id = ? ORDER BY created_at", (c["id"],))
        assigns = query("SELECT a.*, s.id AS sub_id, s.submitted_at, s.score, s.feedback, s.text_answer, s.original_name "
                        "FROM assignments a LEFT JOIN submissions s ON s.assignment_id = a.id AND s.student_id = ? "
                        "WHERE a.course_id = ? ORDER BY a.deadline IS NULL, a.deadline", (uid, c["id"]))
        data = {"lessons": lessons, "resources": res, "assigns": assigns, "progress": repo.course_progress(uid, c["id"]),
                "now": datetime.now()}
    pop = current_app.extensions["research"].popularity()
    prow = pop[pop["code_module"] == c["code"]].to_dict("records")
    return render_template("student/course.html", c=c, enrolled=enrolled, d=data, pop=prow[0] if prow else None,
                           parse_deadline=parse_deadline)


@bp.post("/courses/<code>/enrol")
@student_only
def enrol(code):
    c = course_or_404(code)
    execute("INSERT OR IGNORE INTO enrolments(student_id, course_id) VALUES (?,?)", (g.user["id"], c["id"]))
    repo.award_badges(g.user["id"])
    flash(f"You are enrolled in module {c['code']}.", "success")
    return redirect(url_for("student.course", code=c["code"]))


@bp.post("/lessons/<int:lid>/complete")
@student_only
def complete_lesson(lid):
    l = query("SELECT l.*, c.code FROM lessons l JOIN courses c ON c.id = l.course_id WHERE l.id = ? AND c.is_active = 1",
              (lid,), one=True)
    if l is None:
        abort(404)
    if not repo.student_enrolled(g.user["id"], l["course_id"]):
        abort(403)
    execute("INSERT OR IGNORE INTO lesson_progress(student_id, lesson_id) VALUES (?,?)", (g.user["id"], lid))
    if repo.maybe_complete(g.user["id"], l["course_id"]):
        flash("Module complete — your certificate is ready under My learning.", "success")
    else:
        if repo.certificate_pending_grading(g.user["id"], l["course_id"]):
            flash("Lesson marked complete. Your certificate will be issued once your teacher grades your assignments.", "info")
        else:
            flash("Lesson marked complete.", "success")
    return redirect(url_for("student.course", code=l["code"]))


@bp.post("/assignments/<int:aid>/submit")
@student_only
def submit(aid):
    a = query("SELECT a.*, c.code FROM assignments a JOIN courses c ON c.id = a.course_id WHERE a.id = ? AND c.is_active = 1",
              (aid,), one=True)
    if a is None:
        abort(404)
    uid = g.user["id"]
    if not repo.student_enrolled(uid, a["course_id"]):
        abort(403)
    back = redirect(url_for("student.course", code=a["code"]))
    dl = parse_deadline(a["deadline"])
    if dl and datetime.now() > dl:
        flash("The deadline for this assignment has passed.", "error")
        return back
    text = request.form.get("text_answer", "").strip()
    f = request.files.get("file")
    if len(text) > 5000:
        flash("Keep the written answer under 5000 characters.", "error")
        return back
    if not text and not (f and f.filename):
        flash("Write an answer or attach a file.", "error")
        return back
    meta = {"stored_name": None, "original_name": None}
    if f and f.filename:
        try:
            meta = current_app.extensions["storage"].save(f, "submission")
        except UploadError as e:
            flash(str(e), "error")
            return back
    existing = query("SELECT score FROM submissions WHERE assignment_id = ? AND student_id = ?", (aid, uid), one=True)
    if existing is not None and existing["score"] is not None:
        flash("This submission has already been graded and can no longer be changed.", "error")
        return back
    execute("INSERT INTO submissions(assignment_id, student_id, text_answer, stored_name, original_name) VALUES (?,?,?,?,?) "
            "ON CONFLICT(assignment_id, student_id) DO UPDATE SET text_answer = excluded.text_answer, "
            "stored_name = COALESCE(excluded.stored_name, stored_name), original_name = COALESCE(excluded.original_name, original_name), "
            "submitted_at = datetime('now') WHERE score IS NULL", (aid, uid, text, meta["stored_name"], meta["original_name"]))
    if repo.maybe_complete(uid, a["course_id"]):
        flash("Submitted. Module complete: your certificate is ready.", "success")
    else:
        flash("Assignment submitted.\n" + (
            " Your certificate will be issued once your teacher grades your submission."
            if repo.certificate_pending_grading(uid, a["course_id"]) else ""), "success")
    return back


@bp.get("/learning")
@student_only
def learning():
    uid = g.user["id"]
    rows = query("SELECT e.*, c.code FROM enrolments e JOIN courses c ON c.id = e.course_id WHERE e.student_id = ? "
                 "ORDER BY e.enrolled_at", (uid,))
    prog = []
    for r in rows:
        p = repo.course_progress(uid, r["course_id"])
        pending = (not r["completed_at"]) and repo.certificate_pending_grading(uid, r["course_id"])
        prog.append({**dict(r), "progress": p, "cert_pending_grading": pending})
    certs = query("SELECT ce.*, c.code, c.title FROM certificates ce JOIN courses c ON c.id = ce.course_id WHERE ce.student_id = ? "
                  "ORDER BY ce.issued_at DESC", (uid,))
    badges = query("SELECT b.*, sb.awarded_at FROM badges b LEFT JOIN student_badges sb ON sb.badge_code = b.code "
                   "AND sb.student_id = ? ORDER BY b.code", (uid,))
    return render_template("student/learning.html", prog=prog, certs=certs, badges=badges)


@bp.get("/certificates/<int:cid>/download")
@student_only
def certificate(cid):
    c = query("SELECT ce.*, co.code, co.title FROM certificates ce JOIN courses co ON co.id = ce.course_id WHERE ce.id = ?", (cid,), one=True)
    if c is None or c["student_id"] != g.user["id"]:
        abort(404)                              # never reveal that another student's certificate exists
    inst_name = repo.institution_name_for_cert(g.user["id"], c["course_id"])
    teacher_name = repo.teacher_name_for_cert(c["course_id"])
    pdf = repo.certificate_pdf(c, g.user["full_name"], c["code"],
                               institution_name=inst_name,
                               course_title=c["title"],
                               teacher_name=teacher_name)
    return Response(pdf, mimetype="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename=certificate-{c['certificate_no']}.pdf"})


@bp.get("/discovery")
@student_only
def discovery():
    store = current_app.extensions["research"]
    ctx = research_view.build(store, request.args.get("level"))
    uid = g.user["id"]
    completed, enrolled = repo.completed_module_codes(uid), repo.enrolled_module_codes(uid)
    rec = recommendations_for(store, ctx, completed, enrolled) if ctx["available"] else None
    return render_template("student/discovery.html", r=ctx, rec=rec, completed=sorted(completed),
                           enrolled=sorted(enrolled))
