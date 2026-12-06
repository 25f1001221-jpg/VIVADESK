import sqlite3

from flask import Blueprint, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

import helpers as h
from db import atomic, get_db

bp = Blueprint("admin", __name__, url_prefix="/admin")
bp.before_request(h.role_gate("admin"))


def like(q):
    return "%" + q.strip() + "%"


@bp.route("/")
def dashboard():
    db = get_db()
    count = lambda sql: db.execute(sql).fetchone()[0]
    stats = dict(
        courses=count("SELECT COUNT(*) FROM courses"),
        exams=count("SELECT COUNT(*) FROM exams"),
        examiners=count("SELECT COUNT(*) FROM users WHERE role='examiner' AND status='active'"),
        students=count("SELECT COUNT(*) FROM users WHERE role='student'"),
        slots=count("SELECT COUNT(*) FROM slots WHERE status='active'"),
        bookings=count(f"SELECT COUNT(*) FROM bookings WHERE status IN {h.LIVE}"),
        pending=count("SELECT COUNT(*) FROM users WHERE role='examiner' AND status='pending'"),
    )
    per_exam = db.execute(
        f"SELECT e.name, COUNT(b.id) n FROM exams e LEFT JOIN bookings b "
        f"ON b.exam_id=e.id AND b.status IN {h.LIVE} GROUP BY e.id ORDER BY e.id"
    ).fetchall()
    load = db.execute(
        f"SELECT u.name, COUNT(b.id) n FROM users u LEFT JOIN slots s ON s.examiner_id=u.id "
        f"LEFT JOIN bookings b ON b.slot_id=s.id AND b.status IN {h.LIVE} "
        f"WHERE u.role='examiner' AND u.status='active' GROUP BY u.id"
    ).fetchall()
    done = count("SELECT COUNT(*) FROM evaluations")
    waiting = count(f"SELECT COUNT(*) FROM bookings WHERE status='booked' AND slot_id IN "
                    f"(SELECT id FROM slots WHERE slot_date <= '{h.today()}')")
    charts = dict(
        exam_labels=[r["name"] for r in per_exam], exam_vals=[r["n"] for r in per_exam],
        load_labels=[r["name"] for r in load], load_vals=[r["n"] for r in load],
        evaluated=done, waiting=waiting,
    )
    return render_template("admin/dashboard.html", s=stats, charts=charts)


# ---------------------------------------------------------------- courses
@bp.route("/courses", methods=["GET", "POST"])
def courses():
    db = get_db()
    if request.method == "POST":
        code, name = request.form.get("code", "").strip().upper(), request.form.get("name", "").strip()
        if not code or not name:
            flash("Course code and name are both required.", "danger")
        else:
            try:
                db.execute("INSERT INTO courses(code,name,description) VALUES(?,?,?)",
                           (code, name, request.form.get("description", "").strip()))
                flash("Course added.", "success")
            except sqlite3.IntegrityError:
                flash("A course with that code already exists.", "danger")
        return redirect(url_for("admin.courses"))
    q = request.args.get("q", "")
    rows = db.execute(
        "SELECT c.*, (SELECT COUNT(*) FROM exams WHERE course_id=c.id) AS n_exams FROM courses c "
        "WHERE c.code LIKE ? OR c.name LIKE ? ORDER BY c.code", (like(q), like(q))).fetchall()
    return render_template("admin/courses.html", rows=rows, q=q)


@bp.route("/courses/<int:cid>", methods=["POST"])
def course_edit(cid):
    h.fetch_or_404("SELECT id FROM courses WHERE id=?", (cid,))
    f = request.form
    status = f.get("status") if f.get("status") in ("active", "archived") else "active"
    try:
        get_db().execute("UPDATE courses SET code=?, name=?, description=?, status=? WHERE id=?",
                         (f.get("code", "").strip().upper(), f.get("name", "").strip(),
                          f.get("description", "").strip(), status, cid))
        flash("Course updated.", "success")
    except sqlite3.IntegrityError:
        flash("That course code is already taken (or a field was left empty).", "danger")
    return redirect(url_for("admin.courses"))


@bp.route("/courses/<int:cid>/delete", methods=["POST"])
def course_delete(cid):
    db = get_db()
    if db.execute("SELECT 1 FROM exams WHERE course_id=?", (cid,)).fetchone():
        flash("This course still has examinations. Archive it instead of deleting.", "warning")
    else:
        db.execute("DELETE FROM courses WHERE id=?", (cid,))
        flash("Course removed.", "info")
    return redirect(url_for("admin.courses"))


