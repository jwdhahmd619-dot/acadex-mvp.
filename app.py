import os
import random
import smtplib
import sqlite3
from email.message import EmailMessage
import pandas as pd
import streamlit as st
from seed_data import init_db, DB_PATH
from agent import run_acadex_agent
from tools import execute_approved_action

try:
    from seed_data import seed_extra_it_courses
except Exception:
    seed_extra_it_courses = None

st.set_page_config(
    page_title="acadex | منصة الأكاديمية التدريبية للدورات",
    page_icon="🎓",
    layout="wide",
)

# تنسيق واجهة وألوان محسّنة + خانة جانبية زجاجية (Glassmorphism)
st.markdown(
    """
    <style>
        .stApp {
            background: radial-gradient(circle at 85% 10%, #1b3358 0%, #0d1526 52%, #070b14 100%);
            color: #f1f5f9;
        }
        .block-container {
            padding-top: 1.3rem;
            padding-bottom: 2.2rem;
        }
        section[data-testid="stSidebar"] {
            background: rgba(18, 30, 52, 0.58) !important;
            backdrop-filter: blur(16px) saturate(150%);
            -webkit-backdrop-filter: blur(16px) saturate(150%);
            border-right: 1px solid rgba(125, 211, 252, 0.22);
            box-shadow: 4px 0 28px rgba(0, 0, 0, 0.35);
        }
        section[data-testid="stSidebar"] > div:first-child {
            background: transparent !important;
        }
        section[data-testid="stSidebar"] h1,
        section[data-testid="stSidebar"] h2,
        section[data-testid="stSidebar"] h3 {
            color: #7dd3fc !important;
        }
        section[data-testid="stSidebar"] .stAlert {
            background: rgba(14, 165, 233, 0.12);
            border: 1px solid rgba(125, 211, 252, 0.28);
            backdrop-filter: blur(8px);
            border-radius: 12px;
        }
        section[data-testid="stSidebar"] input,
        section[data-testid="stSidebar"] textarea {
            background: rgba(10, 18, 34, 0.55) !important;
            border: 1px solid rgba(148, 163, 184, 0.28) !important;
            border-radius: 10px !important;
            color: #f8fafc !important;
        }
        div[data-testid="stMetric"] {
            background: linear-gradient(145deg, rgba(24, 42, 70, 0.78), rgba(13, 23, 42, 0.85));
            backdrop-filter: blur(10px);
            border: 1px solid rgba(56, 189, 248, 0.28);
            padding: 14px 16px;
            border-radius: 14px;
            box-shadow: 0 6px 18px rgba(0, 0, 0, 0.25);
        }
        div[data-testid="stMetricValue"] {
            color: #38bdf8;
        }
        .stButton > button, .stFormSubmitButton > button {
            background: linear-gradient(135deg, rgba(14, 165, 233, 0.25), rgba(59, 130, 246, 0.22));
            color: #f8fafc;
            border-radius: 10px;
            font-weight: 600;
            border: 1px solid rgba(125, 211, 252, 0.38);
            transition: all 0.2s ease;
        }
        .stButton > button:hover, .stFormSubmitButton > button:hover {
            border-color: #7dd3fc;
            background: linear-gradient(135deg, rgba(14, 165, 233, 0.42), rgba(59, 130, 246, 0.36));
            transform: translateY(-1px);
        }
        div[data-testid="stTabs"] button[data-baseweb="tab"] {
            border-radius: 10px 10px 0 0;
            padding: 8px 16px;
            font-weight: 600;
        }
        div[data-testid="stTabs"] button[aria-selected="true"] {
            color: #38bdf8 !important;
            border-bottom: 2px solid #38bdf8 !important;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


def _table_exists(table_name: str) -> bool:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
    exists = cur.fetchone() is not None
    conn.close()
    return exists


def _ensure_academy_schema_and_data():
    """تهيئة الجداول وإضافة دورات وشُعب IT وقواعد البيانات بأمان."""
    if not os.path.exists(DB_PATH) or not _table_exists("approvals"):
        init_db(reset=True)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    if _table_exists("students"):
        cur.execute("PRAGMA table_info(students)")
        s_cols = {r[1] for r in cur.fetchall()}
        for col_name, col_def in {
            "student_category": "TEXT DEFAULT 'متدرب منتظم'",
            "track_or_major": "TEXT DEFAULT 'تكنولوجيا المعلومات IT'",
            "course_goal": "TEXT DEFAULT 'تطوير المهارات العملية وسوق العمل'",
            "payment_status": "TEXT DEFAULT 'مدفوع / منتظم'",
        }.items():
            if col_name not in s_cols:
                cur.execute(f"ALTER TABLE students ADD COLUMN {col_name} {col_def}")

        defaults = [
            ("STU-101", "متدرب منتظم", "قواعد البيانات والبرمجة", "تأهيل عملي لسوق العمل", "منتظم"),
            ("STU-102", "متدرب جديد", "تطوير الويب والواجهات", "بناء مشاريع عملية", "متابعة مالية"),
            ("STU-103", "مسار مهني", "أمن المعلومات والشبكات", "الاستعداد للشهادات المهنية", "حالة خاصة"),
        ]
        for code, cat, track, goal, pay in defaults:
            cur.execute(
                """
                UPDATE students
                SET student_category = COALESCE(NULLIF(student_category, ''), ?),
                    track_or_major = COALESCE(NULLIF(track_or_major, ''), ?),
                    course_goal = COALESCE(NULLIF(course_goal, ''), ?),
                    payment_status = COALESCE(NULLIF(payment_status, ''), ?)
                WHERE student_code = ?
                """,
                (cat, track, goal, pay, code),
            )

    if _table_exists("courses"):
        cur.execute("PRAGMA table_info(courses)")
        c_cols = {r[1] for r in cur.fetchall()}
        for col_name, col_def in {
            "duration_weeks": "INTEGER DEFAULT 6",
            "track_name": "TEXT DEFAULT 'تكنولوجيا المعلومات IT'",
            "certificate_type": "TEXT DEFAULT 'شهادة إتمام معتمدة'",
        }.items():
            if col_name not in c_cols:
                cur.execute(f"ALTER TABLE courses ADD COLUMN {col_name} {col_def}")

        cur.execute("PRAGMA table_info(courses)")
        c_cols = {r[1] for r in cur.fetchall()}

        new_courses = [
            ("DB201", "قواعد البيانات ونمذجة البيانات SQL", "متوسط", 70.0, 6, "قواعد البيانات والبيانات", "شهادة إتمام معتمدة"),
            ("DB302", "إدارة قواعد البيانات وتحسين الأداء", "متقدم", 85.0, 8, "قواعد البيانات والبيانات", "شهادة إتمام + تطبيق عملي"),
            ("IT201", "أساسيات تكنولوجيا المعلومات (IT Fundamentals)", "مبتدئ", 65.0, 5, "تكنولوجيا المعلومات IT", "شهادة إتمام معتمدة"),
            ("IT205", "إدارة أنظمة التشغيل والخوادم", "متوسط", 80.0, 6, "تكنولوجيا المعلومات IT", "شهادة إتمام معتمدة"),
            ("NET202", "شبكات الحاسوب وبروتوكولات الاتصال", "مبتدئ - متوسط", 75.0, 6, "الشبكات والأمن السيبراني", "شهادة إتمام معتمدة"),
            ("SEC301", "أمن المعلومات والحماية السيبرانية", "متقدم", 90.0, 8, "الشبكات والأمن السيبراني", "شهادة إتمام + مختبر عملي"),
            ("WEB210", "تطوير مواقع وتطبيقات الويب", "مبتدئ - متوسط", 75.0, 7, "البرمجة وتطوير التطبيقات", "شهادة إتمام + مشروع ويب"),
            ("DS230", "تراكيب البيانات والخوارزميات", "متوسط", 75.0, 6, "البرمجة وتطوير التطبيقات", "شهادة إتمام معتمدة"),
        ]

        for code, title, level, fee, weeks, track, cert in new_courses:
            cur.execute("SELECT 1 FROM courses WHERE code = ?", (code,))
            if cur.fetchone() is None:
                cols_ins = ["code", "title"]
                vals_ins = [code, title]
                if "level" in c_cols:
                    cols_ins.append("level")
                    vals_ins.append(level)
                if "fee_jod" in c_cols:
                    cols_ins.append("fee_jod")
                    vals_ins.append(float(fee))
                if "duration_weeks" in c_cols:
                    cols_ins.append("duration_weeks")
                    vals_ins.append(int(weeks))
                if "track_name" in c_cols:
                    cols_ins.append("track_name")
                    vals_ins.append(track)
                if "certificate_type" in c_cols:
                    cols_ins.append("certificate_type")
                    vals_ins.append(cert)
                ph = ", ".join(["?"] * len(cols_ins))
                cur.execute(f"INSERT OR IGNORE INTO courses ({', '.join(cols_ins)}) VALUES ({ph})", tuple(vals_ins))

    if _table_exists("sections"):
        cur.execute("PRAGMA table_info(sections)")
        sec_cols = {r[1] for r in cur.fetchall()}
        for col_name, col_def in {
            "instructor": "TEXT DEFAULT 'م. أحمد الجوده'",
            "training_mode": "TEXT DEFAULT 'حضوري'",
        }.items():
            if col_name not in sec_cols:
                cur.execute(f"ALTER TABLE sections ADD COLUMN {col_name} {col_def}")

        cur.execute("PRAGMA table_info(sections)")
        sec_cols = {r[1] for r in cur.fetchall()}
        existing_sections = {r[0] for r in cur.execute("SELECT section_name FROM sections").fetchall()}

        new_sections = [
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

        for c_code, sec_name, d_time, room, tot, avail, instr, tmode in new_sections:
            if sec_name in existing_sections:
                continue
            try:
                cols_s = []
                vals_s = []
                mapping = {
                    "course_code": c_code,
                    "section_name": sec_name,
                    "days_time": d_time,
                    "room": room,
                    "total_seats": int(tot),
                    "available_seats": int(avail),
                    "instructor": instr,
                    "training_mode": tmode,
                }
                for k, v in mapping.items():
                    if k in sec_cols:
                        cols_s.append(k)
                        vals_s.append(v)
                ph_s = ", ".join(["?"]
