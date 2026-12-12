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
    """إضافة كورسات وشُعب ومقاعد إضافية في تخصص IT وقواعد البيانات بأمان."""
    cur.execute("PRAGMA table_info(courses)")
    course_cols_info = cur.fetchall()
    course_cols = {r[1] for r in course_cols_info}

    extra_courses = [
        ("DB-201", "قواعد البيانات ونمذجة البيانات (SQL)", "متوسط", 70.0),
        ("DB-302", "إدارة قواعد البيانات وتحسين الاستعلامات", "متقدم", 85.0),
        ("IT-202", "هياكل البيانات والخوارزميات", "متوسط", 75.0),
        ("IT-205", "معمارية الحاسوب وأنظمة التشغيل", "متوسط", 75.0),
        ("SEC-203", "أساسيات أمن المعلومات والشبكات", "متوسط", 80.0),
        ("WEB-204", "تطوير تطبيقات الويب والواجهات الحديثة", "مبتدئ - متوسط", 75.0),
        ("SE-301", "هندسة البرمجيات وإدارة المشاريع التقنية", "متوسط", 80.0),
        ("CLD-305", "الحوسبة السحابية وإدارة الخوادم (IT)", "متقدم", 90.0),
        ("AI-210", "أساسيات الذكاء الاصطناعي وتحليل البيانات", "متوسط", 85.0),
    ]

    for code, title, level, fee in extra_courses:
        cur.execute("SELECT 1 FROM courses WHERE code = ?", (code,))
        if cur.fetchone() is None:
            cols_to_insert = ["code", "title"]
            vals_to_insert = [code, title]
            if "level" in course_cols:
                cols_to_insert.append("level")
                vals_to_insert.append(level)
            if "fee_jod" in course_cols:
                cols_to_insert.append("fee_jod")
                vals_to_insert.append(float(fee))
            placeholders = ", ".join(["?"] * len(cols_to_insert))
            cur.execute(
                f"INSERT OR IGNORE INTO courses ({', '.join(cols_to_insert)}) VALUES ({placeholders})",
                tuple(vals_to_insert),
            )

    cur.execute("PRAGMA table_info(sections)")
    sec_cols = {r[1] for r in cur.fetchall()}
    existing_names = {
        r[0] for r in cur.execute("SELECT section_name FROM sections").fetchall()
    }

    extra_sections = [
        # قواعد البيانات (شُعب متعددة ومقاعد كبيرة)
        ("DB-201", "DB-201 شعبة قواعد البيانات A (مسائي)", "أحد وثلاثاء 5:30 مساءً", "مختبر DB 1", 35, 30),
        ("DB-201", "DB-201 شعبة قواعد البيانات B (أونلاين)", "إثنين وأربعاء 7:00 مساءً", "قاعة افتراضية 1", 40, 35),
        ("DB-201", "DB-201 شعبة قواعد البيانات C (نهاية الأسبوع)", "السبت 12:00 ظهراً", "مختبر DB 2", 30, 25),
        ("DB-302", "DB-302 شعبة إدارة قواعد البيانات A", "أحد وخميس 6:30 مساءً", "مختبر DB 1", 30, 24),
        ("DB-302", "DB-302 شعبة إدارة قواعد البيانات B", "ثلاثاء وأربعاء 5:00 مساءً", "قاعة افتراضية 2", 30, 26),

        # مواد تخصص IT والبرمجة والشبكات
        ("IT-202", "IT-202 شعبة الخوارزميات A", "سبت وثلاثاء 4:00 عصراً", "مختبر IT 1", 35, 28),
        ("IT-202", "IT-202 شعبة الخوارزميات B", "أحد وثلاثاء 7:30 مساءً", "مختبر IT 2", 30, 25),
        ("IT-205", "IT-205 شعبة أنظمة التشغيل A", "إثنين وأربعاء 4:30 عصراً", "مختبر IT 1", 32, 27),
        ("IT-205", "IT-205 شعبة أنظمة التشغيل B", "السبت 2:30 ظهراً", "قاعة افتراضية 1", 35, 30),
        ("SEC-203", "SEC-203 شعبة أمن الشبكات A", "أحد وخميس 6:00 مساءً", "مختبر الشبكات IT", 30, 22),
        ("SEC-203", "SEC-203 شعبة أمن الشبكات B", "إثنين وأربعاء 6:30 مساءً", "مختبر الشبكات IT", 30, 24),
        ("WEB-204", "WEB-204 شعبة تطوير الويب A", "أحد وثلاثاء 4:30 عصراً", "مختبر البرمجة 3", 35, 29),
        ("WEB-204", "WEB-204 شعبة تطوير الويب B", "ثلاثاء وخميس 7:00 مساءً", "قاعة افتراضية 2", 35, 31),
        ("SE-301", "SE-301 شعبة هندسة البرمجيات A", "إثنين وأربعاء 5:30 مساءً", "مختبر IT 2", 30, 25),
        ("CLD-305", "CLD-305 شعبة الحوسبة السحابية A", "سبت وأربعاء 7:30 مساءً", "مختبر السحابة IT", 28, 20),
        ("AI-210", "AI-210 شعبة الذكاء الاصطناعي A", "ثلاثاء وخميس 6:30 مساءً", "مختبر الذكاء الاصطناعي", 32, 26),
    ]

    for c_code, sec_name, days_time, room, tot, avail in extra_sections:
        if sec_name in existing_names:
            continue
        try:
            cols_s = []
            vals_s = []
            if "course_code" in sec_cols:
                cols_s.append("course_code")
                vals_s.append(c_code)
            if "section_name" in sec_cols:
                cols_s.append("section_name")
                vals_s.append(sec_name)
            if "days_time" in sec_cols:
                cols_s.append("days_time")
                vals_s.append(days_time)
            if "room" in sec_cols:
                cols_s.append("room")
                vals_s.append(room)
            if "total_seats" in sec_cols:
                cols_s.append("total_seats")
                vals_s.append(int(tot))
            if "available_seats" in sec_cols:
                cols_s.append("available_seats")
                vals_s.append(int(avail))

            if cols_s:
                placeholders_s = ", ".join(["?"] * len(cols_s))
                cur.execute(
                    f"INSERT OR IGNORE INTO sections ({', '.join(cols_s)}) VALUES ({placeholders_s})",
                    tuple(vals_s),
                )
                existing_names.add(sec_name)
        except sqlite3.IntegrityError:
            continue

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
    selected_gov = st.radio(
        "اختر المحافظة / الفرع:",
        ["عمّان", "إربد", "الزرقاء", "العقبة", "الكرك", "أونلاين (عن بُعد)"],
        index=0,
    )
    study_mode = st.radio("نظام الدوام:", ["مسائي", "صباحي", "نهاية الأسبوع"], horizontal=True)
    need_certificate = st.checkbox("شهادة معتمدة", value=True)
    need_installment = st.checkbox("تقسيط الرسوم", value=False)
    has_laptop = st.checkbox("لدي جهاز لابتوب", value=True)

    if is_admin:
        st.divider()
        st.header("⚙️ تحكم الأدمن السريع")
        st.session_state.academy_name = st.text_input("اسم الأكاديمية", value=st.session_state.academy_name)
        if st.button("🔄 إعادة ضبط قاعدة البيانات", use_container_width=True):
            init_db(reset=True)
            _ensure_db_ready()
            st.session_state.messages = []
            st.success("تمت إعادة ضبط قاعدة البيانات وإضافة مواد IT وقواعد البيانات.")
            st.rerun()

    st.info(
        "أكواد الطلبة للتجربة:\n"
        "- `STU-101` (طالب جامعة)\n"
        "- `STU-102` (طالب غير جامعي)\n"
        "- `STU-103` (حالة مختلفة)"
    )

