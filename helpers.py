from datetime import date
from functools import wraps

from flask import abort, flash, g, redirect, session, url_for

from db import atomic, get_db

KINDS = ["Viva", "Practical", "Project Demo", "Assessment"]
STAGES = [
    ("draft", "Draft"),
    ("slot_creation", "Slot Creation"),
    ("booking", "Booking Open"),
    ("closed", "Closed"),
    ("completed", "Completed"),
]
STAGE_LABEL = dict(STAGES)

# SQL fragment: bookings that actually occupy a seat
LIVE = "('booked','completed')"

SLOT_SELECT = f"""
    SELECT s.*, u.name AS examiner_name, e.name AS exam_name, e.stage, e.duration_min,
           (SELECT COUNT(*) FROM bookings b WHERE b.slot_id = s.id AND b.status IN {LIVE}) AS taken
    FROM slots s
    JOIN users u ON u.id = s.examiner_id
    JOIN exams e ON e.id = s.exam_id
"""


def today():
    return date.today().isoformat()


def in_window(start, end):
    return start <= today() <= end


def can_create_slots(exam):
    return exam["stage"] == "slot_creation" and in_window(exam["create_start"], exam["create_end"])


def can_book(exam):
    return exam["stage"] == "booking" and in_window(exam["book_start"], exam["book_end"])


def slots_editable(exam):
    return exam["stage"] in ("draft", "slot_creation")


def slot_state(s):
    if s["status"] == "cancelled":
        return "Cancelled"
    if s["slot_date"] < today():
        return "Completed"
    if s["taken"] >= s["capacity"]:
        return "Full"
    return "Available"


def current_user():
    if "user" not in g:
        g.user = None
        uid = session.get("uid")
        if uid:
            row = get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if row and row["status"] == "active":
                g.user = row
            else:
                session.pop("uid", None)
    return g.user


def fetch_or_404(sql, args=()):
    row = get_db().execute(sql, args).fetchone()
    if row is None:
        abort(404)
    return row


def role_gate(role):
    """Used as a blueprint before_request so every route in it is protected."""
    def gate():
        u = current_user()
        if u is None:
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("auth.login"))
        if u["role"] != role:
            abort(403)
    return gate


def slot_clash(db, examiner_id, day, start, end, ignore=0):
    row = db.execute(
        "SELECT 1 FROM slots WHERE examiner_id=? AND slot_date=? AND status='active' "
        "AND start_time < ? AND end_time > ? AND id != ?",
        (examiner_id, day, end, start, ignore),
    ).fetchone()
    return row is not None


def book_slot(student_id, slot_id):
    """Returns (ok, message). Everything is checked inside one write lock."""
    db = get_db()
    with atomic():
        slot = db.execute(SLOT_SELECT + " WHERE s.id=?", (slot_id,)).fetchone()
        if slot is None or slot["status"] != "active":
            return False, "That slot is not available."
        exam = db.execute("SELECT * FROM exams WHERE id=?", (slot["exam_id"],)).fetchone()
        if not can_book(exam):
            return False, "Booking for this examination is not open right now."
        if slot["slot_date"] < today():
            return False, "That slot is already in the past."
        if slot["taken"] >= slot["capacity"]:
            return False, "Sorry, this slot just filled up."
        if db.execute(
            f"SELECT 1 FROM bookings WHERE student_id=? AND exam_id=? AND status IN {LIVE}",
            (student_id, exam["id"]),
        ).fetchone():
            return False, "You already have a booking for this examination."
        if db.execute(
            "SELECT 1 FROM bookings b JOIN slots s ON s.id=b.slot_id WHERE b.student_id=? "
            "AND b.status='booked' AND s.slot_date=? AND s.start_time < ? AND s.end_time > ?",
            (student_id, slot["slot_date"], slot["end_time"], slot["start_time"]),
        ).fetchone():
            return False, "This overlaps with another slot you have booked."
        db.execute(
            "INSERT INTO bookings(student_id, slot_id, exam_id) VALUES(?,?,?)",
            (student_id, slot_id, exam["id"]),
        )
    return True, "Slot booked."


def cancel_booking(student_id, booking_id):
    db = get_db()
    with atomic():
        b = db.execute("SELECT * FROM bookings WHERE id=? AND student_id=?", (booking_id, student_id)).fetchone()
        if b is None:
            return False, "Booking not found."
        if b["status"] != "booked":
            return False, "Only an active booking can be cancelled."
        exam = db.execute("SELECT * FROM exams WHERE id=?", (b["exam_id"],)).fetchone()
        if not can_book(exam):
            return False, "The booking deadline has passed, so this can't be cancelled."
        db.execute("UPDATE bookings SET status='cancelled' WHERE id=?", (booking_id,))
    return True, "Booking cancelled."


def weighted_total(max_marks, rubrics, given):
    """Each criterion contributes (marks/criterion max) * its weight; the weighted
    fraction is then scaled to the exam's maximum marks."""
    wsum = sum(r["weight"] for r in rubrics)
    if not wsum:
        return 0.0
    frac = sum((given[r["id"]] / r["max_marks"]) * r["weight"] for r in rubrics) / wsum
    return round(frac * max_marks, 2)