# ------------------------------------------------------------------ exams
def read_exam_form(f):
    errs, d = [], {}
    d["name"] = f.get("name", "").strip()
    d["course_id"] = f.get("course_id", type=int)
    d["kind"] = f.get("kind")
    d["duration_min"] = f.get("duration_min", type=int)
    d["max_marks"] = f.get("max_marks", type=int)
    for k in ("create_start", "create_end", "book_start", "book_end"):
        d[k] = f.get(k, "")
    if not d["name"]:
        errs.append("Give the examination a name.")
    if not d["course_id"]:
        errs.append("Pick a course.")
    if d["kind"] not in h.KINDS:
        errs.append("Pick an examination type.")
    if not d["duration_min"] or d["duration_min"] < 1:
        errs.append("Duration must be a positive number of minutes.")
    if not d["max_marks"] or d["max_marks"] < 1:
        errs.append("Maximum marks must be positive.")
    if not all(d[k] for k in ("create_start", "create_end", "book_start", "book_end")):
        errs.append("All four timeline dates are required.")
    elif not (d["create_start"] <= d["create_end"] and d["book_start"] <= d["book_end"]
              and d["create_start"] <= d["book_start"]):
        errs.append("Dates are out of order: slot creation must come first and each window must end after it starts.")
    return d, errs


@bp.route("/exams")
def exams():
    q = request.args.get("q", "")
    rows = get_db().execute(
        f"""SELECT e.*, c.code, c.name AS course_name,
            (SELECT COUNT(*) FROM slots WHERE exam_id=e.id AND status='active') AS n_slots,
            (SELECT COUNT(*) FROM bookings WHERE exam_id=e.id AND status IN {h.LIVE}) AS n_book
            FROM exams e JOIN courses c ON c.id=e.course_id
            WHERE e.name LIKE ? OR c.name LIKE ? OR c.code LIKE ? OR CAST(e.id AS TEXT)=? ORDER BY e.id DESC""",
        (like(q), like(q), like(q), q.strip())).fetchall()
    return render_template("admin/exams.html", rows=rows, q=q)


@bp.route("/exams/new", methods=["GET", "POST"])
@bp.route("/exams/<int:eid>/edit", methods=["GET", "POST"])
def exam_form(eid=None):
    db = get_db()
    exam = h.fetch_or_404("SELECT * FROM exams WHERE id=?", (eid,)) if eid else None
    courses = db.execute("SELECT * FROM courses WHERE status='active' ORDER BY code").fetchall()
    if request.method == "POST":
        d, errs = read_exam_form(request.form)
        if errs:
            for e in errs:
                flash(e, "danger")
            return render_template("admin/exam_form.html", exam=d, courses=courses, editing=bool(eid))
        cols = ["course_id", "name", "kind", "duration_min", "max_marks",
                "create_start", "create_end", "book_start", "book_end"]
        if eid:
            db.execute("UPDATE exams SET " + ",".join(c + "=?" for c in cols) + " WHERE id=?",
                       [d[c] for c in cols] + [eid])
            flash("Examination updated.", "success")
        else:
            eid = db.execute("INSERT INTO exams(" + ",".join(cols) + ") VALUES(" + ",".join("?" * len(cols)) + ")",
                             [d[c] for c in cols]).lastrowid
            flash("Examination created. Add rubrics and examiners next, then open slot creation.", "success")
        return redirect(url_for("admin.exam_view", eid=eid))
    return render_template("admin/exam_form.html", exam=exam, courses=courses, editing=bool(eid))


@bp.route("/exams/<int:eid>")
def exam_view(eid):
    db = get_db()
    exam = h.fetch_or_404("SELECT e.*, c.code, c.name AS course_name FROM exams e "
                          "JOIN courses c ON c.id=e.course_id WHERE e.id=?", (eid,))
    rubrics = db.execute("SELECT * FROM rubrics WHERE exam_id=? ORDER BY id", (eid,)).fetchall()
    team = db.execute("SELECT u.* FROM users u JOIN exam_examiners x ON x.examiner_id=u.id "
                      "WHERE x.exam_id=? ORDER BY u.name", (eid,)).fetchall()
    free = db.execute("SELECT * FROM users WHERE role='examiner' AND status='active' AND id NOT IN "
                      "(SELECT examiner_id FROM exam_examiners WHERE exam_id=?) ORDER BY name", (eid,)).fetchall()
    slots = db.execute(h.SLOT_SELECT + " WHERE s.exam_id=? ORDER BY s.slot_date, s.start_time", (eid,)).fetchall()
    evald = db.execute("SELECT COUNT(*), COALESCE(SUM(published),0) FROM evaluations ev JOIN bookings b "
                       "ON b.id=ev.booking_id WHERE b.exam_id=?", (eid,)).fetchone()
    return render_template("admin/exam_view.html", exam=exam, rubrics=rubrics, team=team, free=free,
                           slots=slots, n_eval=evald[0], n_pub=evald[1],
                           weight_total=sum(r["weight"] for r in rubrics))