conn = sqlite3.connect(DB_PATH)
students_df = pd.read_sql_query("SELECT * FROM students", conn)
sections_df = pd.read_sql_query(
    """
    SELECT s.section_id, s.course_code, c.title, c.level, c.fee_jod,
           s.section_name, s.days_time, s.room, s.total_seats, s.available_seats
    FROM sections s
    JOIN courses c ON s.course_code = c.code
    """,
    conn,
)
approvals_df = pd.read_sql_query("SELECT * FROM approvals ORDER BY approval_id DESC", conn)
enrollments_df = pd.read_sql_query("SELECT * FROM enrollments ORDER BY enrollment_id DESC", conn)
conn.close()

st.title(f"🎓 {st.session_state.academy_name}")
st.caption(f"الفرع: {selected_gov} ({study_mode})")

if is_admin:
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("إجمالي الطلبة", len(students_df))
    m2.metric("المقاعد المتاحة", int(sections_df["available_seats"].sum()) if not sections_df.empty else 0)
    m3.metric("طلبات بانتظار الاعتماد", int((approvals_df["status"] == "PENDING").sum()) if not approvals_df.empty else 0)
    m4.metric("التسجيلات المعتمدة", len(enrollments_df))
else:
    s1, s2 = st.columns(2)
    s1.metric("الدورات والشُعب المتاحة", len(sections_df))
    s2.metric("المقاعد المتاحة للتسجيل", int(sections_df["available_seats"].sum()) if not sections_df.empty else 0)

