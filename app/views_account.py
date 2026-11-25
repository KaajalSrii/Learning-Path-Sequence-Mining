"""Profile management and authorised file delivery."""
from __future__ import annotations

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, send_file, url_for

from app import repo, security
from app.db import execute, query
from app.security import login_required
from app.storage import UploadError

bp = Blueprint("account", __name__)


@bp.route("/account", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "name":
            name = request.form.get("full_name", "").strip()
            if 1 <= len(name) <= 100:
                execute("UPDATE users SET full_name = ? WHERE id = ?", (name, g.user["id"]))
                flash("Profile updated.", "success")
            else:
                flash("Enter a name up to 100 characters.", "error")
        elif action == "password":
            cur, new, new2 = (request.form.get(k, "") for k in ("current", "new", "confirm"))
            err = security.validate_password(new)
            if not security.verify_password(g.user["password_hash"], cur):
                flash("Your current password is incorrect.", "error")
            elif new != new2:
                flash("The new passwords do not match.", "error")
            elif err:
                flash(err, "error")
            else:
                execute("UPDATE users SET password_hash = ? WHERE id = ?", (security.hash_password(new), g.user["id"]))
                security.log_action("password_changed")
                flash("Password changed.", "success")
        return redirect(url_for("account.profile"))
    inst = repo.institution_for_user(g.user["id"]) if g.user["role"] == "institution" else None
    membership = query("SELECT i.name FROM institution_members m JOIN institutions i ON i.id = m.institution_id "
                       "WHERE m.user_id = ?", (g.user["id"],))
    return render_template("account.html", inst=inst, memberships=membership)


@bp.post("/account/avatar")
@login_required
def avatar_upload():
    f = request.files.get("avatar")
    if not f or not f.filename:
        flash("Choose an image first.", "error")
        return redirect(url_for("account.profile"))
    try:
        meta = current_app.extensions["storage"].save(f, "avatar")
    except UploadError as e:
        flash(str(e), "error")
        return redirect(url_for("account.profile"))
    execute("UPDATE users SET avatar_file = ? WHERE id = ?", (meta["stored_name"], g.user["id"]))
    flash("Profile picture updated.", "success")
    return redirect(url_for("account.profile"))


@bp.get("/account/avatar")
@login_required
def avatar():
    if not g.user["avatar_file"]:
        abort(404)
    return send_file(current_app.extensions["storage"].path_for(g.user["avatar_file"]))


@bp.get("/files/<int:rid>")
@login_required
def resource_file(rid):
    r = query("SELECT r.*, c.is_active FROM resources r JOIN courses c ON c.id = r.course_id WHERE r.id = ?", (rid,), one=True)
    if r is None:
        abort(404)
    u = g.user
    allowed = (u["role"] == "admin"
               or (u["role"] == "teacher" and repo.teacher_teaches(u["id"], r["course_id"]))
               or (u["role"] == "student" and repo.student_enrolled(u["id"], r["course_id"]) and r["is_active"]))
    if not allowed:
        security.log_action("access_denied", f"resource {rid}")
        abort(403)
    return send_file(current_app.extensions["storage"].path_for(r["stored_name"]),
                     as_attachment=r["kind"] != "video", download_name=r["original_name"])


@bp.get("/files/submission/<int:sid>")
@login_required
def submission_file(sid):
    s = query("SELECT s.*, a.course_id FROM submissions s JOIN assignments a ON a.id = s.assignment_id WHERE s.id = ?",
              (sid,), one=True)
    if s is None or not s["stored_name"]:
        abort(404)
    u = g.user
    allowed = (u["role"] == "admin" or (u["role"] == "student" and s["student_id"] == u["id"])
               or (u["role"] == "teacher" and repo.teacher_teaches(u["id"], s["course_id"])))
    if not allowed:
        security.log_action("access_denied", f"submission {sid}")
        abort(403)
    return send_file(current_app.extensions["storage"].path_for(s["stored_name"]), as_attachment=True,
                     download_name=s["original_name"])
