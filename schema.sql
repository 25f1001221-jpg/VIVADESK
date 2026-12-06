PRAGMA foreign_keys = OFF;
DROP TABLE IF EXISTS scores;
DROP TABLE IF EXISTS evaluations;
DROP TABLE IF EXISTS bookings;
DROP TABLE IF EXISTS slots;
DROP TABLE IF EXISTS rubrics;
DROP TABLE IF EXISTS exam_examiners;
DROP TABLE IF EXISTS exams;
DROP TABLE IF EXISTS courses;
DROP TABLE IF EXISTS users;
PRAGMA foreign_keys = ON;

CREATE TABLE users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    role          TEXT NOT NULL CHECK (role IN ('admin','examiner','student')),
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    phone         TEXT,
    department    TEXT,
    status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','pending','deactivated')),
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE courses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    description TEXT,
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived'))
);

CREATE TABLE exams (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id    INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('Viva','Practical','Project Demo','Assessment')),
    duration_min INTEGER NOT NULL CHECK (duration_min > 0),
    max_marks    INTEGER NOT NULL CHECK (max_marks > 0),
    create_start TEXT NOT NULL,
    create_end   TEXT NOT NULL,
    book_start   TEXT NOT NULL,
    book_end     TEXT NOT NULL,
    stage        TEXT NOT NULL DEFAULT 'draft'
                 CHECK (stage IN ('draft','slot_creation','booking','closed','completed'))
);

-- which examiners the admin has attached to an exam
CREATE TABLE exam_examiners (
    exam_id     INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    examiner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY (exam_id, examiner_id)
);

CREATE TABLE rubrics (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id     INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    criterion   TEXT NOT NULL,
    max_marks   REAL NOT NULL CHECK (max_marks > 0),
    weight      REAL NOT NULL CHECK (weight > 0),
    description TEXT
);

CREATE TABLE slots (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id     INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    examiner_id INTEGER NOT NULL REFERENCES users(id),
    slot_date   TEXT NOT NULL,
    start_time  TEXT NOT NULL,
    end_time    TEXT NOT NULL,
    capacity    INTEGER NOT NULL CHECK (capacity > 0),
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','cancelled')),
    CHECK (start_time < end_time)
);

CREATE TABLE bookings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES users(id),
    slot_id    INTEGER NOT NULL REFERENCES slots(id),
    exam_id    INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    booked_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status     TEXT NOT NULL DEFAULT 'booked' CHECK (status IN ('booked','cancelled','completed'))
);
-- a student can hold only one live booking per exam; cancelled ones don't count
CREATE UNIQUE INDEX one_live_booking ON bookings(student_id, exam_id)
    WHERE status IN ('booked','completed');

CREATE TABLE evaluations (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id   INTEGER NOT NULL UNIQUE REFERENCES bookings(id) ON DELETE CASCADE,
    total        REAL NOT NULL,
    remarks      TEXT,
    published    INTEGER NOT NULL DEFAULT 0 CHECK (published IN (0,1)),
    evaluated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE scores (
    evaluation_id INTEGER NOT NULL REFERENCES evaluations(id) ON DELETE CASCADE,
    rubric_id     INTEGER NOT NULL REFERENCES rubrics(id) ON DELETE CASCADE,
    marks         REAL NOT NULL CHECK (marks >= 0),
    PRIMARY KEY (evaluation_id, rubric_id)
);