labels = st.session_state.menu_labels

# الطالب يرى صفحاته فقط؛ الأدمن يرى صفحات الطالب + صفحات الإدارة
if is_admin:
    tab_chat, tab_courses, tab_students, tab_approvals, tab_settings = st.tabs([
        labels["tab1"],
        labels["tab3"],
        labels["tab2"],
        labels["tab4"],
        labels["tab5"],
    ])
else:
    tab_chat, tab_courses = st.tabs([
        labels["tab1"],
        labels["tab3"],
    ])
    tab_students = None
    tab_approvals = None
    tab_settings = None

# 1. الاستقبال والتسجيل الذكي
with tab_chat:
    st.subheader("مساعد الأكاديمية الذكي")
    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": f"أهلاً بك في **{st.session_state.academy_name}** (فرع {selected_gov}). كيف بقدر أساعدك اليوم؟",
                "logs": [],
            }
        ]

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if is_admin and msg.get("logs"):
                with st.expander("🔍 سجل الأدوات (Tool Calls)", expanded=False):
                    for log in msg["logs"]:
                        st.json(log)

    prompt = st.chat_input("اكتب رسالتك هنا... (مثال: شو دورات قواعد البيانات والـ IT المتاحة أو بدي أسجل أنا STU-101)")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt, "logs": []})
        with st.chat_message("user"):
            st.markdown(prompt)

        extra_prefs = []
        if need_certificate:
            extra_prefs.append("شهادة معتمدة")
        if need_installment:
            extra_prefs.append("تقسيط الرسوم")
        if has_laptop:
            extra_prefs.append("لابتوب متوفر")
        prefs_text = "، ".join(extra_prefs) if extra_prefs else "لا يوجد"

        with st.chat_message("assistant"):
            with st.spinner("جاري المعالجة..."):
                history_clean = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages[:-1]]
                context_prefix = (
                    f"[الأكاديمية: {st.session_state.academy_name} | المحافظة: {selected_gov} | "
                    f"الدوام: {study_mode} | خيارات: {prefs_text} | السياسة: {st.session_state.academy_policy}]\n"
                )
                try:
                    result = run_acadex_agent(context_prefix + prompt, history_clean)
                    reply_text = result.get("reply", "")
                    logs = result.get("tool_logs", [])
                except Exception:
                    reply_text = "تعذر إتمام الطلب حالياً. يرجى المحاولة مرة أخرى."
                    logs = []

                st.markdown(reply_text)
                if is_admin and logs:
                    with st.expander("🔍 سجل الأدوات (Tool Calls)", expanded=False):
                        for log in logs:
                            st.json(log)

        st.session_state.messages.append({"role": "assistant", "content": reply_text, "logs": logs})

