"""
Application tests (Phases 3-4): authentication, CSRF, role-based access control, platform workflows,
uploads, research integration, chatbot and security headers.

ALL DATA HERE IS INVENTED TEST DATA. Research outputs used by the app tests are produced by running the
real engine on a tiny OULAD-SHAPED synthetic fixture; they are NOT real OULAD results.
"""
import hashlib
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_research_engine as TR  # noqa: E402
from app import charts, create_app, security  # noqa: E402
from app.config import load_config  # noqa: E402
from app.db import execute, migrate, query  # noqa: E402
from app.research_store import ResearchStore  # noqa: E402
from research_engine.config import ResearchConfig  # noqa: E402
from research_engine.pipeline import run_pipeline  # noqa: E402

PW = "Passw0rd!"
_R: dict = {}


def research_dir() -> Path:
    if "d" not in _R:
        root = Path(tempfile.mkdtemp())
        raw = root / "raw"; raw.mkdir()
        TR.write_oulad_shaped_fixture(raw)
        run_pipeline(raw, root / "research", root / "proc",
                     ResearchConfig(min_support_count=5, cv_folds=3, cluster_k_max=5, cluster_stability_seeds=2))
        _R["d"] = root / "research"
    return _R["d"]


def make_app(tmp, research=True, **over):
    security.reset_rate_limits()
    cfg = {"TESTING": True, "INSTANCE_DIR": str(tmp / "inst"), "DATABASE": str(tmp / "inst" / "t.db"),
           "UPLOAD_DIR": str(tmp / "inst" / "up"), "PASSWORD_HASH_METHOD": "pbkdf2:sha256:1000",
           "SECRET_KEY": "test-secret", "RESEARCH_DIR": str(research_dir() if research else tmp / "none"),
           "GEMINI_API_KEY": ""}
    cfg.update(over)
    return create_app(cfg)


def add_user(app, email, role, name=None, active=1):
    with app.app_context():
        uid = execute("INSERT INTO users(email, password_hash, full_name, role, is_active) VALUES (?,?,?,?,?)",
                      (email, security.hash_password(PW), name or email.split("@")[0], role, active))
        if role == "institution":
            execute("INSERT INTO institutions(user_id, name) VALUES (?,?)", (uid, f"Org {email}"))
    return uid


def tok(c):
    r = c.get("/login")
    if r.status_code == 302:
        r = c.get("/account")
    return re.search(r'name="csrf" content="([^"]+)"', r.get_data(as_text=True)).group(1)


def post(c, url, data=None, **kw):
    d = dict(data or {})
    d["_csrf"] = tok(c)
    return c.post(url, data=d, **kw)


def client(app, email):
    c = app.test_client()
    r = post(c, "/login", {"email": email, "password": PW})
    assert r.status_code == 302, (email, r.status_code)
    return c


def users(app, **over):
    ids = {r: add_user(app, f"{r}@x.com", r) for r in ("student", "teacher", "institution", "admin")}
    return ids


def q(app, sql, args=(), one=False):
    with app.app_context():
        r = query(sql, args, one=one)
        return dict(r) if (one and r) else ([dict(x) for x in r] if not one else None)


def file(b, name):
    return (io.BytesIO(b), name)


PDF, PNG = b"%PDF-1.4 test", b"\x89PNG\r\n\x1a\n" + b"0" * 20
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"0" * 40


# ======================================================================= authentication
def test_register_login_logout_flow_and_password_hashing(tmp_path):
    app = make_app(tmp_path)
    c = app.test_client()
    r = post(c, "/register", {"full_name": "Asha", "email": "asha@x.com", "role": "student",
                              "password": PW, "confirm": PW})
    assert r.status_code == 302 and r.headers["Location"].endswith("/student")
    row = q(app, "SELECT * FROM users WHERE email = 'asha@x.com'", one=True)
    assert row["password_hash"] != PW and row["password_hash"].startswith("pbkdf2:") and PW not in row["password_hash"]
    assert c.get("/student").status_code == 200
    r = post(c, "/logout")
    assert r.status_code == 302
    assert c.get("/student").status_code == 302                         # session is gone
    r = post(c, "/login", {"email": "asha@x.com", "password": PW})
    assert r.status_code == 302


def test_registration_validation_and_no_self_service_admin(tmp_path):
    app = make_app(tmp_path)
    c = app.test_client()
    base = {"full_name": "A", "email": "a@x.com", "role": "student", "password": PW, "confirm": PW}
    for bad, why in [({"password": "short1", "confirm": "short1"}, "short"), ({"password": "onlyletters", "confirm": "onlyletters"}, "no digit"),
                     ({"confirm": "Different1"}, "mismatch"), ({"email": "not-an-email"}, "email"),
                     ({"role": "admin"}, "admin"), ({"role": "institution", "organisation": ""}, "org")]:
        r = post(c, "/register", {**base, **bad})
        assert r.status_code == 400, why
    assert q(app, "SELECT COUNT(*) n FROM users", one=True)["n"] == 0
    assert post(c, "/register", base).status_code == 302
    c2 = app.test_client()
    assert post(c2, "/register", base).status_code == 400              # duplicate email


def test_login_rate_limit_inactive_user_and_open_redirect(tmp_path):
    app = make_app(tmp_path)
    add_user(app, "u@x.com", "student"); add_user(app, "off@x.com", "student", active=0)
    c = app.test_client()
    for _ in range(5):
        assert post(c, "/login", {"email": "u@x.com", "password": "wrong"}).status_code == 401
    assert post(c, "/login", {"email": "u@x.com", "password": PW}).status_code == 429   # even the right password
    security.reset_rate_limits()
    assert post(app.test_client(), "/login", {"email": "off@x.com", "password": PW}).status_code == 401
    c3 = app.test_client()
    r = post(c3, "/login", {"email": "u@x.com", "password": PW, "next": "//evil.example/x"})
    assert r.status_code == 302 and "evil" not in r.headers["Location"]