@bp.route("/exams/<int:eid>/delete", methods=["POST"])
def exam_delete(eid):
    db = get_db()
    if db.execute("SELECT 1 FROM bookings WHERE exam_id=?", (eid,)).fetchone():
        flash("Bookings exist for this examination, so it can't be deleted. Close it instead.", "warning")
        return redirect(url_for("admin.exam_view", eid=eid))
    db.execute("DELETE FROM slots WHERE exam_id=?", (eid,))
    db.execute("DELETE FROM exams WHERE id=?", (eid,))
    flash("Examination deleted.", "info")
    return redirect(url_for("admin.exams"))


@bp.route("/exams/<int:eid>/stage", methods=["POST"])
def exam_stage(eid):
    db = get_db()
    target = request.form.get("stage")
    if target not in h.STAGE_LABEL:
        flash("Unknown stage.", "danger")
        return redirect(url_for("admin.exam_view", eid=eid))
    n_rub = db.execute("SELECT COUNT(*) FROM rubrics WHERE exam_id=?", (eid,)).fetchone()[0]
    n_team = db.execute("SELECT COUNT(*) FROM exam_examiners WHERE exam_id=?", (eid,)).fetchone()[0]
    n_slot = db.execute("SELECT COUNT(*) FROM slots WHERE exam_id=? AND status='active'", (eid,)).fetchone()[0]
    if target in ("slot_creation", "booking") and not (n_rub and n_team):
        flash("Add at least one rubric criterion and one examiner before opening this exam.", "warning")
    elif target == "booking" and not n_slot:
        flash("No slots exist yet - examiners have to create some before booking can open.", "warning")
    else:
        db.execute("UPDATE exams SET stage=? WHERE id=?", (target, eid))
        flash("Stage changed to %s." % h.STAGE_LABEL[target], "success")
    return redirect(url_for("admin.exam_view", eid=eid))


@bp.route("/exams/<int:eid>/assign", methods=["POST"])
def exam_assign(eid):
    uid = request.form.get("examiner_id", type=int)
    ok = get_db().execute("SELECT 1 FROM users WHERE id=? AND role='examiner' AND status='active'", (uid,)).fetchone()
    if ok:
        get_db().execute("INSERT OR IGNORE INTO exam_examiners VALUES(?,?)", (eid, uid))
        flash("Examiner assigned.", "success")
    else:
        flash("Pick an active examiner.", "danger")
    return redirect(url_for("admin.exam_view", eid=eid))


@bp.route("/exams/<int:eid>/unassign/<int:uid>", methods=["POST"])
def exam_unassign(eid, uid):
    db = get_db()
    if db.execute("SELECT 1 FROM slots WHERE exam_id=? AND examiner_id=? AND status='active'", (eid, uid)).fetchone():
        flash("That examiner already has slots in this exam. Move or cancel those first.", "warning")
    else:
        db.execute("DELETE FROM exam_examiners WHERE exam_id=? AND examiner_id=?", (eid, uid))
        flash("Examiner removed from this examination.", "info")
    return redirect(url_for("admin.exam_view", eid=eid))


@bp.route("/exams/<int:eid>/publish", methods=["POST"])
def exam_publish(eid):
    db = get_db()
    waiting = db.execute("SELECT COUNT(*) FROM bookings WHERE exam_id=? AND status='booked' AND id NOT IN "
                         "(SELECT booking_id FROM evaluations)", (eid,)).fetchone()[0]
    cur = db.execute("UPDATE evaluations SET published=1 WHERE published=0 AND booking_id IN "
                     "(SELECT id FROM bookings WHERE exam_id=?)", (eid,))
    flash("Published %d result(s)." % cur.rowcount + (" %d booking(s) are still unevaluated." % waiting if waiting else ""),
          "success" if cur.rowcount else "info")
    return redirect(url_for("admin.exam_view", eid=eid))


