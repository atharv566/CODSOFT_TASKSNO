-- Relational schema for the Student Record Management API.
--
--   students 1 ──< enrollments >── 1 courses
--
-- Business rules are enforced twice: in the validation layer (friendly error
-- messages) and here with constraints (last line of defence for data integrity).

CREATE TABLE IF NOT EXISTS students (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    first_name    TEXT NOT NULL,
    last_name     TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,          -- stored lower-case
    date_of_birth TEXT NOT NULL,                 -- ISO date, YYYY-MM-DD
    phone         TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS courses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT NOT NULL UNIQUE,            -- e.g. CS101, stored upper-case
    title       TEXT NOT NULL,
    description TEXT,
    credits     INTEGER NOT NULL CHECK (credits BETWEEN 1 AND 10),
    capacity    INTEGER NOT NULL CHECK (capacity BETWEEN 1 AND 1000),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS enrollments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id  INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    course_id   INTEGER NOT NULL REFERENCES courses(id)  ON DELETE CASCADE,
    status      TEXT NOT NULL DEFAULT 'enrolled'
                CHECK (status IN ('enrolled', 'completed', 'dropped')),
    grade       REAL CHECK (grade IS NULL OR grade BETWEEN 0 AND 100),
    enrolled_at TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    UNIQUE (student_id, course_id)               -- a student enrolls once per course
);

CREATE INDEX IF NOT EXISTS idx_students_last_name   ON students(last_name);
CREATE INDEX IF NOT EXISTS idx_enrollments_course   ON enrollments(course_id);
CREATE INDEX IF NOT EXISTS idx_enrollments_status   ON enrollments(status);
