from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import helpers as h
from db import atomic, get_db

bp = Blueprint("examiner", __name__, url_prefix="/examiner")
bp.before_request(h.role_gate("examiner"))


def my_exam(eid):
    """The exam row, but only if the admin attached this examiner to it."""
    me = h.current_user()
    return h.fetch_or_404(
        "SELECT e.*, c.code, c.name AS course_name FROM exams e JOIN courses c ON c.id=e.course_id "
        "JOIN exam_examiners x ON x.exam_id=e.id WHERE e.id=? AND x.examiner_id=?", (eid, me["id"]))


@bp.route("/")
def dashboard():
    me, db = h.current_user(), get_db()
    exams = db.execute(
        f"""SELECT e.*, c.code,
            (SELECT COUNT(*) FROM slots WHERE exam_id=e.id AND examiner_id=:u AND status='active') AS n_slots,
            (SELECT COUNT(*) FROM bookings b JOIN slots s ON s.id=b.slot_id WHERE s.examiner_id=:u
                AND b.exam_id=e.id AND b.status IN {h.LIVE}) AS n_booked,
            (SELECT COUNT(*) FROM bookings b JOIN slots s ON s.id=b.slot_id WHERE s.examiner_id=:u
                AND b.exam_id=e.id AND b.status='booked' AND s.slot_date <= :today) AS n_pending
            FROM exams e JOIN courses c ON c.id=e.course_id
            JOIN exam_examiners x ON x.exam_id=e.id WHERE x.examiner_id=:u ORDER BY e.id DESC""",
        {"u": me["id"], "today": h.today()}).fetchall()
    totals = dict(exams=len(exams), slots=sum(e["n_slots"] for e in exams),
                  booked=sum(e["n_booked"] for e in exams), pending=sum(e["n_pending"] for e in exams))
    return render_template("examiner/dashboard.html", exams=exams, t=totals)


@bp.route("/exams/<int:eid>/slots", methods=["GET", "POST"])
def exam_slots(eid):
    me, db = h.current_user(), get_db()
    exam = my_exam(eid)
    if request.method == "POST":
        f = request.form
        day, a, b = f.get("slot_date", ""), f.get("start_time", ""), f.get("end_time", "")
        cap = f.get("capacity", type=int)
        if not h.can_create_slots(exam):
            flash("Slot creation is closed for this examination right now.", "warning")
        elif not (day and a and b and cap):
            flash("Date, both times and capacity are required.", "danger")
        elif a >= b:
            flash("End time must be after the start time.", "danger")
        elif day < h.today():
            flash("A slot can't be in the past.", "danger")
        elif cap < 1 or cap > 100:
            flash("Capacity must be between 1 and 100.", "danger")
        elif h.slot_clash(db, me["id"], day, a, b):
            flash("You already have a slot overlapping that time.", "danger")
        else:
            db.execute("INSERT INTO slots(exam_id,examiner_id,slot_date,start_time,end_time,capacity) "
                       "VALUES(?,?,?,?,?,?)", (eid, me["id"], day, a, b, cap))
            flash("Slot created.", "success")
        return redirect(url_for("examiner.exam_slots", eid=eid))
    slots = db.execute(h.SLOT_SELECT + " WHERE s.exam_id=? AND s.examiner_id=? ORDER BY s.slot_date, s.start_time",
                       (eid, me["id"])).fetchall()
    return render_template("examiner/slots.html", exam=exam, slots=slots,
                           can_create=h.can_create_slots(exam), editable=h.slots_editable(exam))


def my_slot(sid):
    me = h.current_user()
    return h.fetch_or_404(h.SLOT_SELECT + " WHERE s.id=? AND s.examiner_id=?", (sid, me["id"]))


@bp.route("/slots/<int:sid>/edit", methods=["POST"])
def slot_edit(sid):
    me, db = h.current_user(), get_db()
    slot = my_slot(sid)
    exam = my_exam(slot["exam_id"])
    f = request.form
    day, a, b, cap = f.get("slot_date", ""), f.get("start_time", ""), f.get("end_time", ""), f.get("capacity", type=int)
    if not h.slots_editable(exam):
        flash("Booking has started, so slots are locked.", "warning")
    elif slot["taken"]:
        flash("Students are already booked here; the slot can't be changed.", "warning")
    elif not (day and a and b and cap) or a >= b or cap < 1 or day < h.today():
        flash("Check the date, times and capacity.", "danger")
    elif h.slot_clash(db, me["id"], day, a, b, ignore=sid):
        flash("That overlaps another one of your slots.", "danger")
    else:
        db.execute("UPDATE slots SET slot_date=?, start_time=?, end_time=?, capacity=? WHERE id=?", (day, a, b, cap, sid))
        flash("Slot updated.", "success")
    return redirect(url_for("examiner.exam_slots", eid=slot["exam_id"]))


