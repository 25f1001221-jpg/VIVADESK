from functools import wraps

from flask import Blueprint, jsonify, request, session

import helpers as h
from db import get_db

bp = Blueprint("api", __name__, url_prefix="/api")


def api_role(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            u = h.current_user()
            if u is None:
                return jsonify(error="login required"), 401
            if roles and u["role"] not in roles:
                return jsonify(error="not allowed for your role"), 403
            return fn(*a, **kw)
        return wrapper
    return deco


def rows(cur):
    return [dict(r) for r in cur]


@bp.route("/csrf")
def csrf():
    from app import csrf_token
    return jsonify(token=csrf_token())


@bp.route("/exams")
@api_role()
def exams():
    cur = get_db().execute("SELECT e.id, e.name, e.kind, e.duration_min, e.max_marks, e.stage, e.book_start, e.book_end,"
                           " c.code AS course_code FROM exams e JOIN courses c ON c.id=e.course_id WHERE e.stage != 'draft'"
                           " OR ?='admin' ORDER BY e.id", (h.current_user()["role"],))
    return jsonify(rows(cur))


@bp.route("/exams/<int:eid>/slots")
@api_role()
def exam_slots(eid):
    out = []
    for s in get_db().execute(h.SLOT_SELECT + " WHERE s.exam_id=? AND s.status='active' ORDER BY s.slot_date, s.start_time", (eid,)):
        out.append(dict(id=s["id"], date=s["slot_date"], start=s["start_time"], end=s["end_time"], examiner=s["examiner_name"],
                        capacity=s["capacity"], seats_left=max(s["capacity"] - s["taken"], 0), state=h.slot_state(s)))
    return jsonify(out)


@bp.route("/bookings", methods=["GET", "POST"])
@api_role("student", "admin", "examiner")
def bookings():
    me, db = h.current_user(), get_db()
    if request.method == "POST":
        if me["role"] != "student":
            return jsonify(error="only students can book"), 403
        ok, msg = h.book_slot(me["id"], (request.get_json(silent=True) or {}).get("slot_id", 0))
        return jsonify(ok=ok, message=msg), (201 if ok else 409)
    base = ("SELECT b.id, b.status, b.booked_at, u.name AS student, e.name AS exam, s.slot_date, s.start_time "
            "FROM bookings b JOIN users u ON u.id=b.student_id JOIN exams e ON e.id=b.exam_id "
            "JOIN slots s ON s.id=b.slot_id ")
    if me["role"] == "student":
        cur = db.execute(base + "WHERE b.student_id=? ORDER BY b.id DESC", (me["id"],))
    elif me["role"] == "examiner":
        cur = db.execute(base + "WHERE s.examiner_id=? ORDER BY b.id DESC", (me["id"],))
    else:
        cur = db.execute(base + "ORDER BY b.id DESC")
    return jsonify(rows(cur))


@bp.route("/bookings/<int:bid>", methods=["DELETE"])
@api_role("student")
def cancel(bid):
    ok, msg = h.cancel_booking(h.current_user()["id"], bid)
    return jsonify(ok=ok, message=msg), (200 if ok else 409)


@bp.route("/stats")
@api_role("admin")
def stats():
    db = get_db()
    one = lambda sql: db.execute(sql).fetchone()[0]
    return jsonify(courses=one("SELECT COUNT(*) FROM courses"), exams=one("SELECT COUNT(*) FROM exams"),
                   examiners=one("SELECT COUNT(*) FROM users WHERE role='examiner'"),
                   students=one("SELECT COUNT(*) FROM users WHERE role='student'"),
                   slots=one("SELECT COUNT(*) FROM slots WHERE status='active'"),
                   bookings=one(f"SELECT COUNT(*) FROM bookings WHERE status IN {h.LIVE}"))


@bp.route("/examiners")
@api_role("admin")
def examiners():
    return jsonify(rows(get_db().execute("SELECT id, name, email, department, status FROM users WHERE role='examiner'")))


@bp.route("/students")
@api_role("admin")
def students():
    return jsonify(rows(get_db().execute("SELECT id, name, email, status FROM users WHERE role='student'")))