def test_deactivated_user_session_is_revoked(tmp_path):
    app = make_app(tmp_path)
    uid = add_user(app, "u@x.com", "student")
    c = client(app, "u@x.com")
    assert c.get("/student").status_code == 200
    with app.app_context():
        execute("UPDATE users SET is_active = 0 WHERE id = ?", (uid,))
    assert c.get("/student").status_code == 302


def test_csrf_is_required_for_every_post(tmp_path):
    app = make_app(tmp_path)
    add_user(app, "u@x.com", "student")
    c = app.test_client()
    assert c.post("/login", data={"email": "u@x.com", "password": PW}).status_code == 400
    assert c.post("/login", data={"email": "u@x.com", "password": PW, "_csrf": "forged"}).status_code == 400
    cl = client(app, "u@x.com")
    assert cl.post("/student/courses/AAA/enrol").status_code == 400
    assert cl.post("/api/chat", json={"message": "hi"}).status_code == 400


# ======================================================================= access control
PROTECTED = {"student": ["/student", "/student/courses", "/student/discovery", "/student/learning"],
             "teacher": ["/teacher", "/teacher/modules", "/teacher/analytics"],
             "institution": ["/institution", "/institution/people", "/institution/insights", "/institution/report/platform.csv"],
             "admin": ["/admin", "/admin/users", "/admin/research", "/admin/logs", "/admin/system", "/admin/courses"]}


def test_every_role_sees_only_its_own_dashboard(tmp_path):
    app = make_app(tmp_path)
    users(app)
    anon = app.test_client()
    for role, urls in PROTECTED.items():
        c = client(app, f"{role}@x.com")
        for owner, ulist in PROTECTED.items():
            for u in ulist:
                want = 200 if owner == role else 403
                assert c.get(u).status_code == want, (role, u)
        for u in ulist:
            pass
    for urls in PROTECTED.values():
        for u in urls:
            r = anon.get(u)
            assert r.status_code == 302 and "/login" in r.headers["Location"], u


def test_student_cannot_post_to_privileged_endpoints_even_with_valid_csrf(tmp_path):
    app = make_app(tmp_path)
    ids = users(app)
    c = client(app, "student@x.com")
    assert post(c, f"/admin/users/{ids['teacher']}/role", {"role": "admin"}).status_code == 403
    assert post(c, f"/admin/users/{ids['teacher']}/active").status_code == 403
    assert post(c, "/teacher/modules/AAA/lessons", {"title": "x"}).status_code == 403
    assert post(c, "/institution/people/add", {"email": "teacher@x.com"}).status_code == 403
    assert q(app, "SELECT role FROM users WHERE id = ?", (ids["teacher"],), one=True)["role"] == "teacher"


def test_admin_role_management_and_self_protection(tmp_path):
    app = make_app(tmp_path)
    ids = users(app)
    c = client(app, "admin@x.com")
    post(c, f"/admin/users/{ids['student']}/role", {"role": "teacher"})
    assert q(app, "SELECT role FROM users WHERE id = ?", (ids["student"],), one=True)["role"] == "teacher"
    assert client(app, "student@x.com").get("/teacher").status_code == 200          # new role takes effect
    post(c, f"/admin/users/{ids['admin']}/role", {"role": "student"})
    post(c, f"/admin/users/{ids['admin']}/active")
    me = q(app, "SELECT role, is_active FROM users WHERE id = ?", (ids["admin"],), one=True)
    assert me == {"role": "admin", "is_active": 1}
    post(c, f"/admin/users/{ids['teacher']}/active")
    assert post(app.test_client(), "/login", {"email": "teacher@x.com", "password": PW}).status_code == 401
    assert q(app, "SELECT COUNT(*) n FROM audit_logs WHERE action = 'role_changed'", one=True)["n"] == 1


def test_error_pages_are_custom(tmp_path):
    app = make_app(tmp_path)
    add_user(app, "s@x.com", "student")
    c = client(app, "s@x.com")
    r = c.get("/admin")
    assert r.status_code == 403 and "Access denied" in r.get_data(as_text=True)
    r = c.get("/student/courses/ZZZ")
    assert r.status_code == 404 and "Page not found" in r.get_data(as_text=True)


# ======================================================================= platform workflows
def setup_module_content(app):
    ids = users(app)
    t = client(app, "teacher@x.com")
    post(t, "/teacher/modules/AAA/teach")
    post(t, "/teacher/modules/AAA/lessons", {"title": "Lesson 1", "content": "Hello"})
    post(t, "/teacher/modules/AAA/assignments", {"title": "Task 1", "max_score": "50"})
    lid = q(app, "SELECT id FROM lessons", one=True)["id"]
    aid = q(app, "SELECT id FROM assignments", one=True)["id"]
    return ids, t, lid, aid


def test_enrolment_progress_certificate_and_badges(tmp_path):
    """Certificate requires all lessons done, all assignments submitted AND graded."""
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    s = client(app, "student@x.com")
    post(s, "/student/courses/AAA/enrol"); post(s, "/student/courses/AAA/enrol")            # idempotent
    assert q(app, "SELECT COUNT(*) n FROM enrolments", one=True)["n"] == 1
    post(s, f"/student/lessons/{lid}/complete")
    assert "50%" in s.get("/student/courses/AAA").get_data(as_text=True)
    assert q(app, "SELECT COUNT(*) n FROM certificates", one=True)["n"] == 0
    post(s, f"/student/assignments/{aid}/submit", {"text_answer": "my answer"})
    # Submitted but not yet graded — no certificate yet
    assert q(app, "SELECT COUNT(*) n FROM certificates", one=True)["n"] == 0
    assert q(app, "SELECT completed_at FROM enrolments", one=True)["completed_at"] is None
    # Pending grading state appears on the learning page
    page = s.get("/student/learning").get_data(as_text=True)
    assert "Pending grading" in page
    # Teacher grades the submission → certificate issued automatically
    with app.app_context():
        sid = query("SELECT id FROM submissions", one=True)["id"]
    post(t, f"/teacher/submissions/{sid}/grade", {"score": "40", "feedback": "Good"})
    cert = q(app, "SELECT * FROM certificates", one=True)
    assert cert and cert["student_id"] == ids["student"]
    assert q(app, "SELECT completed_at FROM enrolments", one=True)["completed_at"]
    got = {r["badge_code"] for r in q(app, "SELECT badge_code FROM student_badges")}
    assert {"first_enrolment", "first_lesson", "first_submission", "course_completed"} <= got
    r = s.get(f"/student/certificates/{cert['id']}/download")
    assert r.status_code == 200 and r.data.startswith(b"%PDF") and r.mimetype == "application/pdf"
    add_user(app, "other@x.com", "student")
    assert client(app, "other@x.com").get(f"/student/certificates/{cert['id']}/download").status_code == 404
    page = s.get("/student/learning").get_data(as_text=True)
    assert "Complete" in page and "not Open University" in page


