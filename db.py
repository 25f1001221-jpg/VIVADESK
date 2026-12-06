import os
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta

import click
from flask import current_app, g
from werkzeug.security import generate_password_hash

HERE = os.path.dirname(os.path.abspath(__file__))


def get_db():
    if "db" not in g:
        con = sqlite3.connect(current_app.config["DATABASE"], isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        g.db = con
    return g.db


def close_db(_=None):
    con = g.pop("db", None)
    if con is not None:
        con.close()


@contextmanager
def atomic():
    """Run a block as one write transaction (locks the file up front so two
    students can't grab the last seat at the same moment)."""
    con = get_db()
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")


def init_db(demo=False):
    con = get_db()
    with open(os.path.join(HERE, "schema.sql")) as f:
        con.executescript(f.read())
    pw = os.environ.get("VIVADESK_ADMIN_PASSWORD", "admin123")
    con.execute(
        "INSERT INTO users(role,name,email,password_hash) VALUES('admin','Exam Office',?,?)",
        ("admin@vivadesk.local", generate_password_hash(pw)),
    )
    
    if demo:
        seed_demo(con)


def _iso(offset):
    return (date.today() + timedelta(days=offset)).isoformat()


def seed_demo(con):
    """A small believable data set so every screen has something on it."""
    pw = generate_password_hash("demo123")

    def user(role, name, email, status="active", dept=None):
        return con.execute(
            "INSERT INTO users(role,name,email,password_hash,status,department) VALUES(?,?,?,?,?,?)",
            (role, name, email, pw, status, dept),
        ).lastrowid

    meera = user("examiner", "Dr. Meera Iyer", "meera@vivadesk.local", dept="Computer Science")
    arjun = user("examiner", "Prof. Arjun Nair", "arjun@vivadesk.local", dept="Data Systems")
    user("examiner", "Dr. Sana Qureshi", "sana@vivadesk.local", "pending", "Statistics")
    studs = [
        user("student", n, e)
        for n, e in [
            ("Kabir Menon", "kabir@vivadesk.local"),
            ("Ishita Rao", "ishita@vivadesk.local"),
            ("Tanmay Joshi", "tanmay@vivadesk.local"),
            ("Farah Siddiqui", "farah@vivadesk.local"),
            ("Neel Banerjee", "neel@vivadesk.local"),
            ("Pooja Verma", "pooja@vivadesk.local"),
        ]
    ]

    def course(code, name, desc):
        return con.execute("INSERT INTO courses(code,name,description) VALUES(?,?,?)", (code, name, desc)).lastrowid

    py = course("PY101", "Python Programming", "Core Python, functions, files and basic OOP.")
    db_ = course("DB201", "Database Management", "Relational design, SQL and normalisation.")
    st = course("ST101", "Statistics for Data Science", "Descriptive stats and probability basics.")

    def exam(cid, name, kind, dur, mx, stage, cs, ce, bs, be):
        return con.execute(
            "INSERT INTO exams(course_id,name,kind,duration_min,max_marks,stage,create_start,create_end,book_start,book_end)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (cid, name, kind, dur, mx, stage, cs, ce, bs, be),
        ).lastrowid

    e_viva = exam(py, "Python End-Term Viva", "Viva", 15, 50, "booking", _iso(-10), _iso(-3), _iso(-2), _iso(6))
    e_prac = exam(db_, "SQL Practical", "Practical", 30, 40, "closed", _iso(-30), _iso(-20), _iso(-19), _iso(-10))
    e_draft = exam(st, "Statistics Assessment", "Assessment", 20, 30, "draft", _iso(2), _iso(8), _iso(9), _iso(15))

    def rubric(eid, crit, mx, w, desc):
        return con.execute(
            "INSERT INTO rubrics(exam_id,criterion,max_marks,weight,description) VALUES(?,?,?,?,?)",
            (eid, crit, mx, w, desc),
        ).lastrowid

    rv = [
        rubric(e_viva, "Concept clarity", 10, 40, "Explains the basics without prompting"),
        rubric(e_viva, "Code reading", 10, 35, "Can trace a short snippet"),
        rubric(e_viva, "Communication", 5, 25, "Answers are structured and to the point"),
    ]
    rp = [
        rubric(e_prac, "Query correctness", 20, 60, "Result sets match the expected output"),
        rubric(e_prac, "Schema reasoning", 10, 40, "Keys and constraints are justified"),
    ]
    rubric(e_draft, "Problem solving", 10, 100, None)

    for eid, people in [(e_viva, (meera, arjun)), (e_prac, (arjun,)), (e_draft, (meera,))]:
        for p in people:
            con.execute("INSERT INTO exam_examiners VALUES(?,?)", (eid, p))

    def slot(eid, ex, off, a, b, cap):
        return con.execute(
            "INSERT INTO slots(exam_id,examiner_id,slot_date,start_time,end_time,capacity) VALUES(?,?,?,?,?,?)",
            (eid, ex, _iso(off), a, b, cap),
        ).lastrowid

    s1 = slot(e_viva, meera, 9, "10:00", "11:00", 4)
    s2 = slot(e_viva, meera, 9, "14:00", "15:00", 2)
    s3 = slot(e_viva, arjun, 10, "11:00", "12:00", 3)
    s4 = slot(e_prac, arjun, -8, "10:00", "12:00", 3)

    def book(stu, sl, eid, status="booked"):
        return con.execute(
            "INSERT INTO bookings(student_id,slot_id,exam_id,status) VALUES(?,?,?,?)", (stu, sl, eid, status)
        ).lastrowid

    book(studs[0], s1, e_viva)
    book(studs[1], s1, e_viva)
    book(studs[2], s2, e_viva)
    book(studs[3], s2, e_viva)  # slot 2 is now full
    b_a = book(studs[0], s4, e_prac, "completed")
    b_b = book(studs[1], s4, e_prac, "completed")
    book(studs[2], s4, e_prac)  # waiting for marks

    def evaluate(bid, marks, published, remark):
        mx = 40
        tot = sum(m / r[0] * r[1] for m, r in zip(marks, [(20, 60), (10, 40)])) / 100 * mx
        eid_ = con.execute(
            "INSERT INTO evaluations(booking_id,total,remarks,published) VALUES(?,?,?,?)",
            (bid, round(tot, 2), remark, published),
        ).lastrowid
        for m, r in zip(marks, rp):
            con.execute("INSERT INTO scores VALUES(?,?,?)", (eid_, r, m))

    evaluate(b_a, (17, 8), 1, "Good joins, could explain composite keys better.")
    evaluate(b_b, (12, 7), 0, "Grouping logic needs practice.")


def init_app(app):
    app.teardown_appcontext(close_db)

    @app.cli.command("init-db")
    @click.option("--demo", is_flag=True, help="also load sample users and exams")
    def _cmd(demo):
        """Wipe the database and start fresh."""
        init_db(demo)
        click.echo("Database ready" + (" (with demo data)." if demo else "."))

    if not os.path.exists(app.config["DATABASE"]):
        with app.app_context():
            init_db()
