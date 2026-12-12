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
    """تهيئة قاعدة البيانات وإضافة دورات وشُعب تدريبية إضافية في IT وقواعد البيانات."""
    if not os.path.exists(DB_PATH) or not _table_exists("approvals"):
        init_db(reset=True)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # 1. أعمدة إضافية لملف المتدرب/الطالب في الأكاديمية
    if _table_exists("students"):
        cur.execute("PRAGMA table_info(students)")
        s_cols = {r[1] for r in cur.fetchall()}
        student_extra_cols = {
            "student_category": "TEXT DEFAULT 'متدرب منتظم'",
            "track_or_major": "TEXT DEFAULT 'تكنولوجيا المعلومات IT'",
            "course_goal": "TEXT DEFAULT 'تطوير المهارات العملية وسوق العمل'",
            "payment_status": "TEXT DEFAULT 'مدفوع / منتظم'",
        }
        for col_name, col_def in student_extra_cols.items():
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
                SET student_category = ?, track_or_major = ?, course_goal = ?, payment_status = ?
                WHERE student_code = ?
                """,
                (cat, track, goal, pay, code),
            )

    # 2. أعمدة إضافية للدورات التدريبية (مدة الدورة، المسار، الشهادة)
    if _table_exists("courses"):
        cur.execute("PRAGMA table_info(courses)")
        c_cols = {r[1] for r in cur.fetchall()}
        course_extra_cols = {
            "duration_weeks": "INTEGER DEFAULT 6",
            "track_name": "TEXT DEFAULT 'تكنولوجيا المعلومات IT'",
            "certificate_type": "TEXT DEFAULT 'شهادة إتمام معتمدة'",
        }
        for col_name, col_def in course_extra_cols.items():
            if col_name not in c_cols:
                cur.execute(f"ALTER TABLE courses ADD COLUMN {col_name} {col_def}")

        cur.execute("UPDATE courses SET duration_weeks = 6, track_name = 'البرمجة وتطوير التطبيقات', certificate_type = 'شهادة إتمام معتمدة' WHERE code = 'CS101'")
        cur.execute("UPDATE courses SET duration_weeks = 8, track_name = 'الذكاء الاصطناعي والبيانات', certificate_type = 'شهادة إتمام + مشروع تطبيقي' WHERE code = 'AI202'")
        cur.execute("UPDATE courses SET duration_weeks = 4, track_name = 'المهارات المهنية والتواصل', certificate_type = 'شهادة حضور ومهارة' WHERE code = 'ENG105'")

        academy_courses = [
            ("DB-201", "دورة قواعد البيانات العملية و SQL", "متوسط", 70.0, 6, "قواعد البيانات والبيانات", "شهادة إتمام معتمدة"),
            ("DB-302", "دورة إدارة قواعد البيانات وتحسين الأداء", "متقدم", 85.0, 8, "قواعد البيانات والبيانات", "شهادة إتمام + تطبيق عملي"),
            ("IT-202", "دورة هياكل البيانات والخوارزميات العملية", "متوسط", 75.0, 6, "تكنولوجيا المعلومات IT", "شهادة إتمام معتمدة"),
            ("IT-205", "دورة إدارة أنظمة التشغيل والخوادم", "متوسط", 75.0, 6, "تكنولوجيا المعلومات IT", "شهادة إتمام معتمدة"),
            ("NET-202", "دورة شبكات الحاسوب وبروتوكولات الاتصال", "مبتدئ - متوسط", 70.0, 5, "الشبكات والأمن السيبراني", "شهادة إتمام معتمدة"),
            ("SEC-301", "دورة أساسيات أمن المعلومات والحماية", "متقدم", 90.0, 8, "الشبكات والأمن السيبراني", "شهادة إتمام + مختبر عملي"),
            ("WEB-210", "دورة تطوير مواقع وتطبيقات الويب", "مبتدئ - متوسط", 75.0, 7, "البرمجة وتطوير التطبيقات", "شهادة إتمام + مشروع ويب"),
            ("MOB-220", "دورة برمجة تطبيقات الهواتف الذكية", "متوسط", 80.0, 7, "البرمجة وتطوير التطبيقات", "شهادة إتمام + تطبيق جاهز"),
            ("CLD-310", "دورة الحوسبة السحابية والنشر السحابي", "متقدم", 90.0, 6, "تكنولوجيا المعلومات IT", "شهادة إتمام معتمدة"),
            ("BI-240", "دورة تحليل البيانات وبناء لوحات المتابعة", "متوسط", 80.0, 6, "قواعد البيانات والبيانات", "شهادة إتمام معتمدة"),
        ]

        cur.execute("PRAGMA table_info(courses)")
        c_cols_updated = {r[1] for r in cur.fetchall()}
        for code, title, level, fee, weeks, track, cert in academy_courses:
            cur.execute("SELECT 1 FROM courses WHERE code = ?", (code,))
            if cur.fetchone() is None:
                cols_ins = ["code", "title"]
                vals_ins = [code, title]
                if "level" in c_cols_updated:
                    cols_ins.append("level")
                    vals_ins.append(level)
                if "fee_jod" in c_cols_updated:
                    cols_ins.append("fee_jod")
                    vals_ins.append(float(fee))
                if "duration_weeks" in c_cols_updated:
                    cols_ins.append("duration_weeks")
                    vals_ins.append(int(weeks))
                if "track_name" in c_cols_updated:
                    cols_ins.append("track_name")
                    vals_ins.append(track)
                if "certificate_type" in c_cols_updated:
                    cols_ins.append("certificate_type")
                    vals_ins.append(cert)
                ph = ", ".join(["?"] * len(cols_ins))
                cur.execute(f"INSERT OR IGNORE INTO courses ({', '.join(cols_ins)}) VALUES ({ph})", tuple(vals_ins))

    # 3. أعمدة إضافية للشُعب التدريبية (المدرب ونمط التدريب) + شُعب ومقاعد وفيرة
    if _table_exists("sections"):
        cur.execute("PRAGMA table_info(sections)")
        sec_cols = {r[1] for r in cur.fetchall()}
        section_extra_cols = {
            "instructor": "TEXT DEFAULT 'م. أحمد الجوده'",
            "training_mode": "TEXT DEFAULT 'حضوري (في الأكاديمية)'",
        }
        for col_name, col_def in section_extra_cols.items():
            if col_name not in sec_cols:
                cur.execute(f"ALTER TABLE sections ADD COLUMN {col_name} {col_def}")

        cur.execute("PRAGMA table_info(sections)")
        sec_cols_updated = {r[1] for r in cur.fetchall()}
        existing_sections = {r[0] for r in cur.execute("SELECT section_name FROM sections").fetchall()}

        academy_sections = [
            ("DB-201", "شعبة قواعد البيانات المسائية A", "أحد وثلاثاء | 17:30 - 19:30", "مختبر قواعد البيانات 1", 35, 28, "م. سامي الخطيب", "حضوري"),
            ("DB-201", "شعبة قواعد البيانات أونلاين B", "إثنين وأربعاء | 19:00 - 21:00", "قاعة تدريب أونلاين 1", 40, 34, "م. ريم العبدالله", "أونلاين"),
            ("DB-201", "شعبة قواعد البيانات نهاية الأسبوع C", "السبت | 11:00 - 14:00", "مختبر قواعد البيانات 2", 30, 24, "م. سامي الخطيب", "مدمج"),
            ("DB-302", "شعبة إدارة قواعد البيانات A", "أحد وخميس | 18:00 - 20:00", "مختبر قواعد البيانات 2", 28, 22, "م. طارق المنصور", "حضوري"),
            ("IT-202", "شعبة الخوارزميات وهياكل البيانات A", "سبت وثلاثاء | 16:30 - 18:30", "مختبر IT 1", 32, 25, "م. ليلى الحسن", "حضوري"),
            ("IT-202", "شعبة الخوارزميات أونلاين B", "أحد وثلاثاء | 20:00 - 22:00", "قاعة تدريب أونلاين 2", 35, 29, "م. ليلى الحسن", "أونلاين"),
            ("IT-205", "شعبة أنظمة التشغيل والخوادم A", "إثنين وأربعاء | 17:00 - 19:00", "مختبر IT 2", 30, 24, "م. حسام الكيلاني", "حضوري"),
            ("NET-202", "شعبة شبكات الحاسوب A", "أحد وثلاثاء | 16:00 - 18:00", "مختبر الشبكات", 30, 23, "م. خالد العمري", "حضوري"),
            ("SEC-301", "شعبة أمن المعلومات والحماية A", "إثنين وأربعاء | 18:00 - 20:00", "مختبر الأمن السيبراني", 28, 20, "م. خالد العمري", "حضوري"),
            ("SEC-301", "شعبة أمن المعلومات مدمج B", "السبت | 14:00 - 17:00", "قاعة أونلاين + مختبر", 32, 26, "م. سارة حداد", "مدمج"),
            ("WEB-210", "شعبة تطوير الويب A", "أحد وثلاثاء | 17:30 - 19:30", "مختبر البرمجة 3", 35, 29, "م. زيد النجار", "حضوري"),
            ("WEB-210", "شعبة تطوير الويب أونلاين B", "إثنين وأربعاء | 19:30 - 21:30", "قاعة تدريب أونلاين 1", 40, 33, "م. زيد النجار", "أونلاين"),
            ("MOB-220", "شعبة تطبيقات الهواتف الذكية A", "السبت | 10:30 - 13:30", "مختبر الموبايل", 30, 25, "م. حمزة أبو عيشة", "حضوري"),
            ("CLD-310", "شعبة الحوسبة السحابية A", "ثلاثاء وخميس | 18:30 - 20:30", "مختبر السحابة IT", 28, 21, "م. بلال الشامي", "مدمج"),
            ("BI-240", "شعبة تحليل البيانات وبناء التقارير A", "إثنين وأربعاء | 16:30 - 18:30", "مختبر البيانات", 30, 24, "م. رانيا الدباس", "حضوري"),
        ]

        for c_code, sec_name, d_time, room, tot, avail, instr, tmode in academy_sections:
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
                    if k in sec_cols_updated:
                        cols_s.append(k)
                        vals_s.append(v)
                ph_s = ", ".join(["?"] * len(cols_s))
                cur.execute(
                    f"INSERT OR IGNORE INTO sections ({', '.join(cols_s)}) VALUES ({ph_s})",
                    tuple(vals_s),
                )
                existing_sections.add(sec_name)
            except sqlite3.IntegrityError:
                continue

    conn.commit()
    conn.close()


def _approve_and_execute_safe(approval_id: int) -> dict:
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


_ensure_academy_schema_and_data()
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
    st.session_state.academy_name = "أكاديمية المنارة للتدريب والدورات — acadex"
if "academy_policy" not in st.session_state:
    st.session_state.academy_policy = "التثبيت النهائي في الدورة يتم بعد اعتماد إدارة الأكاديمية، والواجبات والاختبارات لا تُحل نيابة عن المتدرب."
if "menu_labels" not in st.session_state:
    st.session_state.menu_labels = {
        "tab1": "💬 الاستقبال والتسجيل الذكي",
        "tab3": "📚 الدورات والشُعب التدريبية",
        "tab_plan": "📋 دوراتي وحالة الطلبات",
        "tab2": "👥 ملفات المتدربين (إدارة)",
        "tab4": "✅ الموافقات والإيصالات (إدارة)",
        "tab5": "🛠️ إعدادات القوائم والأكاديمية (إدارة)",
    }

# -------------------- شاشة تسجيل الدخول --------------------
if not st.session_state.authenticated:
    _, center_col, _ = st.columns([1, 1.45, 1])
    with center_col:
        st.title("🎓 acadex — منصة الأكاديمية التدريبية")
        st.caption("إدارة الدورات والشُعب والتسجيل الذكي")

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
                        st.error("بيانات الدخول غير صحيحة.")

                if st.button("هل نسيت الباسوورد؟", use_container_width=True):
                    st.session_state.auth_mode = "forgot"
                    st.rerun()

            with st.container(border=True):
                st.caption("الربط السريع عبر Google و Facebook ضمن الخطة المستقبلية للأكاديمية.")
                c_g, c_f = st.columns(2)
                c_g.button("Google (قريباً)", disabled=True, use_container_width=True)
                c_f.button("Facebook (قريباً)", disabled=True, use_container_width=True)

            st.info(
                "**حسابات التجربة:**\n"
                "- **إدارة الأكاديمية (صلاحيات تعديل كاملة):** `admin` / `acadex-admin`\n"
                "- **متدرب / طالب دورات (صفحات المتدرب فقط):** `student` / `1234`"
            )
        else:
            with st.container(border=True):
                st.subheader("🔑 استعادة كلمة المرور")
                email_for_reset = st.text_input("البريد الإلكتروني المرتبط بالحساب", placeholder="student@acadex.local")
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
    st.markdown(f"**الصلاحية:** {'إدارة الأكاديمية' if is_admin else 'متدرب (عرض ومحادثة)'}")
    if st.button("🚪 تسجيل الخروج", use_container_width=True):
        st.session_state.authenticated = False
        st.session_state.user_role = ""
        st.session_state.username = ""
        st.session_state.user_email = ""
        st.rerun()

    st.divider()
    st.header("📍 المحافظة وتفضيلات الدورة")
    selected_gov = st.radio(
        "الفرع / المحافظة:",
        ["عمّان", "إربد", "الزرقاء", "العقبة", "الكرك", "أونلاين (عن بُعد)"],
        index=0,
    )
    study_mode = st.radio("الفترة التدريبية:", ["مسائي", "صباحي", "نهاية الأسبوع"], horizontal=True)

    st.write("**خيارات إضافية للدورة:**")
    need_certificate = st.checkbox("شهادة إتمام معتمدة", value=True)
    need_installment = st.checkbox("تقسيط رسوم الدورة", value=False)
    has_laptop = st.checkbox("لدي جهاز لابتوب للتدريب", value=True)

    if is_admin:
        st.divider()
        st.header("⚙️ تحكم الإدارة السريع")
        st.session_state.academy_name = st.text_input("اسم الأكاديمية", value=st.session_state.academy_name)
        if st.button("🔄 إعادة ضبط وتحديث الدورات", use_container_width=True):
            init_db(reset=True)
            _ensure_academy_schema_and_data()
            st.session_state.messages = []
            st.success("تم تحديث قاعدة البيانات وإضافة جميع الدورات والشُعب.")
            st.rerun()

    st.info(
        "أكواد المتدربين للتجربة:\n"
        "- `STU-101` (قواعد بيانات وبرمجة)\n"
        "- `STU-102` (تطوير الويب)\n"
        "- `STU-103` (أمن المعلومات والشبكات)"
    )

# قراءة البيانات المحدثة
conn = sqlite3.connect(DB_PATH)
students_df = pd.read_sql_query("SELECT * FROM students", conn)
courses_df = pd.read_sql_query("SELECT * FROM courses", conn)
sections_df = pd.read_sql_query(
    """
    SELECT
        s.section_id AS "رقم الشعبة",
        s.course_code AS "رمز الدورة",
        c.title AS "اسم الدورة",
        c.track_name AS "المسار التدريبي",
        c.duration_weeks AS "المدة (أسابيع)",
        c.level AS "المستوى",
        c.fee_jod AS "الرسوم (د.أ)",
        c.certificate_type AS "الشهادة",
        s.section_name AS "اسم الشعبة",
        s.instructor AS "المدرب",
        s.training_mode AS "نمط التدريب",
        s.days_time AS "الأيام والوقت",
        s.room AS "القاعة / المنصة",
        s.available_seats AS "المقاعد المتاحة",
        s.total_seats AS "إجمالي المقاعد"
    FROM sections s
    JOIN courses c ON s.course_code = c.code
    ORDER BY s.course_code, s.section_id
    """,
    conn,
)
approvals_df = pd.read_sql_query("SELECT * FROM approvals ORDER BY approval_id DESC", conn)
enrollments_df = pd.read_sql_query("SELECT * FROM enrollments ORDER BY enrollment_id DESC", conn)
conn.close()

st.title(f"🎓 {st.session_state.academy_name}")
st.caption(f"الفرع: {selected_gov} | الفترة: {study_mode}")

if is_admin:
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("الدورات المتاحة", len(courses_df))
    m2.metric("الشُعب التدريبية", len(sections_df))
    m3.metric("المقاعد المتاحة", int(sections_df["المقاعد المتاحة"].sum()) if not sections_df.empty else 0)
    m4.metric("طلبات بانتظار الاعتماد", int((approvals_df["status"] == "PENDING").sum()) if not approvals_df.empty else 0)
    m5.metric("التسجيلات المعتمدة", len(enrollments_df))
else:
    s1, s2, s3 = st.columns(3)
    s1.metric("الدورات التدريبية", len(courses_df))
    s2.metric("الشُعب المفتوحة", len(sections_df))
    s3.metric("المقاعد المتاحة", int(sections_df["المقاعد المتاحة"].sum()) if not sections_df.empty else 0)

labels = st.session_state.menu_labels

# المتدرب يرى صفحاته فقط؛ الأدمن يرى صفحات المتدرب + صفحات الإدارة
if is_admin:
    tab_chat, tab_courses, tab_plan, tab_students, tab_approvals, tab_settings = st.tabs([
        labels["tab1"],
        labels["tab3"],
        labels["tab_plan"],
        labels["tab2"],
        labels["tab4"],
        labels["tab5"],
    ])
else:
    tab_chat, tab_courses, tab_plan = st.tabs([
        labels["tab1"],
        labels["tab3"],
        labels["tab_plan"],
    ])
    tab_students = None
    tab_approvals = None
    tab_settings = None

# 1. الاستقبال والتسجيل الذكي
with tab_chat:
    st.subheader("مساعد الأكاديمية الذكي للدورات والتسجيل")
    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": f"أهلاً بك في **{st.session_state.academy_name}** (فرع {selected_gov})! احكيلي شو الدورة اللي حابب تسجل فيها أو اكتب كودك (مثل `STU-101`).",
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

    prompt = st.chat_input("اكتب رسالتك... (مثال: شو دورات قواعد البيانات والـ IT المتاحة أو بدي أسجل DB-201 أنا STU-101)")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt, "logs": []})
        with st.chat_message("user"):
            st.markdown(prompt)

        extra_prefs = []
        if need_certificate:
            extra_prefs.append("شهادة إتمام معتمدة")
        if need_installment:
            extra_prefs.append("تقسيط رسوم الدورة")
        if has_laptop:
            extra_prefs.append("لابتوب متوفر")
        prefs_text = "، ".join(extra_prefs) if extra_prefs else "لا يوجد"

        with st.chat_message("assistant"):
            with st.spinner("جاري فحص الدورات والشُعب..."):
                history_clean = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages[:-1]]
                context_prefix = (
                    f"[الأكاديمية: {st.session_state.academy_name} | الفرع: {selected_gov} | "
                    f"الفترة: {study_mode} | خيارات: {prefs_text} | السياسة: {st.session_state.academy_policy}]\n"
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

# 2. الدورات والشُعب التدريبية
with tab_courses:
    st.subheader("الدورات والشُعب التدريبية المتاحة (IT وقواعد البيانات والبرمجة)")

    f1, f2, f3 = st.columns([2, 1.4, 1])
    q_search = f1.text_input("ابحث باسم الدورة، المسار، أو اسم المدرب", placeholder="مثال: قواعد البيانات أو IT أو سامي")
    track_options = ["الكل"] + sorted(sections_df["المسار التدريبي"].dropna().unique().tolist()) if not sections_df.empty else ["الكل"]
    track_filter = f2.selectbox("تصفية حسب المسار التدريبي", track_options)
    mode_filter = f3.selectbox("نمط التدريب", ["الكل", "حضوري", "أونلاين", "مدمج"])

    filtered_sec = sections_df.copy()
    if track_filter != "الكل":
        filtered_sec = filtered_sec[filtered_sec["المسار التدريبي"] == track_filter]
    if mode_filter != "الكل":
        filtered_sec = filtered_sec[filtered_sec["نمط التدريب"].astype(str).str.contains(mode_filter, na=False)]
    if q_search.strip():
        q = q_search.strip().lower()
        mask = pd.Series(False, index=filtered_sec.index)
        for col in ["رمز الدورة", "اسم الدورة", "اسم الشعبة", "المدرب", "المسار التدريبي"]:
            mask = mask | filtered_sec[col].astype(str).str.lower().str.contains(q, na=False)
        filtered_sec = filtered_sec[mask]

    if not filtered_sec.empty:
        st.markdown("#### 📊 المقاعد المتاحة مقابل إجمالي المقاعد حسب الشُعب")
        chart_data = filtered_sec.set_index("اسم الشعبة")[["المقاعد المتاحة", "إجمالي المقاعد"]]
        st.bar_chart(chart_data, height=260)

    st.dataframe(filtered_sec, use_container_width=True, hide_index=True)

    if is_admin:
        st.divider()
        st.markdown("### ➕ إضافة دورة وشعبة تدريبية جديدة (صلاحية إدارة)")
        with st.form("add_academy_course_form"):
            c1, c2, c3, c4 = st.columns(4)
            c_code = c1.text_input("رمز الدورة (مثال: DB-401)")
            c_title = c2.text_input("اسم الدورة (مثال: دورة تصميم قواعد البيانات)")
            c_track = c3.text_input("المسار التدريبي", value="قواعد البيانات والبيانات")
            c_weeks = c4.number_input("مدة الدورة (أسابيع)", min_value=1, max_value=24, value=6)

            c5, c6, c7, c8 = st.columns(4)
            c_level = c5.selectbox("المستوى", ["مبتدئ", "متوسط", "متقدم"])
            c_fee = c6.number_input("رسوم الدورة (د.أ)", min_value=0.0, value=75.0, step=5.0)
            s_instr = c7.text_input("اسم المدرب", value="م. طارق المنصور")
            s_mode = c8.selectbox("نمط التدريب", ["حضوري", "أونلاين", "مدمج"])

            s1, s2, s3, s4 = st.columns(4)
            s_name = s1.text_input("اسم الشعبة", value="شعبة مسائية A")
            s_time = s2.text_input("الأيام والوقت", value="أحد وثلاثاء | 18:00 - 20:00")
            s_room = s3.text_input("القاعة / المنصة", value="مختبر التدريب 1")
            s_seats = s4.number_input("إجمالي المقاعد", min_value=5, value=30, step=5)

            if st.form_submit_button("إضافة الدورة والشعبة"):
                if c_code.strip() and c_title.strip():
                    c = sqlite3.connect(DB_PATH)
                    try:
                        c.execute(
                            """
                            INSERT OR REPLACE INTO courses (code, title, level, fee_jod, duration_weeks, track_name, certificate_type)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                c_code.strip().upper(),
                                c_title.strip(),
                                c_level,
                                float(c_fee),
                                int(c_weeks),
                                c_track.strip(),
                                "شهادة إتمام معتمدة",
                            ),
                        )
                        c.execute(
                            """
                            INSERT INTO sections (course_code, section_name, days_time, room, total_seats, available_seats, instructor, training_mode)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                c_code.strip().upper(),
                                s_name.strip(),
                                s_time.strip(),
                                s_room.strip(),
                                int(s_seats),
                                int(s_seats),
                                s_instr.strip(),
                                s_mode,
                            ),
                        )
                        c.commit()
                        st.success("تمت إضافة الدورة والشعبة بنجاح.")
                        st.rerun()
                    finally:
                        c.close()
                else:
                    st.error("أدخل رمز الدورة واسمها.")

# 3. تبويب المتدرب: دوراتي وحالة الطلبات
with tab_plan:
    st.subheader("متابعة دوراتي وحالة طلبات التسجيل")
    stu_lookup = st.selectbox("اختر كود المتدرب لعرض سجله:", ["STU-101", "STU-102", "STU-103"])

    stu_info = students_df[students_df["student_code"] == stu_lookup]
    if not stu_info.empty:
        r = stu_info.iloc[0]
        k1, k2, k3 = st.columns(3)
        k1.metric("المسار التدريبي", str(r.get("track_or_major", "-")))
        k2.metric("الهدف التدريبي", str(r.get("course_goal", "-")))
        k3.metric("الحالة المالية", str(r.get("payment_status", "-")))

    st.markdown("#### ⏳ طلبات التسجيل المرفوعة")
    stu_apps = approvals_df[approvals_df["student_code"] == stu_lookup] if not approvals_df.empty else pd.DataFrame()
    if stu_apps.empty:
        st.info("لا توجد طلبات تسجيل مرفوعة لهذا الكود حالياً. اطلب التسجيل من المساعد الذكي.")
    else:
        st.dataframe(stu_apps, use_container_width=True, hide_index=True)

    st.markdown("#### ✅ الدورات المسجلة والمعتمدة")
    stu_enrs = enrollments_df[enrollments_df["student_code"] == stu_lookup] if not enrollments_df.empty else pd.DataFrame()
    if stu_enrs.empty:
        st.caption("لا توجد دورات معتمدة نهائياً بعد.")
    else:
        st.dataframe(stu_enrs, use_container_width=True, hide_index=True)

# 4. صفحات الإدارة فقط
if is_admin and tab_students is not None:
    with tab_students:
        st.subheader("ملفات المتدربين وحالاتهم")
        st.dataframe(students_df, use_container_width=True, hide_index=True)

        if not students_df.empty:
            st.divider()
            st.markdown("### ✏️ تعديل بيانات متدرب")
            selected_stu = st.selectbox("اختر المتدرب", students_df["student_code"].tolist(), key="admin_stu_select")
            stu_row = students_df[students_df["student_code"] == selected_stu].iloc[0]

            with st.form("edit_student_form"):
                c1, c2, c3 = st.columns(3)
                cats = ["متدرب منتظم", "متدرب جديد", "مسار مهني"]
                cur_cat = stu_row.get("student_category")
                new_cat = c1.selectbox("الفئة", cats, index=cats.index(cur_cat) if cur_cat in cats else 0)
                new_track = c2.text_input("المسار التدريبي", value=str(stu_row.get("track_or_major", "")))
                new_goal = c3.text_input("الهدف التدريبي", value=str(stu_row.get("course_goal", "")))

                c4, c5 = st.columns(2)
                new_pay = c4.text_input("الحالة المالية", value=str(stu_row.get("payment_status", "")))
                new_att = c5.number_input("نسبة الالتزام (%)", min_value=0.0, max_value=100.0, value=float(stu_row.get("attendance_rate", 90.0)))

                if st.form_submit_button("حفظ تعديلات المتدرب"):
                    c = sqlite3.connect(DB_PATH)
                    try:
                        c.execute(
                            """
                            UPDATE students
                            SET student_category = ?, track_or_major = ?, course_goal = ?, payment_status = ?, attendance_rate = ?
                            WHERE student_code = ?
                            """,
                            (new_cat, new_track, new_goal, new_pay, new_att, selected_stu),
                        )
                        c.commit()
                        st.success("تم تحديث بيانات المتدرب.")
                        st.rerun()
                    finally:
                        c.close()

if is_admin and tab_approvals is not None:
    with tab_approvals:
        st.subheader("اعتماد طلبات التسجيل وإصدار الإيصالات")
        if approvals_df.empty:
            st.info("لا توجد طلبات حالياً.")
        else:
            for _, row in approvals_df.iterrows():
                with st.container(border=True):
                    c1, c2 = st.columns([3, 1])
                    with c1:
                        st.markdown(f"**طلب #{row['approval_id']}** | المتدرب: `{row['student_code']}` | الحالة: **{row['status']}**")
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
        st.subheader("سجل التسجيلات المعتمدة والإيصالات (PDF)")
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
                "سياسة الأكاديمية (تُمرر للمساعد الذكي)",
                value=st.session_state.academy_policy,
                height=90,
            )
            t1 = st.text_input("اسم تبويب المحادثة", value=st.session_state.menu_labels["tab1"])
            t3 = st.text_input("اسم تبويب الدورات والشُعب", value=st.session_state.menu_labels["tab3"])
            tp = st.text_input("اسم تبويب دوراتي والطلبات", value=st.session_state.menu_labels["tab_plan"])
            t2 = st.text_input("اسم تبويب ملفات المتدربين (إدارة)", value=st.session_state.menu_labels["tab2"])
            t4 = st.text_input("اسم تبويب الموافقات (إدارة)", value=st.session_state.menu_labels["tab4"])
            t5 = st.text_input("اسم تبويب الإعدادات (إدارة)", value=st.session_state.menu_labels["tab5"])

            if st.form_submit_button("حفظ إعدادات الأكاديمية"):
                st.session_state.menu_labels = {
                    "tab1": t1,
                    "tab3": t3,
                    "tab_plan": tp,
                    "tab2": t2,
                    "tab4": t4,
                    "tab5": t5,
                }
                st.success("تم تحديث القوائم والسياسة.")
                st.rerun()