def test_certificate_requires_grading_before_issuance(tmp_path):
    """Certificate must NOT be issued until teacher grades all assignments."""
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    s = client(app, "student@x.com")
    post(s, "/student/courses/AAA/enrol")
    post(s, f"/student/lessons/{lid}/complete")
    post(s, f"/student/assignments/{aid}/submit", {"text_answer": "my answer"})
    # All lessons done + assignment submitted → still no cert (not graded)
    assert q(app, "SELECT COUNT(*) n FROM certificates", one=True)["n"] == 0
    assert q(app, "SELECT completed_at FROM enrolments", one=True)["completed_at"] is None
    # Pending grading state shown
    page = s.get("/student/learning").get_data(as_text=True)
    assert "Pending grading" in page
    # Teacher grades → cert auto-issued
    with app.app_context():
        sid = query("SELECT id FROM submissions", one=True)["id"]
    post(t, f"/teacher/submissions/{sid}/grade", {"score": "35", "feedback": "OK"})
    cert = q(app, "SELECT * FROM certificates", one=True)
    assert cert is not None and cert["student_id"] == ids["student"]
    assert q(app, "SELECT completed_at FROM enrolments", one=True)["completed_at"] is not None
    # No duplicate cert if teacher re-grades (same constraint)
    post(t, f"/teacher/submissions/{sid}/grade", {"score": "40", "feedback": "Updated"})
    assert q(app, "SELECT COUNT(*) n FROM certificates", one=True)["n"] == 1


def test_certificate_no_assignments_issues_on_lessons_complete(tmp_path):
    """When a course has no assignments, completing all lessons is sufficient for certificate."""
    app = make_app(tmp_path)
    ids = users(app)
    t = client(app, "teacher@x.com")
    post(t, "/teacher/modules/AAA/teach")
    post(t, "/teacher/modules/AAA/lessons", {"title": "Only Lesson", "content": "Learn this"})
    lid = q(app, "SELECT id FROM lessons", one=True)["id"]
    # No assignment created
    assert q(app, "SELECT COUNT(*) n FROM assignments", one=True)["n"] == 0
    s = client(app, "student@x.com")
    post(s, "/student/courses/AAA/enrol")
    post(s, f"/student/lessons/{lid}/complete")
    # Certificate must be issued immediately — no grading gate
    cert = q(app, "SELECT * FROM certificates", one=True)
    assert cert is not None and cert["student_id"] == ids["student"]
    r = s.get(f"/student/certificates/{cert['id']}/download")
    assert r.status_code == 200 and r.data.startswith(b"%PDF")


def test_certificate_institution_identity_resolution(tmp_path):
    """Institution name in certificate follows the priority chain."""
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    # Add student to an institution that also offers AAA
    with app.app_context():
        inst_uid = query("SELECT id FROM users WHERE email = 'institution@x.com'", one=True)["id"]
        inst_id = query("SELECT id FROM institutions WHERE user_id = ?", (inst_uid,), one=True)["id"]
        course_id = query("SELECT id FROM courses WHERE code = 'AAA'", one=True)["id"]
        execute("INSERT OR IGNORE INTO institution_courses(institution_id, course_id) VALUES (?,?)", (inst_id, course_id))
        execute("INSERT OR IGNORE INTO institution_members(institution_id, user_id, member_role) VALUES (?,?,?)",
                (inst_id, ids["student"], "student"))
    from app import repo as repo_mod
    with app.app_context():
        name = repo_mod.institution_name_for_cert(ids["student"], course_id)
    assert "Org institution@x.com" == name, f"Expected institution name, got: {name!r}"


def test_certificate_institution_fallback_to_course_institution(tmp_path):
    """If student has no institution membership, fall back to institution offering the course."""
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    with app.app_context():
        inst_uid = query("SELECT id FROM users WHERE email = 'institution@x.com'", one=True)["id"]
        inst_id = query("SELECT id FROM institutions WHERE user_id = ?", (inst_uid,), one=True)["id"]
        course_id = query("SELECT id FROM courses WHERE code = 'AAA'", one=True)["id"]
        execute("INSERT OR IGNORE INTO institution_courses(institution_id, course_id) VALUES (?,?)", (inst_id, course_id))
        # Student NOT added to institution_members
    from app import repo as repo_mod
    with app.app_context():
        name = repo_mod.institution_name_for_cert(ids["student"], course_id)
    assert "Org institution@x.com" == name


def test_certificate_institution_fallback_to_platform(tmp_path):
    """If no institution is associated, fall back to the platform name."""
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    with app.app_context():
        course_id = query("SELECT id FROM courses WHERE code = 'AAA'", one=True)["id"]
    from app import repo as repo_mod
    with app.app_context():
        name = repo_mod.institution_name_for_cert(ids["student"], course_id)
    assert "Learning Path Sequence Mining Platform" in name