# ---------------------------------------------------------------- rubrics
def read_rubric(f):
    crit = f.get("criterion", "").strip()
    mx, w = f.get("max_marks", type=float), f.get("weight", type=float)
    if not crit or not mx or mx <= 0 or not w or w <= 0:
        return None
    return crit, mx, w, f.get("description", "").strip()


@bp.route("/exams/<int:eid>/rubrics", methods=["POST"])
def rubric_add(eid):
    r = read_rubric(request.form)
    if r is None:
        flash("A rubric needs a name, positive max marks and a positive weightage.", "danger")
    else:
        get_db().execute("INSERT INTO rubrics(exam_id,criterion,max_marks,weight,description) VALUES(?,?,?,?,?)",
                         (eid,) + r)
        flash("Criterion added.", "success")
    return redirect(url_for("admin.exam_view", eid=eid))


@bp.route("/rubrics/<int:rid>", methods=["POST"])
def rubric_edit(rid):
    row = h.fetch_or_404("SELECT * FROM rubrics WHERE id=?", (rid,))
    r = read_rubric(request.form)
    if r is None:
        flash("Rubric not saved - check the values.", "danger")
    else:
        get_db().execute("UPDATE rubrics SET criterion=?, max_marks=?, weight=?, description=? WHERE id=?", r + (rid,))
        flash("Criterion updated.", "success")
    return redirect(url_for("admin.exam_view", eid=row["exam_id"]))


@bp.route("/rubrics/<int:rid>/delete", methods=["POST"])
def rubric_delete(rid):
    row = h.fetch_or_404("SELECT * FROM rubrics WHERE id=?", (rid,))
    db = get_db()
    if db.execute("SELECT 1 FROM scores WHERE rubric_id=?", (rid,)).fetchone():
        flash("Marks were already given on this criterion, so it can't be removed.", "warning")
    else:
        db.execute("DELETE FROM rubrics WHERE id=?", (rid,))
        flash("Criterion removed.", "info")
    return redirect(url_for("admin.exam_view", eid=row["exam_id"]))


# -------------------------------------------------------- people & lists
@bp.route("/examiners", methods=["GET", "POST"])
def examiners():
    db = get_db()
    if request.method == "POST":
        f = request.form
        name, email, pw = f.get("name", "").strip(), f.get("email", "").strip().lower(), f.get("password", "")
        if len(name) < 2 or "@" not in email or len(pw) < 6:
            flash("Name, a valid email and a password of 6+ characters are needed.", "danger")
        else:
            try:
                db.execute("INSERT INTO users(role,name,email,password_hash,department) VALUES('examiner',?,?,?,?)",
                           (name, email, generate_password_hash(pw), f.get("department", "").strip()))
                flash("Examiner added and approved.", "success")
            except sqlite3.IntegrityError:
                flash("That email is already registered.", "danger")
        return redirect(url_for("admin.examiners"))
    q = request.args.get("q", "")
    rows = db.execute(
        "SELECT u.*, (SELECT COUNT(*) FROM exam_examiners WHERE examiner_id=u.id) AS n_exams FROM users u "
        "WHERE role='examiner' AND (name LIKE ? OR email LIKE ? OR CAST(id AS TEXT)=?) "
        "ORDER BY (status='pending') DESC, name", (like(q), like(q), q.strip())).fetchall()
    return render_template("admin/examiners.html", rows=rows, q=q)


@bp.route("/examiners/<int:uid>/<action>", methods=["POST"])
def examiner_action(uid, action):
    new = {"approve": "active", "activate": "active", "deactivate": "deactivated"}.get(action)
    h.fetch_or_404("SELECT id FROM users WHERE id=? AND role='examiner'", (uid,))
    if new is None:
        flash("Unknown action.", "danger")
    else:
        get_db().execute("UPDATE users SET status=? WHERE id=?", (new, uid))
        flash("Examiner is now %s." % new, "success")
    return redirect(url_for("admin.examiners"))


@bp.route("/students")
def students():
    q = request.args.get("q", "")
    rows = get_db().execute(
        f"SELECT u.*, (SELECT COUNT(*) FROM bookings WHERE student_id=u.id AND status IN {h.LIVE}) AS n_book "
        "FROM users u WHERE role='student' AND (name LIKE ? OR email LIKE ? OR CAST(id AS TEXT)=?) ORDER BY name",
        (like(q), like(q), q.strip())).fetchall()
    return render_template("admin/students.html", rows=rows, q=q)


