"""Platform (operational) data helpers: progress, badges, certificates, statistics."""
from __future__ import annotations

import io
import secrets

from app.db import execute, query


# ------------------------------------------------------------------ progress
def course_progress(student_id: int, course_id: int) -> dict:
    lessons = query("SELECT id FROM lessons WHERE course_id = ?", (course_id,))
    assigns = query("SELECT id FROM assignments WHERE course_id = ?", (course_id,))
    done = query("SELECT COUNT(*) c FROM lesson_progress lp JOIN lessons l ON l.id = lp.lesson_id "
                 "WHERE lp.student_id = ? AND l.course_id = ?", (student_id, course_id), one=True)["c"]
    subs = query("SELECT COUNT(*) c FROM submissions s JOIN assignments a ON a.id = s.assignment_id "
                 "WHERE s.student_id = ? AND a.course_id = ?", (student_id, course_id), one=True)["c"]
    total = len(lessons) + len(assigns)
    completed = done + subs
    return {"lessons_total": len(lessons), "lessons_done": done, "assignments_total": len(assigns),
            "assignments_submitted": subs, "total": total, "completed": completed,
            "percent": round(100 * completed / total) if total else 0}


def assignments_all_graded(student_id: int, course_id: int) -> bool:
    """Return True when every submitted assignment in this course has been graded.

    If the course has no assignments this returns True (no grading required).
    If any assignment has been submitted but not yet graded, returns False.
    If any assignment has not been submitted at all, returns False.
    """
    assigns = query("SELECT id FROM assignments WHERE course_id = ?", (course_id,))
    if not assigns:
        return True
    for a in assigns:
        sub = query("SELECT score FROM submissions WHERE assignment_id = ? AND student_id = ?",
                    (a["id"], student_id), one=True)
        if sub is None or sub["score"] is None:
            return False
    return True


def certificate_pending_grading(student_id: int, course_id: int) -> bool:
    """Return True when lessons are all done, assignments all submitted, but grading is still pending."""
    p = course_progress(student_id, course_id)
    if p["total"] == 0 or p["completed"] < p["total"]:
        return False
    return not assignments_all_graded(student_id, course_id)


def award_badges(student_id: int) -> list[str]:
    q1 = lambda sql: query(sql, (student_id,), one=True)[0]                      # noqa: E731
    checks = {
        "first_enrolment": q1("SELECT COUNT(*) FROM enrolments WHERE student_id = ?") >= 1,
        "first_lesson": q1("SELECT COUNT(*) FROM lesson_progress WHERE student_id = ?") >= 1,
        "first_submission": q1("SELECT COUNT(*) FROM submissions WHERE student_id = ?") >= 1,
        "course_completed": q1("SELECT COUNT(*) FROM certificates WHERE student_id = ?") >= 1,
        "three_modules": q1("SELECT COUNT(*) FROM certificates WHERE student_id = ?") >= 3,
    }
    new = []
    for code, ok in checks.items():
        if ok and not query("SELECT 1 FROM student_badges WHERE student_id = ? AND badge_code = ?",
                            (student_id, code), one=True):
            execute("INSERT INTO student_badges(student_id, badge_code) VALUES (?,?)", (student_id, code))
            new.append(code)
    return new


def maybe_complete(student_id: int, course_id: int) -> bool:
    """Complete the enrolment and issue a certificate when all requirements are met.

    Requirements:
    - All lessons completed.
    - All assignments submitted.
    - All submitted assignments graded by a teacher (have a score).
    - If the course has no assignments, completing all lessons is sufficient.
    Duplicate issuance is prevented by the UNIQUE(student_id, course_id) constraint.
    """
    en = query("SELECT * FROM enrolments WHERE student_id = ? AND course_id = ?", (student_id, course_id), one=True)
    if en is None or en["completed_at"]:
        award_badges(student_id)
        return False
    p = course_progress(student_id, course_id)
    if p["total"] > 0 and p["completed"] >= p["total"] and assignments_all_graded(student_id, course_id):
        execute("UPDATE enrolments SET completed_at = datetime('now') WHERE id = ?", (en["id"],))
        no = f"LPS-{secrets.token_hex(4).upper()}-{student_id:04d}{course_id:02d}"
        execute("INSERT OR IGNORE INTO certificates(certificate_no, student_id, course_id) VALUES (?,?,?)",
                (no, student_id, course_id))
        award_badges(student_id)
        return True
    award_badges(student_id)
    return False