def test_certificate_pdf_contains_required_fields(tmp_path):
    """PDF bytes contain institution name, student name, certificate number, and course info."""
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    s = client(app, "student@x.com")
    post(s, "/student/courses/AAA/enrol")
    post(s, f"/student/lessons/{lid}/complete")
    post(s, f"/student/assignments/{aid}/submit", {"text_answer": "work"})
    with app.app_context():
        sid = query("SELECT id FROM submissions", one=True)["id"]
    post(t, f"/teacher/submissions/{sid}/grade", {"score": "30", "feedback": "Fine"})
    cert_row = q(app, "SELECT * FROM certificates", one=True)
    assert cert_row is not None
    r = s.get(f"/student/certificates/{cert_row['id']}/download")
    assert r.status_code == 200
    # PDF bytes must start with %PDF and be a valid non-trivial document
    assert r.data.startswith(b"%PDF")
    assert len(r.data) > 1000  # professional PDF with layout is never tiny
    # Content-Disposition header names the certificate correctly
    cd = r.headers.get("Content-Disposition", "")
    assert cert_row["certificate_no"] in cd


def test_certificate_duplicate_prevention(tmp_path):
    """Calling maybe_complete multiple times never creates duplicate certificates."""
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    s = client(app, "student@x.com")
    post(s, "/student/courses/AAA/enrol")
    post(s, f"/student/lessons/{lid}/complete")
    post(s, f"/student/assignments/{aid}/submit", {"text_answer": "work"})
    with app.app_context():
        sid = query("SELECT id FROM submissions", one=True)["id"]
    # Grade twice → still only one certificate
    post(t, f"/teacher/submissions/{sid}/grade", {"score": "50", "feedback": "A"})
    post(t, f"/teacher/submissions/{sid}/grade", {"score": "48", "feedback": "B"})
    assert q(app, "SELECT COUNT(*) n FROM certificates", one=True)["n"] == 1


def test_inactive_module_cannot_be_enrolled(tmp_path):
    app = make_app(tmp_path)
    users(app)
    with app.app_context():
        execute("UPDATE courses SET is_active = 0 WHERE code = 'BBB'")
    s = client(app, "student@x.com")
    assert post(s, "/student/courses/BBB/enrol").status_code == 404
    assert q(app, "SELECT COUNT(*) n FROM enrolments", one=True)["n"] == 0


def test_assignment_deadline_grading_and_teacher_permissions(tmp_path):
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    post(t, "/teacher/modules/AAA/assignments", {"title": "Old", "deadline": "2000-01-01T00:00", "max_score": "10"})
    old = q(app, "SELECT id FROM assignments WHERE title = 'Old'", one=True)["id"]
    s = client(app, "student@x.com")
    post(s, "/student/courses/AAA/enrol")
    post(s, f"/student/assignments/{old}/submit", {"text_answer": "late"})
    assert q(app, "SELECT COUNT(*) n FROM submissions", one=True)["n"] == 0                 # deadline passed
    post(s, f"/student/assignments/{aid}/submit", {"text_answer": "on time"})
    sid = q(app, "SELECT id FROM submissions", one=True)["id"]
    post(t, f"/teacher/submissions/{sid}/grade", {"score": "999", "feedback": "x"})
    assert q(app, "SELECT score FROM submissions", one=True)["score"] is None               # above maximum
    post(t, f"/teacher/submissions/{sid}/grade", {"score": "45", "feedback": "Well done"})
    assert q(app, "SELECT score, feedback FROM submissions", one=True) == {"score": 45, "feedback": "Well done"}
    assert "Well done" in s.get("/student/courses/AAA").get_data(as_text=True)
    post(s, f"/student/assignments/{aid}/submit", {"text_answer": "change after grading"})
    assert q(app, "SELECT text_answer FROM submissions", one=True)["text_answer"] == "on time"
    add_user(app, "t2@x.com", "teacher")
    t2 = client(app, "t2@x.com")
    assert t2.get(f"/teacher/assignments/{aid}/submissions").status_code == 403             # does not teach AAA
    assert post(t2, f"/teacher/submissions/{sid}/grade", {"score": "1"}).status_code == 403
    nonenrolled = add_user(app, "n@x.com", "student")
    assert post(client(app, "n@x.com"), f"/student/assignments/{aid}/submit", {"text_answer": "x"}).status_code == 403
    assert post(client(app, "n@x.com"), f"/student/lessons/{lid}/complete").status_code == 403


def test_teacher_can_edit_only_own_content(tmp_path):
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    add_user(app, "t2@x.com", "teacher")
    t2 = client(app, "t2@x.com")
    assert t2.get("/teacher/modules/AAA").status_code == 403                                 # not teaching AAA
    post(t2, "/teacher/modules/AAA/teach")
    assert t2.get("/teacher/modules/AAA").status_code == 200
    assert post(t2, f"/teacher/lessons/{lid}/edit", {"title": "hijack"}).status_code == 403
    assert post(t2, f"/teacher/lessons/{lid}/delete").status_code == 403
    assert post(t2, f"/teacher/assignments/{aid}/delete").status_code == 403
    assert q(app, "SELECT title FROM lessons", one=True)["title"] == "Lesson 1"
    post(t, f"/teacher/lessons/{lid}/edit", {"title": "Renamed", "content": "c"})
    assert q(app, "SELECT title FROM lessons", one=True)["title"] == "Renamed"


def test_upload_validation_and_file_access_control(tmp_path):
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    up = lambda name, data, kind="material": post(t, "/teacher/modules/AAA/resources", {        # noqa: E731
        "title": "T", "kind": kind, "file": file(data, name)}, content_type="multipart/form-data")
    up("notes.pdf", PDF)
    up("evil.exe", b"MZ" + b"0" * 30)
    up("fake.png", b"this is not a png", "material")
    up("clip.mp4", MP4, "video")
    up("clip.mp4", b"not really video", "video")
    names = sorted(r["original_name"] for r in q(app, "SELECT original_name FROM resources"))
    assert names == ["clip.mp4", "notes.pdf"]                                                  # exe, fake png, bad mp4 rejected
    rid = q(app, "SELECT id FROM resources WHERE kind = 'material'", one=True)["id"]
    stored = q(app, "SELECT stored_name FROM resources WHERE id = ?", (rid,), one=True)["stored_name"]
    assert re.fullmatch(r"[0-9a-f]{32}\.pdf", stored)                                          # random name, never the user's
    s = client(app, "student@x.com")
    assert s.get(f"/files/{rid}").status_code == 403                                           # not enrolled
    post(s, "/student/courses/AAA/enrol")
    r = s.get(f"/files/{rid}")
    assert r.status_code == 200 and r.data == PDF
    add_user(app, "t2@x.com", "teacher")
    assert client(app, "t2@x.com").get(f"/files/{rid}").status_code == 403
    assert client(app, "admin@x.com").get(f"/files/{rid}").status_code == 200
    assert app.test_client().get(f"/files/{rid}").status_code == 302