@bp.route("/slots/<int:sid>/remove", methods=["POST"])
def slot_remove(sid):
    slot = my_slot(sid)
    exam = my_exam(slot["exam_id"])
    if not h.slots_editable(exam) or slot["taken"]:
        flash("This slot can't be removed any more (booking started or students booked).", "warning")
    else:
        get_db().execute("UPDATE slots SET status='cancelled' WHERE id=?", (sid,))
        flash("Slot removed.", "info")
    return redirect(url_for("examiner.exam_slots", eid=slot["exam_id"]))


@bp.route("/slots/<int:sid>")
def slot_students(sid):
    slot = my_slot(sid)
    rows = get_db().execute(
        "SELECT b.*, u.name, u.email, ev.id AS eval_id, ev.total, ev.published FROM bookings b "
        "JOIN users u ON u.id=b.student_id LEFT JOIN evaluations ev ON ev.booking_id=b.id "
        "WHERE b.slot_id=? AND b.status != 'cancelled' ORDER BY u.name", (sid,)).fetchall()
    return render_template("examiner/students.html", slot=slot, rows=rows, ready=slot["slot_date"] <= h.today())


@bp.route("/bookings/<int:bid>/evaluate", methods=["GET", "POST"])
def evaluate(bid):
    me, db = h.current_user(), get_db()
    b = h.fetch_or_404(
        "SELECT b.*, u.name AS student, s.slot_date, s.start_time, s.examiner_id, e.name AS exam_name, e.max_marks "
        "FROM bookings b JOIN users u ON u.id=b.student_id JOIN slots s ON s.id=b.slot_id "
        "JOIN exams e ON e.id=b.exam_id WHERE b.id=?", (bid,))
    if b["examiner_id"] != me["id"]:
        abort(403)  # only the examiner who owns the slot may grade it
    if b["status"] == "cancelled":
        flash("That booking was cancelled.", "warning")
        return redirect(url_for("examiner.dashboard"))
    rubrics = db.execute("SELECT * FROM rubrics WHERE exam_id=? ORDER BY id", (b["exam_id"],)).fetchall()
    ev = db.execute("SELECT * FROM evaluations WHERE booking_id=?", (bid,)).fetchone()
    old = {r["rubric_id"]: r["marks"] for r in db.execute(
        "SELECT * FROM scores WHERE evaluation_id=?", (ev["id"],))} if ev else {}
    back = url_for("examiner.slot_students", sid=b["slot_id"])
    if request.method == "POST":
        if b["slot_date"] > h.today():
            flash("This examination hasn't happened yet.", "warning")
            return redirect(back)
        if ev and ev["published"]:
            flash("Results are published; marks are locked.", "warning")
            return redirect(back)
        given, bad = {}, False
        for r in rubrics:
            v = request.form.get("m_%d" % r["id"], type=float)
            if v is None or v < 0 or v > r["max_marks"]:
                bad = True
            given[r["id"]] = v
        if bad or not rubrics:
            flash("Every criterion needs marks between 0 and its maximum.", "danger")
            return render_template("examiner/evaluate.html", b=b, rubrics=rubrics, marks=given,
                                   remarks=request.form.get("remarks", ""), ev=ev, back=back)
        total = h.weighted_total(b["max_marks"], rubrics, given)
        with atomic():
            if ev:
                db.execute("UPDATE evaluations SET total=?, remarks=?, evaluated_at=CURRENT_TIMESTAMP WHERE id=?",
                           (total, request.form.get("remarks", "").strip(), ev["id"]))
                evid = ev["id"]
            else:
                evid = db.execute("INSERT INTO evaluations(booking_id,total,remarks) VALUES(?,?,?)",
                                  (bid, total, request.form.get("remarks", "").strip())).lastrowid
            db.execute("DELETE FROM scores WHERE evaluation_id=?", (evid,))
            for rid, m in given.items():
                db.execute("INSERT INTO scores VALUES(?,?,?)", (evid, rid, m))
            db.execute("UPDATE bookings SET status='completed' WHERE id=?", (bid,))
        flash("Marks saved: %s / %s." % (total, b["max_marks"]), "success")
        return redirect(back)
    return render_template("examiner/evaluate.html", b=b, rubrics=rubrics, marks=old,
                           remarks=ev["remarks"] if ev else "", ev=ev, back=back)