def completed_module_codes(student_id: int) -> set[str]:
    rows = query("SELECT c.code FROM enrolments e JOIN courses c ON c.id = e.course_id "
                 "WHERE e.student_id = ? AND e.completed_at IS NOT NULL", (student_id,))
    return {r["code"] for r in rows}


def enrolled_module_codes(student_id: int) -> set[str]:
    rows = query("SELECT c.code FROM enrolments e JOIN courses c ON c.id = e.course_id WHERE e.student_id = ?",
                 (student_id,))
    return {r["code"] for r in rows}


# ------------------------------------------------------------------ access checks
def teacher_teaches(teacher_id: int, course_id: int) -> bool:
    return query("SELECT 1 FROM course_teachers WHERE teacher_id = ? AND course_id = ?",
                 (teacher_id, course_id), one=True) is not None


def student_enrolled(student_id: int, course_id: int) -> bool:
    return query("SELECT 1 FROM enrolments WHERE student_id = ? AND course_id = ?",
                 (student_id, course_id), one=True) is not None


def institution_for_user(user_id: int):
    return query("SELECT * FROM institutions WHERE user_id = ?", (user_id,), one=True)


# ------------------------------------------------------------------ institution identity
def institution_name_for_cert(student_id: int, course_id: int, platform_name: str = "Learning Path Sequence Mining Platform") -> str:
    """Resolve institution name for a certificate using the priority chain:
    1. Institution that the student belongs to AND that offers this course.
    2. Any institution that offers this course.
    3. Platform name fallback.
    Only verified institution records (from the institutions table) are used.
    """
    # Priority 1: student's institution that also offers this course
    row = query(
        "SELECT i.name FROM institution_members im "
        "JOIN institutions i ON i.id = im.institution_id "
        "JOIN institution_courses ic ON ic.institution_id = i.id "
        "WHERE im.user_id = ? AND ic.course_id = ? LIMIT 1",
        (student_id, course_id), one=True)
    if row:
        return row["name"]
    # Priority 2: any institution offering this course
    row = query(
        "SELECT i.name FROM institution_courses ic "
        "JOIN institutions i ON i.id = ic.institution_id "
        "WHERE ic.course_id = ? LIMIT 1",
        (course_id,), one=True)
    if row:
        return row["name"]
    return platform_name


def teacher_name_for_cert(course_id: int) -> str | None:
    """Return the name of one teacher assigned to this course, or None."""
    row = query(
        "SELECT u.full_name FROM course_teachers ct JOIN users u ON u.id = ct.teacher_id "
        "WHERE ct.course_id = ? LIMIT 1",
        (course_id,), one=True)
    return row["full_name"] if row else None