def test_submission_file_access_and_avatar_limits(tmp_path):
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    s = client(app, "student@x.com")
    post(s, "/student/courses/AAA/enrol")
    post(s, f"/student/assignments/{aid}/submit", {"text_answer": "", "file": file(PDF, "work.pdf")},
         content_type="multipart/form-data")
    sid = q(app, "SELECT id FROM submissions", one=True)["id"]
    assert s.get(f"/files/submission/{sid}").status_code == 200
    assert t.get(f"/files/submission/{sid}").status_code == 200
    add_user(app, "o@x.com", "student")
    assert client(app, "o@x.com").get(f"/files/submission/{sid}").status_code == 403
    big = PNG + b"0" * (2 * 1024 * 1024 + 10)
    post(s, "/account/avatar", {"avatar": file(big, "a.png")}, content_type="multipart/form-data")
    assert q(app, "SELECT avatar_file FROM users WHERE email = 'student@x.com'", one=True)["avatar_file"] is None
    post(s, "/account/avatar", {"avatar": file(PNG, "a.png")}, content_type="multipart/form-data")
    assert s.get("/account/avatar").status_code == 200


def test_password_change_requires_current_password(tmp_path):
    app = make_app(tmp_path)
    add_user(app, "s@x.com", "student")
    c = client(app, "s@x.com")
    post(c, "/account", {"action": "password", "current": "wrong", "new": "Newpass123", "confirm": "Newpass123"})
    assert post(app.test_client(), "/login", {"email": "s@x.com", "password": "Newpass123"}).status_code == 401
    post(c, "/account", {"action": "password", "current": PW, "new": "Newpass123", "confirm": "Newpass123"})
    assert post(app.test_client(), "/login", {"email": "s@x.com", "password": "Newpass123"}).status_code == 302


# ======================================================================= institution
def test_institutions_see_only_their_own_members(tmp_path):
    app = make_app(tmp_path)
    users(app); add_user(app, "inst2@x.com", "institution"); add_user(app, "s2@x.com", "student", name="Second Student")
    a, b = client(app, "institution@x.com"), client(app, "inst2@x.com")
    post(a, "/institution/people/add", {"email": "student@x.com"})
    post(b, "/institution/people/add", {"email": "s2@x.com"})
    post(a, "/institution/people/add", {"email": "admin@x.com"})                     # admins cannot be added
    post(a, "/institution/people/add", {"email": "nobody@x.com"})
    pa, pb = a.get("/institution/people").get_data(as_text=True), b.get("/institution/people").get_data(as_text=True)
    assert "student@x.com" in pa and "s2@x.com" not in pa and "admin@x.com" not in pa
    assert "s2@x.com" in pb and "student@x.com" not in pb
    s = client(app, "student@x.com")
    post(s, "/student/courses/AAA/enrol")
    assert "AAA" in a.get("/institution/report/platform.csv").get_data(as_text=True)
    assert "AAA" not in b.get("/institution/report/platform.csv").get_data(as_text=True)
    r = a.get("/institution/report/sequences.csv")
    assert r.mimetype == "text/csv" and r.get_data(as_text=True).startswith("rank,pattern,support_count")


# ======================================================================= research integration
def ranked_first():
    import pandas as pd
    lv = ResearchStore(research_dir()).primary_level()
    r = pd.read_csv(research_dir() / f"ranked_sequences_L{lv}.csv").iloc[0]
    return lv, r["pattern"], int(r["support_count"])


def test_all_roles_show_the_same_validated_research(tmp_path):
    app = make_app(tmp_path)
    users(app)
    lv, pattern, support = ranked_first()
    for email, url in [("student@x.com", "/student/discovery"), ("teacher@x.com", "/teacher/analytics"),
                       ("institution@x.com", "/institution/insights"), ("admin@x.com", "/admin/research")]:
        html = client(app, email).get(url).get_data(as_text=True)
        assert pattern in html and f">{support}<" in html.replace(" ", "").replace("\n", "") or str(support) in html, url
        assert "association" in html.lower() and "Historical OULAD research" in html
    student = client(app, "student@x.com").get("/student/discovery").get_data(as_text=True)
    assert "<svg" in student and "Popularity baseline" in student
    admin = client(app, "admin@x.com").get("/admin/research").get_data(as_text=True)
    assert "Silhouette" in admin and "Davies-Bouldin" in admin and "all checks match" not in admin   # no audit file in fixture


