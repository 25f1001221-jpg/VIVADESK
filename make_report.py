from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether

body = ParagraphStyle("b", fontName="Helvetica", fontSize=10, leading=13.5, spaceAfter=4)
h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, spaceAfter=6)
h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12, spaceBefore=9, spaceAfter=4, textColor=colors.HexColor("#1f4d45"))
cell = ParagraphStyle("c", parent=body, fontSize=9, leading=11.5, spaceAfter=0)
bul = ParagraphStyle("bu", parent=body, leftIndent=12, bulletIndent=2)


def table(rows, widths):
    t = Table([[Paragraph(str(c), cell) for c in r] for r in rows], colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9e2d0")),
                           ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#b9b19c")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


S = []
P = lambda t, st=body: S.append(Paragraph(t, st))
B = lambda t: S.append(Paragraph(t, bul, bulletText="\u2022"))

P("App Development 1 - Project Report", h1)
P("VivaDesk: Examination Slot Management System", ParagraphStyle("s", parent=body, fontSize=11))

P("1. Student details", h2)
S.append(table([
    ["Name", "Rahul Kumar Chaudhary"],
    ["Roll number", "[ADD YOUR ROLL NUMBER]"],
    ["Student email", "[ADD YOUR @ds.study.iitm.ac.in EMAIL]"],
    ["About me", "BS degree student at IIT Madras (diploma level) from Bihar. I work mainly in Python and Java and "
                 "enjoy building small web applications that solve a clear, practical problem."],
], [3.2 * cm, 13.8 * cm]))

P("2. Project details", h2)
P("<b>Problem statement.</b> Build a multi-user web application to manage viva / practical / project-demo "
  "examinations. An Admin (pre-seeded) manages courses, examinations, rubrics, examiners and timelines. Examiners "
  "register, get approved and create time slots. Students register, book slots, view results and download scorecards. "
  "Slot creation and booking must only work inside their configured windows, and a slot can never be overbooked.")
P("<b>Approach.</b> I modelled the exam life-cycle as a <i>stage</i> (Draft, Slot Creation, Booking Open, Closed, Completed) "
  "that the admin controls, combined with date windows stored on the exam. A slot can be created or booked only when the "
  "stage matches <i>and</i> today is inside the window. Seat counts are computed from live bookings instead of a stored counter, "
  "so they cannot drift, and booking runs inside a single locked SQLite transaction (BEGIN IMMEDIATE) so two students cannot "
  "take the last seat together. A partial unique index stops duplicate live bookings per student per exam. "
  "Marks are entered per rubric criterion; the final score is the weighted fraction of the criteria scaled to the exam's maximum marks.")

P("3. AI / LLM declaration", h2)
P("[EDIT THIS TO MATCH WHAT YOU REALLY DID] I used Claude (Anthropic) to generate a large part of the initial code and the "
  "report draft. I read, ran and tested the application myself and I can explain every module and make changes to it during "
  "the viva. Approximate extent of AI use: [__]%.")

P("4. Frameworks and libraries", h2)
S.append(table([
    ["Technology", "Purpose"],
    ["Flask 3 (+ Blueprints)", "Routing and controllers, one blueprint per role"],
    ["Jinja2", "Server-side HTML templates"],
    ["sqlite3 (Python standard library)", "Database access with explicit SQL and transactions"],
    ["Werkzeug security", "Password hashing (generate / check_password_hash)"],
    ["Bootstrap 5", "Responsive UI (only CSS framework used) plus a small custom stylesheet"],
    ["Chart.js", "Admin charts: bookings per exam, examiner workload, evaluation progress"],
    ["HTML5 validation + backend checks", "Required / min / max / pattern on forms and re-validation in every controller"],
], [6 * cm, 11 * cm]))

P("5. Database schema and ER diagram", h2)
P("Nine tables: <b>users</b> (one table for admin / examiner / student with a role and status), <b>courses</b>, <b>exams</b>, "
  "<b>exam_examiners</b> (which examiners belong to which exam), <b>rubrics</b>, <b>slots</b>, <b>bookings</b>, "
  "<b>evaluations</b> (one per booking, with a published flag) and <b>scores</b> (marks per rubric criterion). "
  "Constraints include CHECKs on roles, stages and statuses, UNIQUE email and course code, capacity &gt; 0, start &lt; end time, "
  "foreign keys with cascades, and the partial unique index on (student_id, exam_id) for live bookings. "
  "Cancelled bookings are kept (soft status) so the full history stays available.")
S.append(Image("docs/er_diagram.png", width=17 * cm, height=17 * cm * 786 / 2812))

P("6. API resource endpoints", h2)
S.append(table([
    ["Endpoint", "Method", "Description"],
    ["/api/csrf", "GET", "CSRF token needed for write requests"],
    ["/api/exams", "GET", "List examinations"],
    ["/api/exams/&lt;id&gt;/slots", "GET", "Slots with seats left and state"],
    ["/api/bookings", "GET / POST", "List bookings (role aware) / student books a slot"],
    ["/api/bookings/&lt;id&gt;", "DELETE", "Student cancels before the deadline"],
    ["/api/stats, /api/examiners, /api/students", "GET", "Admin-only summaries"],
], [6.2 * cm, 2.6 * cm, 8.2 * cm]))
P("The OpenAPI definition is submitted separately as <b>api.yaml</b>.")

P("7. Architecture and features", h2)
P("<b>Organisation.</b> <font face='Courier'>app.py</font> creates the app and registers five blueprints in "
  "<font face='Courier'>routes/</font> (auth, admin, examiner, student, api). Each role blueprint guards itself with a "
  "before_request role check. Shared rules (stage windows, booking, cancelling, weighted marks) live in "
  "<font face='Courier'>helpers.py</font>; database setup, transactions and demo data are in <font face='Courier'>db.py</font> and "
  "<font face='Courier'>schema.sql</font>. Templates are grouped per role under <font face='Courier'>templates/</font> and styles "
  "are in <font face='Courier'>static/style.css</font>.")
P("<b>Core features implemented.</b>")
for t in ["Login for all roles, registration for examiners and students, examiners need admin approval, admin is seeded.",
          "Admin: dashboards with counts and charts; CRUD for courses, exams, rubrics; approve / deactivate examiners; open and close slot creation and booking; view and search students, examiners, exams and bookings by name or ID; reschedule bookings; change a slot's examiner; publish results.",
          "Examiner: dashboard (assigned exams, slots, booked students, pending evaluations); create / edit / remove slots only in the creation window and before booking starts; see only their own students; evaluate with rubrics and remarks.",
          "Student: dashboard, search and filter exams, book slots, cancel before the deadline, booking history, schedule, results with remarks, edit profile.",
          "Rules: no overbooking, auto Full state at capacity, no duplicate booking per exam, no overlapping bookings for a student or slots for an examiner, examiners can grade only their own slots."]:
    B(t)
P("<b>Additional features.</b> CSRF protection on every form and API write, downloadable HTML scorecard, Chart.js statistics, "
  "role-aware JSON API, per-criterion weighted scoring, soft-cancel history, and a smoke test (<font face='Courier'>smoke_test.py</font>) "
  "that exercises every screen for each role.")

P("8. Video presentation", h2)
P("Drive link: [PASTE YOUR GOOGLE DRIVE LINK HERE] (access: anyone with the link).")

doc = SimpleDocTemplate("Project_Report.pdf", pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=1.6 * cm,
                        title="VivaDesk Project Report")
doc.build(S)
