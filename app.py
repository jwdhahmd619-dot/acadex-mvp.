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

st.set_page_config(
    page_title="acadex | منصة العمليات الأكاديمية",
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
        /* تصميم زجاجي للخانة الجانبية */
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


def _seed_it_and_db_courses(cur):
    """إضافة مواد تقنية ومواد تخصص IT وقواعد بيانات مع شُعبها بأمان."""
    extra_courses = [
        ("DB-201", "قواعد البيانات ونمذجة البيانات (SQL)", "متوسط", 70.0),
        ("IT-202", "هياكل البيانات والخوارزميات", "متوسط", 75.0),
        ("SEC-203", "أساسيات أمن المعلومات والشبكات", "متوسط", 80.0),
        ("WEB-204", "تطوير تطبيقات الويب والواجهات الحديثة", "مبتدئ - متوسط", 75.0),
        ("CLD-301", "الحوسبة السحابية وإدارة الخوادم (IT)", "متقدم", 90.0),
        ("AI-205", "مقدمة في الذكاء الاصطناعي وتحليل البيانات", "متوسط", 85.0),
    ]
    for code, title, level, fee in extra_courses:
        cur.execute(
            """
            INSERT OR IGNORE INTO courses (code, title, level, fee_jod)
            VALUES (?, ?, ?, ?)
            """,
            (code, title, level, fee),
        )

    extra_sections = [
        ("DB-201", "شعبة قواعد البيانات A", "أحد وثلاثاء 5:30 مساءً", "مختبر قواعد البيانات 1", 25, 18),
        ("DB-201", "شعبة قواعد البيانات B", "إثنين وأربعاء 7:00 مساءً", "قاعة افتراضية - أونلاين", 30, 22),
        ("IT-202", "شعبة الخوارزميات A", "سبت وثلاثاء 4:00 عصراً", "مختبر الحاسوب 2", 24, 15),
        ("SEC-203", "شعبة أمن الشبكات A", "أحد وخميس 6:30 مساءً", "مختبر الشبكات IT", 20, 12),
        ("WEB-204", "شعبة تطوير الويب A", "إثنين وأربعاء 5:00 مساءً", "مختبر البرمجة 3", 25, 19),
        ("CLD-301", "شعبة الحوسبة السحابية A", "سبت وأربعاء 7:30 مساءً", "مختبر السحابة IT", 18, 10),
        ("AI-205", "شعبة الذكاء الاصطناعي A", "ثلاثاء وخميس 7:00 مساءً", "مختبر الذكاء الاصطناعي", 22, 14),
    ]
    for c_code, sec_name, days_time, room, tot, avail in extra_sections:
        cur.execute(
            """
            SELECT 1 FROM sections WHERE course_code = ? AND section_name = ?
            """,
            (c_code, sec_name),
        )
        if cur.fetchone() is None:
            cur.execute(
                """
                INSERT INTO sections (course_code, section_name, days_time, room, total_seats, available_seats)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (c_code, sec_name, days_time, room, tot, avail),
            )


def _ensure_db_ready():
    if not os.path.exists(DB_PATH) or not _table_exists("approvals"):
        init_db(reset=True)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    if _table_exists("students"):
        cur.execute("PRAGMA table_info(students)")
        cols = {r[1] for r in cur.fetchall()}
        if "student_category" not in cols:
            cur.execute("ALTER TABLE students ADD COLUMN student_category TEXT DEFAULT 'طالب جامعة'")
        if "track_or_major" not in cols:
            cur.execute("ALTER TABLE students ADD COLUMN track_or_major TEXT DEFAULT 'تكنولوجيا المعلومات IT'")
        if "payment_status" not in cols:
            cur.execute("ALTER TABLE students ADD COLUMN payment_status TEXT DEFAULT 'منتظم'")

        defaults = [
            ("STU-101", "طالب جامعة", "بكالوريوس - تكنولوجيا المعلومات (IT)", "منتظم"),
            ("STU-102", "طالب غير جامعي", "مسار قواعد البيانات والبرمجة", "متابعة مالية"),
            ("STU-103", "حالة مختلفة", "مسار أمن المعلومات والشبكات", "حالة خاصة"),
        ]
        for code, cat, major, pay in defaults:
            cur.execute(
                """
                UPDATE students
                SET student_category = COALESCE(NULLIF(student_category, ''), ?),
                    track_or_major = COALESCE(NULLIF(track_or_major, ''), ?),
                    payment_status = COALESCE(NULLIF(payment_status, ''), ?)
                WHERE student_code = ?
                """,
                (cat, major, pay, code),
            )

    if _table_exists("courses") and _table_exists("sections"):
        _seed_it_and_db_courses(cur)

    conn.commit()
    conn.close()


def _approve_and_execute_safe(approval_id: int) -> dict:
    """Backend آمن: يحدث حالة الطلب ويحاول التنفيذ مع إرجاع الحالة في حال الفشل."""
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.cursor()
        cur.execute("SELECT status FROM approvals WHERE approval_id = ?", (approval_id,))
        row = cur.fetchone()
        if not row:
            return {"ok": False, "error": "طلب الموافقة غير موجود."}
        prev_status = row[0]
        cur.execute("UPDATE approvals SET status = 'APPROVED' WHERE approval_id = ?", (approval_id,))
        conn.commit()
    finally:
        conn.close()

    res = execute_approved_action(approval_id)
    if not res.get("ok"):
        conn = sqlite3.connect(DB_PATH)
        try:
            conn.execute("UPDATE approvals SET status = ? WHERE approval_id = ?", (prev_status, approval_id))
            conn.commit()
        finally:
            conn.close()
    return res


def _get_secret_val(key: str, default: str = "") -> str:
    try:
        if key in st.secrets:
            return str(st.secrets[key]).strip()
    except Exception:
        pass
    return os.getenv(key, default).strip()


def _init_users_state():
    admin_user = _get_secret_val("ADMIN_USERNAME", "admin")
    admin_pass = _get_secret_val("ADMIN_PASSCODE", "acadex-admin")
    if "users_db" not in st.session_state:
        st.session_state.users_db = {
            admin_user: {"password": admin_pass, "role": "admin", "email": "admin@acadex.local"},
            "student": {"password": "1234", "role": "student", "email": "student@acadex.local"},
        }


def _send_reset_email(to_email: str, code: str) -> tuple[bool, str]:
    try:
        smtp_cfg = st.secrets.get("smtp", {})
        host = smtp_cfg.get("host")
        port = int(smtp_cfg.get("port", 587))
        sender = smtp_cfg.get("sender")
        password = smtp_cfg.get("password")
        if not (host and sender and password):
            return False, "لم يتم ضبط SMTP في Secrets؛ تم عرض كود التحقق للمعاينة."

        msg = EmailMessage()
        msg["Subject"] = "كود استعادة كلمة المرور - acadex"
        msg["From"] = sender
        msg["To"] = to_email
        msg.set_content(f"رمز التحقق الخاص بك لإعادة تعيين كلمة المرور هو: {code}")

        with smtplib.SMTP(host, port, timeout=10) as server:
            server.starttls()
            server.login(sender, password)
            server.send_message(msg)
        return True, f"تم إرسال كود التحقق إلى {to_email}."
    except Exception:
        return False, "تعذر الإرسال عبر SMTP حالياً؛ تم عرض كود التحقق للمعاينة."


_ensure_db_ready()
_init_users_state()

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "user_role" not in st.session_state:
    st.session_state.user_role = ""
if "username" not in st.session_state:
    st.session_state.username = ""
if "user_email" not in st.session_state:
    st.session_state.user_email = ""
if "auth_mode" not in st.session_state:
    st.session_state.auth_mode = "login"
if "reset_code" not in st.session_state:
    st.session_state.reset_code = ""
if "reset_target_user" not in st.session_state:
    st.session_state.reset_target_user = ""

if "academy_name" not in st.session_state:
    st.session_state.academy_name = "أكاديمية المنارة التقنية (acadex)"
if "academy_policy" not in st.session_state:
    st.session_state.academy_policy = "التثبيت النهائي يتم بعد اعتماد الإدارة، والواجبات والاختبارات لا تُحل نيابة عن الطالب."
if "menu_labels" not in st.session_state:
    st.session_state.menu_labels = {
        "tab1": "💬 الاستقبال والتسجيل الذكي",
        "tab3": "📚 الدورات والشُعب المتاحة",
        "tab2": "👥 ملفات الطلبة (إدارة)",
        "tab4": "✅ الموافقات والإيصالات (إدارة)",
        "tab5": "🛠️ إعدادات القوائم والنظام (إدارة)",
    }

# -------------------- شاشة تسجيل الدخول --------------------
if not st.session_state.authenticated:
    _, center_col, _ = st.columns([1, 1.45, 1])
    with center_col:
        st.title("🎓 acadex — تسجيل الدخول")
        st.caption("منصة إدارة العمليات الأكاديمية الذكية")

        if st.session_state.auth_mode == "login":
            with st.container(border=True):
                with st.form("login_form"):
                    username_input = st.text_input("اسم المستخدم أو البريد الإلكتروني", placeholder="admin أو student")
                    password_input = st.text_input("كلمة المرور", type="password", placeholder="أدخل كلمة المرور")
                    login_btn = st.form_submit_button("تسجيل الدخول", use_container_width=True)

                if login_btn:
                    u_clean = username_input.strip()
                    matched_user = None
                    for uname, udata in st.session_state.users_db.items():
                        if uname == u_clean or udata["email"].lower() == u_clean.lower():
                            matched_user = uname
                            break
                    if matched_user and password_input.strip() == st.session_state.users_db[matched_user]["password"]:
                        st.session_state.authenticated = True
                        st.session_state.username = matched_user
                        st.session_state.user_email = st.session_state.users_db[matched_user]["email"]
                        st.session_state.user_role = st.session_state.users_db[matched_user]["role"]
                        st.rerun()
                    else:
                        st.error("اسم المستخدم أو كلمة المرور غير صحيحة.")

                if st.button("هل نسيت الباسوورد؟", use_container_width=True):
                    st.session_state.auth_mode = "forgot"
                    st.rerun()

            with st.container(border=True):
                st.caption("مزايا الدخول السريع عبر Google و Facebook ضمن الخطة المستقبلية للمنصة (غير مفعّلة في هذه النسخة).")
                c_g, c_f = st.columns(2)
                c_g.button("Google (قريباً)", disabled=True, use_container_width=True)
                c_f.button("Facebook (قريباً)", disabled=True, use_container_width=True)

            st.info(
                "**حسابات التجربة:**\n"
                "- **أدمن (تحكم وتعديل كامل):** `admin` / `acadex-admin`\n"
                "- **طالب (صفحات الطالب فقط):** `student` / `1234`"
            )
        else:
            with st.container(border=True):
                st.subheader("🔑 استعادة كلمة المرور")
                email_for_reset = st.text_input("البريد الإلكتروني المرتبط بالحساب", placeholder="admin@acadex.local")
                if st.button("إرسال كود التحقق إلى الإيميل", use_container_width=True):
                    found_u = None
                    for uname, udata in st.session_state.users_db.items():
                        if udata["email"].lower() == email_for_reset.strip().lower():
                            found_u = uname
                            break
                    if not found_u:
                        st.error("لم يتم العثور على حساب مرتبط بهذا البريد.")
                    else:
                        code = f"{random.randint(100000, 999999)}"
                        st.session_state.reset_code = code
                        st.session_state.reset_target_user = found_u
                        sent, info_msg = _send_reset_email(email_for_reset.strip(), code)
                        if sent:
                            st.success(info_msg)
                        else:
                            st.info(f"{info_msg} | كود التحقق: **{code}**")

                if st.session_state.reset_code:
                    entered_code = st.text_input("كود التحقق (6 أرقام)")
                    new_pass = st.text_input("كلمة المرور الجديدة", type="password")
                    if st.button("تحديث كلمة المرور", use_container_width=True):
                        if entered_code.strip() == st.session_state.reset_code and len(new_pass.strip()) >= 4:
                            st.session_state.users_db[st.session_state.reset_target_user]["password"] = new_pass.strip()
                            st.session_state.reset_code = ""
                            st.session_state.reset_target_user = ""
                            st.session_state.auth_mode = "login"
                            st.success("تم تحديث كلمة المرور بنجاح.")
                            st.rerun()
                        else:
                            st.error("الكود غير صحيح أو كلمة المرور قصيرة.")

                if st.button("⬅️ العودة لتسجيل الدخول", use_container_width=True):
                    st.session_state.auth_mode = "login"
                    st.rerun()
    st.stop()

# -------------------- الجلسة بعد الدخول --------------------
is_admin = st.session_state.user_role == "admin"

with st.sidebar:
    st.markdown(f"**المستخدم:** `{st.session_state.username}`")
    st.markdown(f"**الصلاحية:** {'أدمن (صلاحيات كاملة)' if is_admin else 'طالب (عرض ومحادثة فقط)'}")
    if st.button("🚪 تسجيل الخروج", use_container_width=True):
        st.session_state.authenticated = False
        st.session_state.user_role = ""
        st.session_state.username = ""
        st.session_state.user_email = ""
        st.rerun()

    st.divider()
    st.header("📍 المحافظة والتفضيلات")
    selected_gov =