def test_recommendation_uses_completed_module_and_labels_evidence(tmp_path):
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    s = client(app, "student@x.com")
    fresh = s.get("/student/discovery").get_data(as_text=True)
    assert "No personal history yet" in fresh and "same for every learner" in fresh
    post(s, "/student/courses/AAA/enrol")
    post(s, f"/student/lessons/{lid}/complete"); post(s, f"/student/assignments/{aid}/submit", {"text_answer": "x"})
    # Grade the submission so the enrolment is marked complete (required for discovery)
    with app.app_context():
        sub_id = query("SELECT id FROM submissions", one=True)["id"]
    post(t, f"/teacher/submissions/{sub_id}/grade", {"score": "50", "feedback": "ok"})
    page = s.get("/student/discovery").get_data(as_text=True)
    assert "Consider" in page and "Based on AAA" in page and "not a guarantee" in page
    assert "Popularity baseline, not a sequence recommendation" not in page                    # fallback only when no evidence
    # a student whose completed module has no historical successor -> insufficient evidence + labelled fallback
    with app.app_context():
        cid = query("SELECT id FROM courses WHERE code = 'CCC'", one=True)["id"]
        execute("INSERT INTO enrolments(student_id, course_id, completed_at) VALUES (?,?,datetime('now'))", (ids["student"], cid))
    page = s.get("/student/discovery").get_data(as_text=True)
    assert "AAA" in page                                                                       # still recommends from AAA
    add_user(app, "end@x.com", "student")
    e = client(app, "end@x.com")
    with app.app_context():
        uid = query("SELECT id FROM users WHERE email = 'end@x.com'", one=True)["id"]
        for code in ("AAA", "BBB", "CCC"):
            cid = query("SELECT id FROM courses WHERE code = ?", (code,), one=True)["id"]
            execute("INSERT INTO enrolments(student_id, course_id, completed_at) VALUES (?,?,datetime('now'))", (uid, cid))
    page = e.get("/student/discovery").get_data(as_text=True)
    assert "Not enough evidence" in page


def test_popularity_fallback_is_separately_labelled(tmp_path):
    app = make_app(tmp_path)
    users(app)
    with app.app_context():
        sid = query("SELECT id FROM users WHERE email = 'student@x.com'", one=True)["id"]
        cid = query("SELECT id FROM courses WHERE code = 'CCC'", one=True)["id"]
        execute("INSERT INTO enrolments(student_id, course_id, completed_at) VALUES (?,?,datetime('now'))", (sid, cid))
    page = client(app, "student@x.com").get("/student/discovery").get_data(as_text=True)
    assert "Not enough evidence" in page and "Popularity baseline, not a sequence recommendation" in page


def test_platform_activity_never_changes_research_outputs(tmp_path):
    app = make_app(tmp_path)
    ids, t, lid, aid = setup_module_content(app)
    digest = lambda: {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in research_dir().iterdir()}   # noqa: E731
    before = digest()
    s = client(app, "student@x.com")
    post(s, "/student/courses/AAA/enrol"); post(s, f"/student/lessons/{lid}/complete")
    post(s, f"/student/assignments/{aid}/submit", {"text_answer": "x"})
    s.get("/student/discovery"); client(app, "admin@x.com").get("/admin/research")
    assert digest() == before
    assert not [m for m in dir(ResearchStore) if re.match(r"(write|save|update|put|delete|insert|set|append)", m)]
    code = "".join(p.read_text(encoding="utf-8") for p in (Path(__file__).resolve().parents[1] / "app").glob("*.py"))
    assert "run_pipeline" not in code and ".to_csv" not in code.replace("df.to_csv", "")
    assert "research_engine.pipeline" not in code and "research_engine.sequences" not in code


def test_missing_research_outputs_show_clear_empty_states(tmp_path):
    app = make_app(tmp_path, research=False)
    users(app)
    for email, url in [("student@x.com", "/student/discovery"), ("teacher@x.com", "/teacher/analytics"),
                       ("institution@x.com", "/institution/insights"), ("admin@x.com", "/admin/research")]:
        r = client(app, email).get(url)
        assert r.status_code == 200 and "not available yet" in r.get_data(as_text=True), url
    assert "research_engine.run_research" in client(app, "admin@x.com").get("/admin/research").get_data(as_text=True)
    assert app.test_client().get("/").status_code == 200
    assert app.test_client().get("/health").get_json()["research_available"] is False
    assert client(app, "institution@x.com").get("/institution/report/sequences.csv").status_code == 404


# ======================================================================= chatbot
class FakeResp:
    def __init__(self, text): self._t = text
    def raise_for_status(self): pass
    def json(self): return {"candidates": [{"content": {"parts": [{"text": self._t}]}}]}


def test_chat_faq_mode_is_labelled_and_role_aware(tmp_path):
    app = make_app(tmp_path)
    users(app)
    c = client(app, "student@x.com")
    r = c.post("/api/chat", json={"message": "What does lift mean?"}, headers={"X-CSRF-Token": tok(c)})
    j = r.get_json()
    assert r.status_code == 200 and j["mode"] == "faq" and "above 1" in j["reply"] and "Learning Path Discovery" in j["reply"]
    j = c.post("/api/chat", json={"message": "blah blah"}, headers={"X-CSRF-Token": tok(c)}).get_json()
    assert "I can help with" in j["reply"]
    assert "Built-in help (FAQ mode)" in app.test_client().get("/").get_data(as_text=True)