# 2. الدورات والشُعب + رسم بياني للمقاعد
with tab_courses:
    st.subheader("الدورات والشُعب المتاحة (تشمل IT وقواعد البيانات)")
    if not sections_df.empty:
        st.markdown("#### 📊 توزيع المقاعد المتاحة حسب الشُعب")
        chart_df = sections_df.set_index("section_name")[["available_seats", "total_seats"]]
        st.bar_chart(chart_df, height=260)

    st.dataframe(sections_df, use_container_width=True, hide_index=True)

    if is_admin:
        st.divider()
        st.markdown("### ➕ إضافة دورة وشعبة جديدة")
        with st.form("add_course_section_form"):
            c1, c2, c3 = st.columns(3)
            c_code = c1.text_input("رمز المساق (مثال: DB-302)")
            c_title = c2.text_input("اسم الدورة (مثال: إدارة قواعد البيانات المتقدمة)")
            c_fee = c3.number_input("الرسوم (دينار)", min_value=0.0, value=75.0, step=5.0)

            s1, s2, s3, s4 = st.columns(4)
            s_name = s1.text_input("اسم الشعبة", value="شعبة A")
            s_time = s2.text_input("الموعد", value="أحد وثلاثاء 6:00 مساءً")
            s_room = s3.text_input("القاعة / المنصة", value="مختبر IT 1")
            s_seats = s4.number_input("عدد المقاعد", min_value=1, value=20, step=1)

            if st.form_submit_button("إضافة الدورة والشعبة"):
                if c_code.strip() and c_title.strip():
                    c = sqlite3.connect(DB_PATH)
                    try:
                        c.execute(
                            "INSERT OR REPLACE INTO courses (code, title, level, fee_jod) VALUES (?, ?, ?, ?)",
                            (c_code.strip().upper(), c_title.strip(), "متوسط", float(c_fee)),
                        )
                        c.execute(
                            """
                            INSERT INTO sections (course_code, section_name, days_time, room, total_seats, available_seats)
                            VALUES (?, ?, ?, ?, ?, ?)
                            """,
                            (c_code.strip().upper(), s_name.strip(), s_time.strip(), s_room.strip(), int(s_seats), int(s_seats)),
                        )
                        c.commit()
                        st.success("تمت إضافة الدورة والشعبة.")
                        st.rerun()
                    finally:
                        c.close()
                else:
                    st.error("أدخل رمز المساق واسم الدورة.")

# 3. صفحات الأدمن فقط
if is_admin and tab_students is not None:
    with tab_students:
        st.subheader("ملفات الطلبة وحالاتهم")
        st.dataframe(students_df, use_container_width=True, hide_index=True)

        if not students_df.empty:
            st.divider()
            st.markdown("### ✏️ تعديل بيانات طالب")
            selected_stu = st.selectbox("اختر الطالب", students_df["student_code"].tolist())
            stu_row = students_df[students_df["student_code"] == selected_stu].iloc[0]

            with st.form("edit_student_form"):
                c1, c2, c3 = st.columns(3)
                cats = ["طالب جامعة", "طالب غير جامعي", "حالة مختلفة"]
                cur_cat = stu_row.get("student_category")
                new_cat = c1.selectbox("الفئة", cats, index=cats.index(cur_cat) if cur_cat in cats else 0)
                new_major = c2.text_input("التخصص / المسار", value=str(stu_row.get("track_or_major", "")))
                new_pay = c3.text_input("الحالة المالية / الالتزام", value=str(stu_row.get("payment_status", "")))
                new_att = st.number_input("نسبة الالتزام (%)", min_value=0.0, max_value=100.0, value=float(stu_row.get("attendance_rate", 90.0)))

                if st.form_submit_button("حفظ تعديلات الطالب"):
                    c = sqlite3.connect(DB_PATH)
                    try:
                        c.execute(
                            """
                            UPDATE students
                            SET student_category = ?, track_or_major = ?, payment_status = ?, attendance_rate = ?
                            WHERE student_code = ?
                            """,
                            (new_cat, new_major, new_pay, new_att, selected_stu),
                        )
                        c.commit()
                        st.success("تم تحديث بيانات الطالب.")
                        st.rerun()
                    finally:
                        c.close()

