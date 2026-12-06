from flask import Blueprint, Response, flash, redirect, render_template, request, url_for

import helpers as h
from db import get_db

bp = Blueprint("student", __name__, url_prefix="/student")
bp.before_request(h.role_gate("student"))

MY_BOOKINGS = """
    SELECT b.*, e.name AS exam_name, e.kind, e.book_end, e.stage, c.code, s.slot_date, s.start_time, s.end_time,
           x.name AS examiner, ev.total, ev.remarks, ev.published, e.max_marks
    FROM bookings b JOIN exams e ON e.id=b.exam_id JOIN courses c ON c.id=e.course_id
    JOIN slots s ON s.id=b.slot_id JOIN users x ON x.id=s.examiner_id
    LEFT JOIN evaluations ev ON ev.booking_id=b.id
    WHERE b.student_id=? """


@bp.route("/")
def dashboard():
    me, db = h.current_user(), get_db()
    mine = db.execute(MY_BOOKINGS + "ORDER BY s.slot_date, s.start_time", (me["id"],)).fetchall()
    upcoming = [b for b in mine if b["status"] == "booked" and b["slot_date"] >= h.today()]
    results = [b for b in mine if b["published"]]
    open_exams = [e for e in db.execute("SELECT e.*, c.code FROM exams e JOIN courses c ON c.id=e.course_id "
                                        "WHERE e.stage='booking'") if h.can_book(e)]
    open_slots = 0
    for e in open_exams:
        open_slots += sum(1 for s in db.execute(h.SLOT_SELECT + " WHERE s.exam_id=? AND s.status='active' "
                                                "AND s.slot_date >= ?", (e["id"], h.today())) if s["taken"] < s["capacity"])
    return render_template("student/dashboard.html", upcoming=upcoming, results=results,
                           open_exams=open_exams, open_slots=open_slots,
                           booked=[b for b in mine if b["status"] == "booked"])


@bp.route("/exams")
def exams():
    q, kind = request.args.get("q", ""), request.args.get("kind", "")
    course = request.args.get("course", type=int)
    db = get_db()
    rows = db.execute(
        "SELECT e.*, c.code, c.name AS course_name FROM exams e JOIN courses c ON c.id=e.course_id "
        "WHERE e.stage IN ('slot_creation','booking','closed') AND (e.name LIKE ? OR c.name LIKE ? OR c.code LIKE ?) "
        "AND (?='' OR e.kind=?) AND (? IS NULL OR e.course_id=?) ORDER BY e.book_start",
        ("%" + q + "%",) * 3 + (kind, kind, course, course)).fetchall()
    courses = db.execute("SELECT id, code FROM courses ORDER BY code").fetchall()
    return render_template("student/exams.html", rows=rows, q=q, kind=kind, course=course, courses=courses,
                           can_book=h.can_book)


@bp.route("/exams/<int:eid>")
def exam_view(eid):
    me, db = h.current_user(), get_db()
    exam = h.fetch_or_404("SELECT e.*, c.code, c.name AS course_name FROM exams e JOIN courses c ON c.id=e.course_id "
                          "WHERE e.id=? AND e.stage != 'draft'", (eid,))
    slots = db.execute(h.SLOT_SELECT + " WHERE s.exam_id=? AND s.status='active' ORDER BY s.slot_date, s.start_time",
                       (eid,)).fetchall()
    held = db.execute(f"SELECT * FROM bookings WHERE student_id=? AND exam_id=? AND status IN {h.LIVE}",
                      (me["id"], eid)).fetchone()
    return render_template("student/exam_view.html", exam=exam, slots=slots, held=held, open_now=h.can_book(exam))


@bp.route("/slots/<int:sid>/book", methods=["POST"])
def book(sid):
    ok, msg = h.book_slot(h.current_user()["id"], sid)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("student.bookings") if ok else (request.referrer or url_for("student.exams")))


@bp.route("/bookings")
def bookings():
    rows = get_db().execute(MY_BOOKINGS + "ORDER BY b.booked_at DESC, b.id DESC", (h.current_user()["id"],)).fetchall()
    return render_template("student/bookings.html", rows=rows, can_cancel=lambda b: b["status"] == "booked"
                           and b["stage"] == "booking" and h.today() <= b["book_end"])


@bp.route("/bookings/<int:bid>/cancel", methods=["POST"])
def cancel(bid):
    ok, msg = h.cancel_booking(h.current_user()["id"], bid)
    flash(msg, "info" if ok else "danger")
    return redirect(url_for("student.bookings"))


@bp.route("/results")
def results():
    rows = get_db().execute(MY_BOOKINGS + "AND ev.published=1 ORDER BY s.slot_date DESC", (h.current_user()["id"],)).fetchall()
    return render_template("student/results.html", rows=rows)


@bp.route("/results/<int:bid>/scorecard")
def scorecard(bid):
    me, db = h.current_user(), get_db()
    b = h.fetch_or_404(MY_BOOKINGS + "AND b.id=? AND ev.published=1", (me["id"], bid))
    parts = db.execute("SELECT r.criterion, r.max_marks, r.weight, sc.marks FROM scores sc "
                       "JOIN rubrics r ON r.id=sc.rubric_id JOIN evaluations ev ON ev.id=sc.evaluation_id "
                       "WHERE ev.booking_id=? ORDER BY r.id", (bid,)).fetchall()
    html = render_template("student/scorecard.html", b=b, parts=parts)
    return Response(html, mimetype="text/html",
                    headers={"Content-Disposition": "attachment; filename=scorecard_%d.html" % bid})