# ------------------------------------------------------------------ certificate PDF
def certificate_pdf(cert, student_name: str, course_code: str,
                    institution_name: str | None = None,
                    course_title: str | None = None,
                    teacher_name: str | None = None) -> bytes:
    """Render a professional landscape-orientation certificate PDF.

    Parameters
    ----------
    cert            : certificate row dict (must have certificate_no, issued_at).
    student_name    : student's full name from their account.
    course_code     : OULAD module code (e.g. "AAA").
    institution_name: verified institution name; falls back to platform name.
    course_title    : course title for display; falls back to code.
    teacher_name    : authorising teacher name; omitted if None.
    """
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.colors import HexColor
    from reportlab.pdfgen import canvas as rl_canvas

    inst = (institution_name or "Learning Path Sequence Mining Platform")[:80]
    display_course = (course_title or f"OULAD module {course_code}")[:80]
    issued = str(cert["issued_at"])[:10]

    NAVY   = HexColor("#0B2545")
    GOLD   = HexColor("#D4A017")
    LGREY  = HexColor("#F5F5F5")
    WHITE  = HexColor("#FFFFFF")

    buf = io.BytesIO()
    w, h = landscape(A4)        # 841.9 × 595.3 pt
    c = rl_canvas.Canvas(buf, pagesize=(w, h))

    # --- background wash ---
    c.setFillColor(LGREY)
    c.rect(0, 0, w, h, fill=1, stroke=0)

    # --- outer navy border ---
    c.setStrokeColor(NAVY)
    c.setFillColor(WHITE)
    c.setLineWidth(8)
    c.roundRect(24, 24, w - 48, h - 48, 8, fill=1, stroke=1)

    # --- gold inner frame ---
    c.setStrokeColor(GOLD)
    c.setLineWidth(2.5)
    c.roundRect(38, 38, w - 76, h - 76, 4, fill=0, stroke=1)

    # --- header band ---
    c.setFillColor(NAVY)
    c.rect(38, h - 110, w - 76, 72, fill=1, stroke=0)

    # Institution name in header
    c.setFillColor(GOLD)
    c.setFont("Times-Bold", 15)
    c.drawCentredString(w / 2, h - 72, inst.upper())

    # --- CERTIFICATE OF COMPLETION ---
    c.setFillColor(NAVY)
    c.setFont("Times-Bold", 32)
    c.drawCentredString(w / 2, h - 162, "CERTIFICATE OF COMPLETION")

    # gold rule under title
    c.setStrokeColor(GOLD)
    c.setLineWidth(1.5)
    c.line(w * 0.25, h - 174, w * 0.75, h - 174)

    # --- body text ---
    c.setFillColor(NAVY)
    c.setFont("Helvetica", 13)
    c.drawCentredString(w / 2, h - 206, "This certificate is proudly presented to")

    # Student name
    c.setFont("Times-Bold", 28)
    c.drawCentredString(w / 2, h - 248, student_name[:60])

    # gold underline for name
    name_w = c.stringWidth(student_name[:60], "Times-Bold", 28)
    c.setStrokeColor(GOLD)
    c.setLineWidth(1)
    c.line(w / 2 - name_w / 2, h - 254, w / 2 + name_w / 2, h - 254)

    # Course line
    c.setFillColor(NAVY)
    c.setFont("Helvetica", 12)
    c.drawCentredString(w / 2, h - 282, f"for successfully completing all lessons and assignments of")
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(w / 2, h - 302, f"{display_course} ({course_code})")
    c.setFont("Helvetica", 11)
    c.drawCentredString(w / 2, h - 320, "on the Learning Path Sequence Mining for Capacity Building platform.")

    # --- signature area ---
    sig_y = 130
    c.setStrokeColor(NAVY)
    c.setLineWidth(0.75)

    # Left: date
    c.line(w * 0.18, sig_y, w * 0.42, sig_y)
    c.setFont("Helvetica", 10)
    c.setFillColor(NAVY)
    c.drawCentredString(w * 0.30, sig_y - 14, f"Date of Completion: {issued}")

    # Right: authorised by
    c.line(w * 0.58, sig_y, w * 0.82, sig_y)
    if teacher_name:
        c.drawCentredString(w * 0.70, sig_y - 14, teacher_name)
        c.setFont("Helvetica-Oblique", 9)
        c.drawCentredString(w * 0.70, sig_y - 26, "Authorised by")
    else:
        c.drawCentredString(w * 0.70, sig_y - 14, inst)
        c.setFont("Helvetica-Oblique", 9)
        c.drawCentredString(w * 0.70, sig_y - 26, "Issued by")

    # --- certificate number ---
    c.setFont("Helvetica", 9)
    c.setFillColor(NAVY)
    c.drawCentredString(w / 2, 56, f"Certificate No. {cert['certificate_no']}")

    # --- disclaimer ---
    c.setFont("Helvetica-Oblique", 8)
    c.setFillColor(HexColor("#666666"))
    c.drawCentredString(w / 2, 42,
        "Platform-issued certificate only. It is not an Open University qualification and is not externally verified.")

    c.showPage()
    c.save()
    return buf.getvalue()