if is_admin and tab_approvals is not None:
    with tab_approvals:
        st.subheader("طلبات الموافقة البشرية والإيصالات")
        if approvals_df.empty:
            st.info("لا توجد طلبات حالياً.")
        else:
            for _, row in approvals_df.iterrows():
                with st.container(border=True):
                    c1, c2 = st.columns([3, 1])
                    with c1:
                        st.markdown(f"**طلب #{row['approval_id']}** | الطالب: `{row['student_code']}` | الحالة: **{row['status']}**")
                        st.write(row["summary_ar"])
                        st.caption(f"الرسوم: {row['proposed_fee_jod']} دينار | الشعبة: {row['section_id']}")
                    with c2:
                        if row["status"] == "PENDING":
                            if st.button(f"✅ اعتماد #{row['approval_id']}", key=f"app_{row['approval_id']}", use_container_width=True):
                                exec_res = _approve_and_execute_safe(int(row["approval_id"]))
                                if exec_res.get("ok"):
                                    st.success(f"تم الاعتماد وتوليد الإيصال: {exec_res['receipt_pdf']}")
                                    st.rerun()
                                else:
                                    st.error(exec_res.get("error", "تعذر التنفيذ."))
                            if st.button(f"❌ رفض #{row['approval_id']}", key=f"rej_{row['approval_id']}", use_container_width=True):
                                c = sqlite3.connect(DB_PATH)
                                try:
                                    c.execute("UPDATE approvals SET status = 'REJECTED' WHERE approval_id = ?", (int(row["approval_id"]),))
                                    c.commit()
                                    st.warning("تم رفض الطلب.")
                                    st.rerun()
                                finally:
                                    c.close()

        st.divider()
        st.subheader("سجل التسجيلات والإيصالات (PDF)")
        st.dataframe(enrollments_df, use_container_width=True, hide_index=True)
        if not enrollments_df.empty:
            for _, erow in enrollments_df.iterrows():
                pdf_file = erow.get("receipt_path")
                if pdf_file and os.path.exists(pdf_file):
                    with open(pdf_file, "rb") as f:
                        st.download_button(
                            label=f"📄 تحميل إيصال {erow['student_code']} (PDF)",
                            data=f,
                            file_name=os.path.basename(pdf_file),
                            mime="application/pdf",
                            key=f"dl_{erow['enrollment_id']}",
                        )

if is_admin and tab_settings is not None:
    with tab_settings:
        st.subheader("تعديل أسماء القوائم وسياسة الأكاديمية")
        with st.form("menu_settings_form"):
            st.session_state.academy_policy = st.text_area(
                "سياسة الأكاديمية للوكيل الذكي",
                value=st.session_state.academy_policy,
                height=90,
            )
            t1 = st.text_input("اسم تبويب المحادثة", value=st.session_state.menu_labels["tab1"])
            t3 = st.text_input("اسم تبويب الدورات", value=st.session_state.menu_labels["tab3"])
            t2 = st.text_input("اسم تبويب ملفات الطلبة (إدارة)", value=st.session_state.menu_labels["tab2"])
            t4 = st.text_input("اسم تبويب الموافقات (إدارة)", value=st.session_state.menu_labels["tab4"])
            t5 = st.text_input("اسم تبويب الإعدادات (إدارة)", value=st.session_state.menu_labels["tab5"])

            if st.form_submit_button("حفظ إعدادات القوائم والسياسة"):
                st.session_state.menu_labels = {"tab1": t1, "tab3": t3, "tab2": t2, "tab4": t4, "tab5": t5}
                st.success("تم تحديث القوائم والسياسة.")
                st.rerun()