def test_chat_gemini_success_failure_and_no_key_exposure(tmp_path):
    import app.chatbot as cb
    from google.genai import types
    app = make_app(tmp_path, GEMINI_API_KEY="SECRET-KEY-123", GEMINI_MODEL="test-model")
    add_user(app, "who@x.com", "student", name="Private Person")
    c = client(app, "who@x.com")
    seen = {}
    orig_client = cb.genai.Client

    class FakeChat:
        def __init__(self, model, config=None, history=None):
            self.model = model
            self.config = config
            self.history = history or []

        def send_message(self, message):
            seen["message"] = message
            seen["history"] = self.history
            seen["config"] = self.config
            return types.GenerateContentResponse(
                candidates=[
                    types.Candidate(
                        content=types.Content(
                            parts=[types.Part.from_text(text="Live answer")]
                        )
                    )
                ]
            )

    class FakeClient:
        def __init__(self, api_key=None, http_options=None):
            seen["api_key"] = api_key
            seen["http_options"] = http_options
            self.chats = self

        def create(self, model=None, config=None, history=None):
            seen["model"] = model
            return FakeChat(model=model, config=config, history=history)

    try:
        cb.genai.Client = FakeClient
        j = c.post("/api/chat", json={
            "message": "hello",
            "history": [
                {"role": "user", "text": "prior question"},
                {"role": "model", "text": "prior answer"}
            ]
        }, headers={"X-CSRF-Token": tok(c)}).get_json()
        assert j == {"reply": "Live answer", "mode": "live"}
        assert seen["api_key"] == "SECRET-KEY-123"
        assert seen["model"] == "test-model"
        assert seen["http_options"].timeout == 180000
        assert seen["message"] == "hello"
        assert len(seen["history"]) == 2
        assert seen["history"][0].parts[0].text == "prior question"
        assert seen["history"][1].parts[0].text == "prior answer"

        # Check privacy: no personal user data sent to Gemini
        sys_instr = getattr(seen["config"], "system_instruction", "")
        payload = str(seen) + " " + str(sys_instr)
        assert "Private Person" not in payload and "who@x.com" not in payload

        class FailingClient:
            def __init__(self, *a, **k):
                self.chats = self

            def create(self, *a, **k):
                raise RuntimeError("down")

        cb.genai.Client = FailingClient
        j = c.post("/api/chat", json={"message": "how do I register"}, headers={"X-CSRF-Token": tok(c)}).get_json()
        assert j["mode"] == "faq" and "unavailable" in j["notice"] and "register" in j["reply"].lower()
    finally:
        cb.genai.Client = orig_client
    for url in ("/", "/student", "/static/js/app.js"):
        assert "SECRET-KEY-123" not in c.get(url).get_data(as_text=True)               # key never reaches the browser
    assert "Live Gemini assistant" in app.test_client().get("/").get_data(as_text=True)


def test_config_loads_env_file(tmp_path, monkeypatch):
    from app.config import load_config
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=test-env-key-999\nGEMINI_MODEL=gemini-3.8-flash\nGEMINI_TIMEOUT=240\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_TIMEOUT", raising=False)
    cfg = load_config()
    assert cfg["GEMINI_API_KEY"] == "test-env-key-999"
    assert cfg["GEMINI_MODEL"] == "gemini-3.8-flash"
    assert cfg["GEMINI_TIMEOUT"] == 240


def test_chat_gemini_custom_timeout_propagation(tmp_path):
    import app.chatbot as cb
    from google.genai import types
    app = make_app(tmp_path, GEMINI_API_KEY="SECRET-KEY-123", GEMINI_MODEL="gemini-3.8-flash", GEMINI_TIMEOUT=75)
    c = app.test_client()
    seen = {}
    orig_client = cb.genai.Client

    class FakeChat:
        def __init__(self, *a, **k): pass
        def send_message(self, *a, **k):
            return types.GenerateContentResponse(
                candidates=[types.Candidate(content=types.Content(parts=[types.Part.from_text(text="Custom timeout ok")]))]
            )

    class FakeClient:
        def __init__(self, api_key=None, http_options=None):
            seen["api_key"] = api_key
            seen["timeout"] = http_options.timeout
            self.chats = self
        def create(self, *a, **k):
            return FakeChat()

    try:
        cb.genai.Client = FakeClient
        r = c.post("/api/chat", json={"message": "check timeout"}, headers={"X-CSRF-Token": tok(c)})
        assert r.status_code == 200
        assert r.get_json() == {"reply": "Custom timeout ok", "mode": "live"}
        assert seen["timeout"] == 75000
    finally:
        cb.genai.Client = orig_client


def test_chat_gemini_503_retry_succeeds(tmp_path):
    """503 on first attempt → retry → returns live Gemini response."""
    import app.chatbot as cb
    from google.genai import errors as genai_errors, types

    app = make_app(tmp_path, GEMINI_API_KEY="key-503-retry", GEMINI_MODEL="gemini-3.8-flash")
    c = app.test_client()
    call_count = []
    orig_client = cb.genai.Client
    orig_sleep = cb.time.sleep
    sleep_calls = []

    class FakeChat503ThenOk:
        def send_message(self, msg):
            call_count.append(1)
            if len(call_count) == 1:
                raise genai_errors.ServerError(503, {})
            return types.GenerateContentResponse(
                candidates=[types.Candidate(content=types.Content(parts=[types.Part.from_text(text="Retry ok")]))]
            )

    class FakeClient503:
        def __init__(self, *a, **k):
            self.chats = self
        def create(self, *a, **k):
            return FakeChat503ThenOk()

    try:
        cb.genai.Client = FakeClient503
        cb.time.sleep = lambda s: sleep_calls.append(s)
        j = c.post("/api/chat", json={"message": "hello"}, headers={"X-CSRF-Token": tok(c)}).get_json()
        assert j == {"reply": "Retry ok", "mode": "live"}, f"Expected live, got: {j}"
        assert len(call_count) == 2, f"Expected 2 SDK calls, got {len(call_count)}"
        assert sleep_calls == [2], f"Expected sleep(2), got {sleep_calls}"
    finally:
        cb.genai.Client = orig_client
        cb.time.sleep = orig_sleep


def test_chat_gemini_503_retry_also_fails_uses_faq(tmp_path):
    """503 on both attempts → FAQ fallback with unavailability notice."""
    import app.chatbot as cb
    from google.genai import errors as genai_errors

    app = make_app(tmp_path, GEMINI_API_KEY="key-503-both", GEMINI_MODEL="gemini-3.8-flash")
    c = app.test_client()
    orig_client = cb.genai.Client
    orig_sleep = cb.time.sleep

    class FakeChat503Always:
        def send_message(self, msg):
            raise genai_errors.ServerError(503, {})

    class FakeClient503Always:
        def __init__(self, *a, **k):
            self.chats = self
        def create(self, *a, **k):
            return FakeChat503Always()

    try:
        cb.genai.Client = FakeClient503Always
        cb.time.sleep = lambda s: None
        j = c.post("/api/chat", json={"message": "courses"}, headers={"X-CSRF-Token": tok(c)}).get_json()
        assert j["mode"] == "faq", f"Expected faq mode, got: {j}"
        assert "unavailable" in j.get("notice", "").lower(), f"Expected 'unavailable' in notice, got: {j}"
    finally:
        cb.genai.Client = orig_client
        cb.time.sleep = orig_sleep


