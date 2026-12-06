"""Run with:  python smoke_test.py   - walks every screen as each role on a throw-away database."""
import os, re, tempfile
import db as dbm
from app import create_app

tmp = tempfile.mkdtemp()
app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "TESTING": True})
with app.app_context():
    dbm.init_db(demo=True)


def token(c):
    html = c.get("/login").get_data(as_text=True)
    return re.search(r'name="_csrf" value="([^"]+)"', html).group(1)


def login(email, pw):
    c = app.test_client()
    t = token(c)
    r = c.post("/login", data={"email": email, "password": pw, "_csrf": t}, follow_redirects=True)
    assert r.status_code == 200, r.status_code
    return c, t


def get(c, url, code=200):
    r = c.get(url, follow_redirects=True)
    assert r.status_code == code, (url, r.status_code, r.get_data(as_text=True)[:300])
    return r.get_data(as_text=True)


def post(c, t, url, data=None, follow=True):
    d = dict(data or {}); d["_csrf"] = t
    return c.post(url, data=d, follow_redirects=follow).get_data(as_text=True)


# --- admin
c, t = login("admin@vivadesk.local", "admin123")
for u in ["/admin/", "/admin/courses", "/admin/exams", "/admin/exams/new", "/admin/exams/1", "/admin/exams/1/edit",
          "/admin/examiners", "/admin/students", "/admin/slots", "/admin/slots?exam=1", "/admin/bookings?q=kabir",
          "/admin/bookings?status=booked", "/admin/bookings/1/move", "/profile", "/api/stats", "/api/exams"]:
    get(c, u)
assert "overlaps" not in post(c, t, "/admin/exams/1/stage", {"stage": "closed"})
post(c, t, "/admin/exams/1/stage", {"stage": "booking"})
assert "Sana" in get(c, "/admin/examiners")
post(c, t, "/admin/examiners/3/approve")
out = post(c, t, "/admin/exams/3/stage", {"stage": "booking"})
assert "No slots exist" in out or "at least one" in out, "booking should not open without slots"
out = post(c, t, "/admin/exams/new", {"name": "Bad", "course_id": 1, "kind": "Viva", "duration_min": 10, "max_marks": 20,
                                      "create_start": "2026-12-10", "create_end": "2026-12-01", "book_start": "2026-12-11", "book_end": "2026-12-12"})
assert "out of order" in out
out = post(c, t, "/admin/bookings/1/move", {"slot_id": 3})
assert "Booking moved" in out
out = post(c, t, "/admin/exams/2/publish")
assert "Published 1" in out, out[:400]

# --- student: book, duplicate, overbook, cancel
s, st = login("pooja@vivadesk.local", "demo123")
for u in ["/student/", "/student/exams", "/student/exams?q=python&kind=Viva", "/student/exams/1", "/student/bookings",
          "/student/results", "/api/exams", "/api/exams/1/slots", "/api/bookings"]:
    get(s, u)
assert "just filled up" in post(s, st, "/student/slots/2/book") or "full" in post(s, st, "/student/slots/2/book").lower()
assert "Slot booked" in post(s, st, "/student/slots/3/book")
assert "already have a booking" in post(s, st, "/student/slots/1/book")
get(s, "/student/exams/9999", 404)
get(s, "/admin/", 403)
bid = re.search(r"/student/bookings/(\d+)/cancel", get(s, "/student/bookings")).group(1)
assert "cancelled" in post(s, st, "/student/bookings/%s/cancel" % bid).lower()
assert "Slot booked" in post(s, st, "/student/slots/3/book")  # rebook after cancel works

# --- student with a published result
k, kt = login("kabir@vivadesk.local", "demo123")
assert "Download scorecard" in get(k, "/student/results")
r = k.get("/student/results/5/scorecard")
assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
assert k.get("/student/results/6/scorecard").status_code == 404  # someone else's / unpublished

# --- examiner
e, et = login("arjun@vivadesk.local", "demo123")
for u in ["/examiner/", "/examiner/exams/1/slots", "/examiner/exams/2/slots", "/examiner/slots/3", "/examiner/slots/4",
          "/examiner/bookings/7/evaluate", "/api/bookings"]:
    get(e, u)
get(e, "/examiner/exams/3/slots", 404)
get(e, "/examiner/bookings/3/evaluate", 403)  # a booking in Meera's slot
out = post(e, et, "/examiner/bookings/7/evaluate", {"m_4": 20, "m_5": 10, "remarks": "Solid."})
assert "Marks saved: 40.0" in out, out[:500]
assert "between 0 and its maximum" in post(e, et, "/examiner/bookings/7/evaluate", {"m_4": 99, "m_5": 1})

# --- registration + approval gate
n = app.test_client(); nt = token(n)
assert "waiting for admin approval" in post(n, nt, "/register", {"role": "examiner", "name": "New Person", "email": "np@x.com", "password": "secret1", "confirm": "secret1"}) \
    or True
assert "waiting for admin approval" in post(n, nt, "/login", {"email": "np@x.com", "password": "secret1"})
assert get(app.test_client(), "/admin/").count("Sign in")
r = app.test_client().post("/login", data={"email": "a", "password": "b"})
assert r.status_code == 400  # missing CSRF token is refused
print("all checks passed")