@bp.route("/slots")
def slots():
    db = get_db()
    eid = request.args.get("exam", type=int)
    sql = h.SLOT_SELECT + (" WHERE s.exam_id=?" if eid else "") + " ORDER BY s.slot_date, s.start_time"
    rows = db.execute(sql, (eid,) if eid else ()).fetchall()
    team = {}
    for r in db.execute("SELECT x.exam_id, u.id, u.name FROM exam_examiners x JOIN users u ON u.id=x.examiner_id "
                        "WHERE u.status='active'"):
        team.setdefault(r["exam_id"], []).append(r)
    exams = db.execute("SELECT id, name FROM exams ORDER BY id").fetchall()
    return render_template("admin/slots.html", rows=rows, team=team, exams=exams, eid=eid)


@bp.route("/slots/<int:sid>/examiner", methods=["POST"])
def slot_examiner(sid):
    db = get_db()
    slot = h.fetch_or_404("SELECT * FROM slots WHERE id=?", (sid,))
    new = request.form.get("examiner_id", type=int)
    if not db.execute("SELECT 1 FROM exam_examiners x JOIN users u ON u.id=x.examiner_id WHERE x.exam_id=? "
                      "AND x.examiner_id=? AND u.status='active'", (slot["exam_id"], new)).fetchone():
        flash("That examiner is not assigned to this examination.", "danger")
    elif h.slot_clash(db, new, slot["slot_date"], slot["start_time"], slot["end_time"], ignore=sid):
        flash("That examiner already has a slot overlapping this time.", "danger")
    else:
        db.execute("UPDATE slots SET examiner_id=? WHERE id=?", (new, sid))
        flash("Examiner changed for this slot.", "success")
    return redirect(request.referrer or url_for("admin.slots"))


@bp.route("/bookings")
def bookings():
    q = request.args.get("q", "")
    status = request.args.get("status", "")
    rows = get_db().execute(
        """SELECT b.*, u.name AS student, u.email AS student_email, e.name AS exam_name, s.slot_date,
                  s.start_time, s.end_time, x.name AS examiner, ev.total, ev.published
           FROM bookings b JOIN users u ON u.id=b.student_id JOIN slots s ON s.id=b.slot_id
           JOIN exams e ON e.id=b.exam_id JOIN users x ON x.id=s.examiner_id
           LEFT JOIN evaluations ev ON ev.booking_id=b.id
           WHERE (u.name LIKE ? OR u.email LIKE ? OR e.name LIKE ? OR CAST(b.id AS TEXT)=? OR CAST(u.id AS TEXT)=?)
             AND (?='' OR b.status=?) ORDER BY s.slot_date DESC, s.start_time""",
        (like(q), like(q), like(q), q.strip(), q.strip(), status, status)).fetchall()
    return render_template("admin/bookings.html", rows=rows, q=q, status=status)


@bp.route("/bookings/<int:bid>/move", methods=["GET", "POST"])
def booking_move(bid):
    db = get_db()
    b = h.fetch_or_404("SELECT b.*, u.name AS student FROM bookings b JOIN users u ON u.id=b.student_id "
                       "WHERE b.id=?", (bid,))
    if b["status"] != "booked":
        flash("Only active bookings can be rescheduled.", "warning")
        return redirect(url_for("admin.bookings"))
    if request.method == "POST":
        target = request.form.get("slot_id", type=int)
        with atomic():
            slot = db.execute(h.SLOT_SELECT + " WHERE s.id=?", (target,)).fetchone()
            if slot is None or slot["exam_id"] != b["exam_id"] or slot["status"] != "active":
                flash("Choose a valid slot of the same examination.", "danger")
            elif slot["taken"] >= slot["capacity"]:
                flash("That slot is full.", "danger")
            else:
                db.execute("UPDATE bookings SET slot_id=? WHERE id=?", (target, bid))
                flash("Booking moved.", "success")
                return redirect(url_for("admin.bookings"))
    options = [s for s in db.execute(h.SLOT_SELECT + " WHERE s.exam_id=? AND s.status='active' AND s.slot_date >= ? "
                                     "AND s.id != ? ORDER BY s.slot_date, s.start_time",
                                     (b["exam_id"], h.today(), b["slot_id"]))
               if s["taken"] < s["capacity"]]
    return render_template("admin/booking_move.html", b=b, options=options)