def test_chat_gemini_recovers_after_503(tmp_path):
    """After a 503 fallback, the next request always tries Gemini first (no permanent FAQ mode)."""
    import app.chatbot as cb
    from google.genai import errors as genai_errors, types

    app = make_app(tmp_path, GEMINI_API_KEY="key-recovery", GEMINI_MODEL="gemini-3.8-flash")
    c = app.test_client()
    attempts = []
    orig_client = cb.genai.Client
    orig_sleep = cb.time.sleep

    class RecoverableChat:
        def send_message(self, msg):
            attempts.append(1)
            if len(attempts) <= 2:  # first request: both attempts fail (503)
                raise genai_errors.ServerError(503, {})
            # second request: succeeds
            return types.GenerateContentResponse(
                candidates=[types.Candidate(content=types.Content(parts=[types.Part.from_text(text="Recovered!")]))]
            )

    class RecoverableClient:
        def __init__(self, *a, **k):
            self.chats = self
        def create(self, *a, **k):
            return RecoverableChat()

    try:
        cb.genai.Client = RecoverableClient
        cb.time.sleep = lambda s: None
        h = {"X-CSRF-Token": tok(c)}
        j1 = c.post("/api/chat", json={"message": "first"}, headers=h).get_json()
        assert j1["mode"] == "faq", f"Expected faq on first request, got: {j1}"
        j2 = c.post("/api/chat", json={"message": "second"}, headers=h).get_json()
        assert j2 == {"reply": "Recovered!", "mode": "live"}, f"Expected live on second request, got: {j2}"
        assert len(attempts) == 3, f"Expected 3 total SDK calls (2 for first req, 1 for second), got {len(attempts)}"
    finally:
        cb.genai.Client = orig_client
        cb.time.sleep = orig_sleep


def test_chat_validation_and_rate_limit(tmp_path):
    app = make_app(tmp_path, CHAT_MAX_PER_MINUTE=3)
    c = app.test_client()
    h = {"X-CSRF-Token": tok(c)}
    assert c.post("/api/chat", json={"message": "  "}, headers=h).status_code == 400
    assert c.post("/api/chat", json={"message": "x" * 501}, headers=h).status_code == 400
    assert c.post("/api/chat", data="notjson", headers=h).status_code == 400
    codes = [c.post("/api/chat", json={"message": "hello"}, headers=h).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


# ======================================================================= security configuration
def test_security_headers_and_cookie_flags(tmp_path):
    app = make_app(tmp_path)
    r = app.test_client().get("/login")
    h = r.headers
    assert h["X-Content-Type-Options"] == "nosniff" and h["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in h["Content-Security-Policy"] and "script-src 'self'" in h["Content-Security-Policy"]
    cookie = h.get("Set-Cookie", "")
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert "<script>" not in r.get_data(as_text=True).replace('<script src=', '')           # no inline scripts


def test_user_supplied_text_is_escaped(tmp_path):
    app = make_app(tmp_path)
    c = app.test_client()
    post(c, "/register", {"full_name": "<script>alert(1)</script>", "email": "x@x.com", "role": "student",
                          "password": PW, "confirm": PW})
    html = c.get("/student").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    svg = charts.hbar([("<img src=x onerror=1>", 3)], "t<b>")
    assert "<img" not in svg and "&lt;img" in svg
    assert "<b>" not in charts.flow([{"from": "<i>", "to": "B", "learners": 5, "confidence": .5}], "x")


def test_production_requires_a_secret_key(tmp_path):
    old = {k: os.environ.get(k) for k in ("LPS_ENV", "LPS_SECRET_KEY")}
    try:
        os.environ["LPS_ENV"] = "production"; os.environ.pop("LPS_SECRET_KEY", None)
        try:
            load_config({"INSTANCE_DIR": str(tmp_path)})
            raised = False
        except RuntimeError:
            raised = True
        assert raised
        os.environ["LPS_SECRET_KEY"] = "abc"
        assert load_config({"INSTANCE_DIR": str(tmp_path)})["SECRET_KEY"] == "abc"
    finally:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def test_migrations_are_idempotent_and_catalogue_is_the_seven_modules(tmp_path):
    app = make_app(tmp_path)
    assert migrate(app.config["DATABASE"]) == []
    codes = [r["code"] for r in q(app, "SELECT code FROM courses ORDER BY code")]
    assert codes == list("AAA BBB CCC DDD EEE FFF GGG".split()) or len(codes) == 3     # fixture has 3 modules
    app2 = make_app(tmp_path / "b", research=False)
    assert [r["code"] for r in q(app2, "SELECT code FROM courses ORDER BY code")] == ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG"]
    assert all("OULAD module" in r["title"] for r in q(app2, "SELECT title FROM courses"))   # no invented names


def test_manage_cli_creates_admin_with_password_policy(tmp_path):
    import argparse
    import manage
    app = make_app(tmp_path)
    ns = argparse.Namespace(email="boss@x.com", name="Boss", password=PW)
    manage.cmd_admin(app, ns)
    assert q(app, "SELECT role FROM users WHERE email = 'boss@x.com'", one=True)["role"] == "admin"
    assert client(app, "boss@x.com").get("/admin").status_code == 200
    try:
        manage.cmd_admin(app, argparse.Namespace(email="b2@x.com", name="B", password="weak"))
        raised = False
    except SystemExit:
        raised = True
    assert raised
    manage.cmd_demo(app, argparse.Namespace(password=PW))
    assert q(app, "SELECT COUNT(*) n FROM users WHERE is_demo = 1", one=True)["n"] == 3
    assert "demonstration account" in client(app, "demo.student@example.com").get("/account").get_data(as_text=True)


def test_csv_cells_cannot_inject_formulas():
    from app.views_institution import safe_cell
    assert safe_cell("=cmd|' /C calc'!A0").startswith("'") and safe_cell("+1").startswith("'") and safe_cell("abc") == "abc"
