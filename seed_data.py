import os
import sqlite3

DB_PATH = "acadex.db"


def init_db(reset: bool = False):
    if reset and os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS courses (
        course_id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,
        title TEXT NOT NULL,
        level TEXT NOT NULL,
        fee_jod REAL NOT NULL
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS sections (
        section_id INTEGER PRIMARY KEY AUTOINCREMENT,
        course_code TEXT NOT NULL,
        section_name TEXT NOT NULL,
        days_time TEXT NOT NULL,
        room TEXT NOT NULL,
        instructor_role TEXT NOT NULL,
        total_seats INTEGER NOT NULL,
        available_seats INTEGER NOT NULL,
        FOREIGN KEY (course_code) REFERENCES courses(code)
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS students (
        student_id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_code TEXT UNIQUE NOT NULL,
        display_label TEXT NOT NULL,
        academic_track TEXT NOT NULL,
        attendance_rate REAL NOT NULL,
        completed_assignments INTEGER NOT NULL,
        total_assignments INTEGER NOT NULL,
        enrolled_section_id INTEGER
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS approvals (
        approval_id INTEGER PRIMARY KEY AUTOINCREMENT,
        request_type TEXT NOT NULL,
        student_code TEXT NOT NULL,
        section_id INTEGER,
        proposed_fee_jod REAL NOT NULL,
        summary_ar TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'PENDING',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS enrollments (
        enrollment_id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_code TEXT NOT NULL,
        section_id INTEGER NOT NULL,
        fee_jod REAL NOT NULL,
        receipt_path TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    courses_data = [
        ("CS101", "أساسيات البرمجة بلغة Python", "مبتدئ", 65.0),
        ("AI202", "مقدمة في الذكاء الاصطناعي والوكلاء", "متوسط", 85.0),
        ("ENG105", "المحادثة الأكاديمية والكتابة التقنية", "مبتدئ", 50.0),
    ]
    cur.executemany(
        "INSERT OR IGNORE INTO courses (code, title, level, fee_jod) VALUES (?, ?, ?, ?)",
        courses_data,
    )

    sections_data = [
        ("CS101", "شعبة بايثون المسائية A", "أحد وثلاثاء وخميس | 17:30 - 19:00", "قاعة 2", "محاضر برمجة", 15, 4),
        ("CS101", "شعبة بايثون الصباحية B", "سبت واثنين وأربعاء | 10:00 - 11:30", "قاعة 1", "محاضر برمجة", 15, 0),
        ("AI202", "شعبة الوكلاء الذكية المسائية", "أحد وثلاثاء | 18:00 - 20:00", "مختبر 3", "محاضر ذكاء اصطناعي", 12, 3),
        ("ENG105", "شعبة اللغة المسائية", "اثنين وأربعاء | 17:00 - 18:30", "قاعة 4", "محاضر لغة", 20, 6),
    ]

    cur.execute("SELECT COUNT(*) FROM sections")
    if cur.fetchone()[0] == 0:
        cur.executemany(
            """
            INSERT INTO sections
            (course_code, section_name, days_time, room, instructor_role, total_seats, available_seats)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            sections_data,
        )

    students_data = [
        ("STU-101", "متدرب افتراضي 101", "علوم الحاسوب", 92.0, 5, 5, None),
        ("STU-102", "متدرب افتراضي 102", "هندسة البرمجيات", 64.0, 2, 5, 3),
        ("STU-103", "متدرب افتراضي 103", "نظم المعلومات", 88.0, 4, 5, None),
        ("STU-104", "متدرب افتراضي 104", "هندسة الحاسوب", 55.0, 1, 5, 1),
    ]
    cur.executemany(
        """
        INSERT OR IGNORE INTO students
        (student_code, display_label, academic_track, attendance_rate, completed_assignments, total_assignments, enrolled_section_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        students_data,
    )

    conn.commit()
    conn.close()
    print(f"Database initialized successfully at {DB_PATH}")


if __name__ == "__main__":
    init_db(reset=True)