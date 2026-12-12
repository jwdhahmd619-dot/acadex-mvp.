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
    seed_extra_it_courses(DB_PATH)
    print(f"Database initialized successfully at {DB_PATH}")


def seed_extra_it_courses(db_path: str = DB_PATH) -> None:
    """إضافة دورات وشُعب إضافية في قواعد البيانات وتكنولوجيا المعلومات بشكل آمن ومتكرر."""
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("PRAGMA table_info(courses)")
    c_cols = {row[1] for row in cur.fetchall()}
    for col, col_type in {
        "duration_weeks": "INTEGER DEFAULT 6",
        "track_name": "TEXT DEFAULT 'تكنولوجيا المعلومات IT'",
        "certificate_type": "TEXT DEFAULT 'شهادة إتمام معتمدة'",
    }.items():
        if col not in c_cols:
            cur.execute(f"ALTER TABLE courses ADD COLUMN {col} {col_type}")

    cur.execute("PRAGMA table_info(sections)")
    s_cols = {row[1] for row in cur.fetchall()}
    for col, col_type in {
        "instructor": "TEXT DEFAULT 'م. أحمد الجوده'",
        "training_mode": "TEXT DEFAULT 'حضوري'",
    }.items():
        if col not in s_cols:
            cur.execute(f"ALTER TABLE sections ADD COLUMN {col} {col_type}")

    extra_courses = [
        ("DB201", "قواعد البيانات ونمذجة البيانات SQL", "متوسط", 70.0, 6, "قواعد البيانات والبيانات", "شهادة إتمام معتمدة"),
        ("DB302", "إدارة قواعد البيانات وتحسين الأداء", "متقدم", 85.0, 8, "قواعد البيانات والبيانات", "شهادة إتمام + تطبيق عملي"),
        ("IT201", "أساسيات تكنولوجيا المعلومات (IT Fundamentals)", "مبتدئ", 65.0, 5, "تكنولوجيا المعلومات IT", "شهادة إتمام معتمدة"),
        ("IT205", "إدارة أنظمة التشغيل والخوادم", "متوسط", 80.0, 6, "تكنولوجيا المعلومات IT", "شهادة إتمام معتمدة"),
        ("NET202", "شبكات الحاسوب وبروتوكولات الاتصال", "مبتدئ - متوسط", 75.0, 6, "الشبكات والأمن السيبراني", "شهادة إتمام معتمدة"),
        ("SEC301", "أمن المعلومات والحماية السيبرانية", "متقدم", 90.0, 8, "الشبكات والأمن السيبراني", "شهادة إتمام + مختبر عملي"),
        ("WEB210", "تطوير مواقع وتطبيقات الويب", "مبتدئ - متوسط", 75.0, 7, "البرمجة وتطوير التطبيقات", "شهادة إتمام + مشروع ويب"),
        ("DS230", "تراكيب البيانات والخوارزميات", "متوسط", 75.0, 6, "البرمجة وتطوير التطبيقات", "شهادة إتمام معتمدة"),
    ]

    cur.execute("PRAGMA table_info(courses)")
    c_cols = {row[1] for row in cur.fetchall()}
    for code, title, level, fee, weeks, track, cert in extra_courses:
        cols = ["code", "title"]
        vals = [code, title]
        if "level" in c_cols:
            cols.append("level")
            vals.append(level)
        if "fee_jod" in c_cols:
            cols.append("fee_jod")
            vals.append(float(fee))
        if "duration_weeks" in c_cols:
            cols.append("duration_weeks")
            vals.append(int(weeks))
        if "track_name" in c_cols:
            cols.append("track_name")
            vals.append(track)
        if "certificate_type" in c_cols:
            cols.append("certificate_type")
            vals.append(cert)
        placeholders = ", ".join(["?"] * len(cols))
        cur.execute(
            f"INSERT OR IGNORE INTO courses ({', '.join(cols)}) VALUES ({placeholders})",
            tuple(vals),
        )

    cur.execute("PRAGMA table_info(sections)")
    s_cols = {row[1] for row in cur.fetchall()}
    existing_sections = {row[0] for row in cur.execute("SELECT section_name FROM sections").fetchall()}

    extra_sections = [
        ("DB201", "شعبة قواعد البيانات المسائية A", "أحد وثلاثاء | 17:30 - 19:30", "مختبر قواعد البيانات 1", 30, 24, "م. سامي الخطيب", "حضوري"),
        ("DB201", "شعبة قواعد البيانات أونلاين B", "إثنين وأربعاء | 19:00 - 21:00", "قاعة أونلاين 1", 35, 29, "م. ريم العبدالله", "أونلاين"),
        ("DB302", "شعبة إدارة قواعد البيانات A", "أحد وخميس | 18:00 - 20:00", "مختبر قواعد البيانات 2", 25, 20, "م. طارق المنصور", "حضوري"),
        ("IT201", "شعبة أساسيات IT المسائية A", "سبت وثلاثاء | 16:00 - 18:00", "مختبر IT 1", 30, 25, "م. ليلى الحسن", "حضوري"),
        ("IT205", "شعبة أنظمة التشغيل والخوادم A", "إثنين وأربعاء | 17:00 - 19:00", "مختبر IT 2", 28, 22, "م. حسام الكيلاني", "حضوري"),
        ("NET202", "شعبة شبكات الحاسوب A", "أحد وثلاثاء | 16:00 - 18:00", "مختبر الشبكات", 30, 23, "م. خالد العمري", "حضوري"),
        ("SEC301", "شعبة أمن المعلومات والحماية A", "إثنين وأربعاء | 18:00 - 20:00", "مختبر الأمن السيبراني", 25, 19, "م. خالد العمري", "حضوري"),
        ("WEB210", "شعبة تطوير الويب A", "أحد وثلاثاء | 17:30 - 19:30", "مختبر البرمجة 3", 30, 26, "م. زيد النجار", "حضوري"),
        ("DS230", "شعبة هياكل البيانات والخوارزميات A", "السبت | 11:00 - 14:00", "مختبر البرمجة 1", 28, 22, "م. ليلى الحسن", "مدمج"),
    ]

    for c_code, sec_name, d_time, room, tot, avail, instr, tmode in extra_sections:
        if sec_name in existing_sections:
            continue
        cols = []
        vals = []
        data_map = {
            "course_code": c_code,
            "section_name": sec_name,
            "days_time": d_time,
            "room": room,
            "total_seats": int(tot),
            "available_seats": int(avail),
            "instructor": instr,
            "training_mode": tmode,
        }
        for k, v in data_map.items():
            if k in s_cols:
                cols.append(k)
                vals.append(v)
        if cols:
            placeholders = ", ".join(["?"] * len(cols))
            cur.execute(
                f"INSERT OR IGNORE INTO sections ({', '.join(cols)}) VALUES ({placeholders})",
                tuple(vals),
            )
            existing_sections.add(sec_name)

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db(reset=True)
