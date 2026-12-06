# VivaDesk - Examination Slot Management

A Flask + SQLite web app where an Admin sets up courses, examinations and rubrics,
Examiners publish time slots and grade students, and Students book slots and see results.
Frontend is Jinja2 templates with Bootstrap 5 plus a small custom stylesheet.

## Run it (VS Code terminal)

```bash
python -m venv venv
venv\Scripts\activate            # Windows      |  source venv/bin/activate   (Mac/Linux)
pip install -r requirements.txt
flask --app app init-db --demo   # optional: loads sample users/exams (skip for an empty system)
flask --app app run --debug
```

Open http://127.0.0.1:5000

If you skip `init-db`, the database is created automatically on first run with only the admin account.
Internet is needed in the browser only for the Bootstrap / Chart.js CDN links.

## Logins

| Role     | Email                    | Password   |
|----------|--------------------------|------------|
| Admin    | admin@vivadesk.local     | admin123   |
| Examiner | meera@vivadesk.local     | demo123    |
| Examiner | arjun@vivadesk.local     | demo123    |
| Student  | kabir@vivadesk.local     | demo123    |
| Student  | pooja@vivadesk.local     | demo123    |

(Demo accounts exist only after `init-db --demo`. Set `VIVADESK_ADMIN_PASSWORD` before `init-db` to choose another admin password.)

## How an examination moves through the system

1. Admin creates a course, then an examination (type, marks, four timeline dates).
2. Admin adds rubric criteria (max marks + weightage) and assigns examiners.
3. Admin moves the exam to **Slot Creation** - examiners add slots (only inside the creation window).
4. Admin moves it to **Booking Open** - students book / cancel (only inside the booking window).
5. After the slot date, the examiner enters marks per rubric criterion; the total is weighted and scaled to the exam's maximum marks.
6. Admin publishes results; students view them and download a scorecard.

## Project layout

```
app.py              app factory, CSRF check, template helpers
db.py               sqlite connection, transactions, init-db command, demo data
schema.sql          all tables and constraints
helpers.py          stage/window rules, booking + cancel logic, weighted marks
routes/             auth.py  admin.py  examiner.py  student.py  api.py
templates/          base + one folder per role
static/style.css    custom styling over Bootstrap
api.yaml            OpenAPI definition of the JSON API
smoke_test.py       python smoke_test.py  -> walks every screen as every role
docs/               ER diagram
```
