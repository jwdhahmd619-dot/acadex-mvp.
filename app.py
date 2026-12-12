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

st.markdown(
    """
    <style>
        .block-container {padding-top: 1.3rem; padding-bottom: 2rem;}
        div[data-testid="stMetric"] {
            border: 1px solid rgba(128, 128, 128, 0.25);
            padding: 12px 16px;
            border-radius: 12px;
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
            cur.execute("ALTER TABLE students ADD COLUMN track_or_major TEXT DEFAULT 'تطوير برمجيات'")
        if "payment_status" not in cols:
            cur.execute("ALTER TABLE students ADD COLUMN payment_status TEXT DEFAULT 'منتظم'")

        defaults = [
            ("STU-101", "طالب جامعة", "بكالوريوس - مسار تقني", "منتظم"),
            ("STU-102", "طالب غير جامعي", "دورات مهارية وتأسيسية", "متابعة مالية"),
            ("STU-103", "حالة مختلفة", "تطوير مهني / مسار خاص", "حالة خاصة"),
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
    conn.commit()
    conn.close()


def _init_users_state():
    admin_user = os.getenv("ACADEX_ADMIN_USER", "admin").strip()
    admin_pass = os.getenv("ACADEX_ADMIN_PASSCODE", "acadex-admin").strip()
    try:
        if "ADMIN_USERNAME" in st.secrets:
            admin_user = str(st.secrets["ADMIN_USERNAME"]).strip()
        if "ADMIN_PASSCODE" in st.secrets:
            admin_pass = str(st.secrets["ADMIN_PASSCODE"]).strip()
    except Exception:
        pass

    if "users_db" not in st.session_state:
        st.session_state.users_db = {
            admin_user: {
                "password": admin_pass,
                "role": "admin",
                "email": "admin@acadex.local",
                "linked_providers": [],
            },
            "student": {
                "password": "1234",
                "role": "student",
                "email": "student@acadex.local",
                "linked_providers": [],
            },
        }


def _send_reset_email(to_email: str, code: str) -> tuple[bool, str]:
    try:
        smtp_cfg = st.secrets.get("smtp", {})
        host = smtp_cfg.get("host")
        port = int(smtp_cfg.get("port", 587))
        sender = smtp_cfg.get("sender")
        password = smtp_cfg.get("password")
        if not (host and sender and password):
            return False, "لم يتم ضبط إعدادات SMTP في Secrets؛ تم عرض الكود للمعاينة والتجربة مباشرة."

        msg = EmailMessage()
        msg["Subject"] = "كود استعادة كلمة المرور - acadex"
        msg["From"] = sender
        msg["To"] = to_email
        msg.set_content(f"رمز التحقق الخاص بك لإعادة تعيين كلمة المرور هو: {code}\nصالح لجلسة الاستعادة الحالية.")

        with smtplib.SMTP(host, port, timeout=10) as server:
            server.starttls()
            server.login(sender, password)
            server.send_message(msg)
        return True, f"تم إرسال كود التحقق إلى البريد {to_email}."
    except Exception:
        return False, "تعذر الإرسال عبر SMTP حالياً؛ تم توليد الكود للمعاينة والتجربة مباشرة."


_ensure_db_ready()
_init_users_state()

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "user_role" not in st.session_state:
    st.session_state.user_role = ""
if "username" not in st.session_state:
    st.session_state.username = ""
if "auth_mode" not in st.session_state:
    st.session_state.auth_mode = "login"  # login | forgot
if "reset_code" not in st.session_state:
    st.session_state.reset_code = ""
if "reset_target_user" not in st.session_state:
    st.session_state.reset_target_user = ""

# إعدادات الأكاديمية وأسماء القوائم القابلة للتعديل من الأدمن
if "academy_name" not in st.session_state:
    st.session_state.academy_name = "أكاديمية المنارة التقنية (acadex)"
if "academy_policy" not in st.session_state:
    st.session_state.academy_policy = "التثبيت النهائي يتم بعد اعتماد الإدارة، والواجبات والاختبارات لا تُحل نيابة عن الطالب."
if "menu_labels" not in st.session_state:
    st.session_state.menu_labels = {
        "tab1": "💬 1. الاستقبال والتسجيل الذكي",
        "tab2": "👥 2. ملفات الطلبة",
        "tab3": "📚 3. الدورات والشُعب",
        "tab4": "✅ 4. الموافقات والإيصالات",
        "tab5": "🛠️ 5. إدارة القوائم والنظام (أدمن)",
    }

# -------------------- شاشة تسجيل الدخول / ربط الحساب / نسيت الباسوورد --------------------
if not st.session_state.authenticated:
    _, center_col, _ = st.columns([1, 1.5, 1])
    with center_col:
        st.title("🎓 acadex — بوابة الدخول")
        st.caption("دخول بحساب نظام أو ربط حساب Google / Facebook")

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
                        st.session_state.user_role = st.session_state.users_db[matched_user]["role"]
                        st.rerun()
                    else:
                        st.error("بيانات الدخول غير صحيحة.")

                if st.button("هل نسيت الباسوورد؟", use_container_width=True):
                    st.session_state.auth_mode = "forgot"
                    st.rerun()

            with st.container(border=True):
                st.markdown("**ربط أو دخول سريع عبر Google أو Facebook**")
                oauth_role = st.radio("نوع الحساب عند الربط/الدخول:", ["طالب (student)", "أدمن (admin)"], horizontal=True)
                oauth_email = st.text_input("البريد الإلكتروني للحساب", placeholder="name@example.com", key="oauth_email")
                c_g, c_f = st.columns(2)
                role_key = "admin" if "أدمن" in oauth_role else "student"
                target_uname = "admin" if role_key == "admin" else "student"

                if c_g.button("🔵 متابعة / ربط عبر Google", use_container_width=True):
                    if not oauth_email.strip():
                        st.warning("أدخل البريد الإلكتروني أولاً لربط الحساب.")
                    else:
                        st.session_state.users_db[target_uname]["email"] = oauth_email.strip()
                        if "Google" not in st.session_state.users_db[target_uname]["linked_providers"]:
                            st.session_state.users_db[target_uname]["linked_providers"].append("Google")
                        st.session_state.authenticated = True
                        st.session_state.username = target_uname
                        st.session_state.user_role = role_key
                        st.rerun()

                if c_f.button("🔷 متابعة / ربط عبر Facebook", use_container_width=True):
                    if not oauth_email.strip():
                        st.warning("أدخل البريد الإلكتروني أولاً لربط الحساب.")
                    else:
                        st.session_state.users_db[target_uname]["email"] = oauth_email.strip()
                        if "Facebook" not in st.session_state.users_db[target_uname]["linked_providers"]:
                            st.session_state.users_db[target_uname]["linked_providers"].append("Facebook")
                        st.session_state.authenticated = True
                        st.session_state.username = target_uname
                        st.session_state.user_role = role_key
                        st.rerun()

            st.info(
                "**حسابات التجربة:**\n"
                "- **أدمن (صلاحيات تعديل كاملة):** `admin` / `acadex-admin`\n"
                "- **طالب (عرض ومحادثة فقط):** `student` / `1234`"
            )
        else:
            # وضع "هل نسيت الباسوورد؟"
            with st.container(border=True):
                st.subheader("🔑 استعادة كلمة المرور")
                email_for_reset = st.text_input("أدخل البريد الإلكتروني المسجل أو المربوط بحسابك", placeholder="user@example.com")
                if st.button("إرسال كود التحقق إلى الإيميل", use_container_width=True):
                    found_u = None
                    for uname, udata in st.session_state.users_db.items():
                        if udata["email"].lower() == email_for_reset.strip().lower():
                            found_u = uname
                            break
                    if not found_u:
                        st.error("لم يتم العثور على حساب مرتبط بهذا البريد الإلكتروني.")
                    else:
                        code = f"{random.randint(100000, 999999)}"
                        st.session_state.reset_code = code
                        st.session_state.reset_target_user = found_u
                        sent, info_msg = _send_reset_email(email_for_reset.strip(), code)
                        if sent:
                            st.success(info_msg)
                        else:
                            st.info(f"{info_msg} | كود التجربة: **{code}**")

                if st.session_state.reset_code:
                    entered_code = st.text_input("أدخل كود التحقق المكون من 6 أرقام")
                    new_pass = st.text_input("كلمة المرور الجديدة", type="password")
                    if st.button("تأكيد وتحديث كلمة المرور", use_container_width=True):
                        if entered_code.strip() == st.session_state.reset_code and len(new_pass.strip()) >= 4:
                            st.session_state.users_db[st.session_state.reset_target_user]["password"] = new_pass.strip()
                            st.session_state.reset_code = ""
                            st.session_state.reset_target_user = ""
                            st.session_state.auth_mode = "login"
                            st.success("تم تحديث كلمة المرور بنجاح. يمكنك تسجيل الدخول الآن.")
                            st.rerun()
                        else:
                            st.error("الكود غير صحيح أو كلمة المرور قصيرة (4 أحرف على الأقل).")

                if st.button("⬅️ العودة إلى تسجيل الدخول", use_container_width=True):
                    st.session_state.auth_mode = "login"
                    st.rerun()
    st.stop()

# -------------------- الجلسة بعد تسجيل الدخول --------------------
is_admin = st.session_state.user_role == "admin"
current_user_info = st.session_state.users_db.get(st.session_state.username, {})
linked_list = current_user_info.get("linked_providers", [])

with st.sidebar:
    st.markdown(f"**المستخدم:** `{st.session_state.username}`")
    st.markdown(f"**الدور:** {'أدمن (صلاحيات تعديل كاملة)' if is_admin else 'طالب (عرض ومحادثة فقط)'}")
    st.caption(f"البريد: {current_user_info.get('email', '-')}")
    st.caption(f"الحسابات المرتبطة: {', '.join(linked_list) if linked_list else 'لا يوجد ربط خارجي'}")

    # ربط أو فك ربط Google / Facebook من داخل الحساب
    with st.expander("🔗 إدارة ربط Google / Facebook"):
        link_mail = st.text_input("بريد الربط", value=current_user_info.get("email", ""), key="sidebar_link_mail")
        b1, b2 = st.columns(2)
        if b1.button("ربط Google", use_container_width=True):
            st.session_state.users_db[st.session_state.username]["email"] = link_mail.strip()
            if "Google" not in st.session_state.users_db[st.session_state.username]["linked_providers"]:
                st.session_state.users_db[st.session_state.username]["linked_providers"].append("Google")
            st.rerun()
        if b2.button("ربط Facebook", use_container_width=True):
            st.session_state.users_db[st.session_state.username]["email"] = link_mail.strip()
            if "Facebook" not in st.session_state.users_db[st.session_state.username]["linked_providers"]:
                st.session_state.users_db[st.session_state.username]["linked_providers"].append("Facebook")
            st.rerun()

    if st.button("🚪 تسجيل الخروج", use_container_width=True):
        st.session_state.authenticated = False
        st.session_state.user_role = ""
        st.session_state.username = ""
        st.rerun()

    st.divider()
    st.header("📍 تفضيلات الطالب / العرض")
    selected_gov = st.radio(
        "المحافظة / الفرع:",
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
            st.success("تمت إعادة ضبط قاعدة البيانات.")
            st.rerun()

# قراءة البيانات من قاعدة البيانات
conn = sqlite3.connect(DB_PATH)
students_df = pd.read_sql_query("SELECT * FROM students", conn)
courses_df = pd.read_sql_query("SELECT * FROM courses", conn)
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
st.caption(f"الفرع: {selected_gov} ({study_mode}) | وضع الصلاحية: {'أدمن — تحكم وتعديل كامل' if is_admin else 'طالب — عرض ومحادثة فقط'}")

m1, m2, m3, m4 = st.columns(4)
m1.metric("الطلبة", len(students_df))
m2.metric("المقاعد المتاحة", int(sections_df["available_seats"].sum()) if not sections_df.empty else 0)
m3.metric("طلبات معلقة", int((approvals_df["status"] == "PENDING").sum()) if not approvals_df.empty else 0)
m4.metric("التسجيلات المعتمدة", len(enrollments_df))

# بناء التبويبات حسب الصلاحية (الطالب لا يرى تبويب إدارة القوائم والنظام)
labels = st.session_state.menu_labels
if is_admin:
    tabs = st.tabs([labels["tab1"], labels["tab2"], labels["tab3"], labels["tab4"], labels["tab5"]])
    tab1, tab2, tab3, tab4, tab5 = tabs
else:
    tabs = st.tabs([labels["tab1"], labels["tab2"], labels["tab3"], labels["tab4"]])
    tab1, tab2, tab3, tab4 = tabs
    tab5 = None

# 1. الاستقبال والتسجيل الذكي
with tab1:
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
            if msg.get("logs"):
                with st.expander("🔍 سجل الأدوات (Tool Calls)", expanded=False):
                    for log in msg["logs"]:
                        st.json(log)

    prompt = st.chat_input("اكتب رسالتك هنا... (مثال: شو الدورات المتاحة أو بدي أسجل أنا STU-101)")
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
                if logs:
                    with st.expander("🔍 سجل الأدوات (Tool Calls)", expanded=False):
                        for log in logs:
                            st.json(log)

        st.session_state.messages.append({"role": "assistant", "content": reply_text, "logs": logs})

# 2. ملفات الطلبة (عرض فقط للطالب، وتعديل كامل للأدمن)
with tab2:
    st.subheader("ملفات الطلبة وحالاتهم")
    st.dataframe(students_df, use_container_width=True, hide_index=True)

    if is_admin and not students_df.empty:
        st.divider()
        st.markdown("### ✏️ تعديل بيانات طالب (صلاحية أدمن)")
        selected_stu = st.selectbox("اختر الطالب", students_df["student_code"].tolist())
        stu_row = students_df[students_df["student_code"] == selected_stu].iloc[0]

        with st.form("edit_student_form"):
            c1, c2, c3 = st.columns(3)
            new_cat = c1.selectbox(
                "الفئة",
                ["طالب جامعة", "طالب غير جامعي", "حالة مختلفة"],
                index=["طالب جامعة", "طالب غير جامعي", "حالة مختلفة"].index(stu_row["student_category"])
                if stu_row.get("student_category") in ["طالب جامعة", "طالب غير جامعي", "حالة مختلفة"]
                else 0,
            )
            new_major = c2.text_input("التخصص / المسار", value=str(stu_row.get("track_or_major", "")))
            new_pay = c3.text_input("الحالة المالية / الالتزام", value=str(stu_row.get("payment_status", "")))
            new_att = st.number_input("نسبة الالتزام (%)", min_value=0.0, max_value=100.0, value=float(stu_row.get("attendance_rate", 90.0)))

            if st.form_submit_button("حفظ تعديلات الطالب"):
                c = sqlite3.connect(DB_PATH)
                c.execute(
                    """
                    UPDATE students
                    SET student_category = ?, track_or_major = ?, payment_status = ?, attendance_rate = ?
                    WHERE student_code = ?
                    """,
                    (new_cat, new_major, new_pay, new_att, selected_stu),
                )
                c.commit()
                c.close()
                st.success("تم تحديث بيانات الطالب.")
                st.rerun()

# 3. الدورات والشُعب (عرض للطالب، وإضافة وتعديل للأدمن)
with tab3:
    st.subheader("الدورات والشُعب والمواعيد")
    st.dataframe(sections_df, use_container_width=True, hide_index=True)

    if is_admin:
        st.divider()
        st.markdown("### ➕ إضافة دورة وشعبة جديدة (صلاحية أدمن)")
        with st.form("add_course_section_form"):
            c1, c2, c3 = st.columns(3)
            c_code = c1.text_input("رمز المساق (مثال: PY-202)")
            c_title = c2.text_input("اسم الدورة (مثال: بايثون متقدم)")
            c_fee = c3.number_input("الرسوم (دينار)", min_value=0.0, value=75.0, step=5.0)

            s1, s2, s3, s4 = st.columns(4)
            s_name = s1.text_input("اسم الشعبة", value="شعبة A")
            s_time = s2.text_input("الموعد", value="أحد وثلاثاء 6:00 مساءً")
            s_room = s3.text_input("القاعة / المنصة", value="قاعة 2")
            s_seats = s4.number_input("عدد المقاعد", min_value=1, value=20, step=1)

            if st.form_submit_button("إضافة الدورة والشعبة"):
                if c_code.strip() and c_title.strip():
                    c = sqlite3.connect(DB_PATH)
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
                    c.close()
                    st.success("تمت إضافة الدورة والشعبة.")
                    st.rerun()
                else:
                    st.error("أدخل رمز المساق واسم الدورة.")

# 4. الموافقات والإيصالات (عرض لحالة الطلبات؛ اعتماد/رفض للأدمن فقط)
with tab4:
    st.subheader("طلبات الموافقة والإيصالات")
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
                    if is_admin and row["status"] == "PENDING":
                        if st.button(f"✅ اعتماد #{row['approval_id']}", key=f"app_{row['approval_id']}", use_container_width=True):
                            c = sqlite3.connect(DB_PATH)
                            c.execute("UPDATE approvals SET status = 'APPROVED' WHERE approval_id = ?", (int(row["approval_id"]),))
                            c.commit()
                            c.close()
                            exec_res = execute_approved_action(int(row["approval_id"]))
                            if exec_res.get("ok"):
                                st.success(f"تم الاعتماد وتوليد الإيصال: {exec_res['receipt_pdf']}")
                                st.rerun()
                            else:
                                st.error(exec_res.get("error", "تعذر التنفيذ."))
                        if st.button(f"❌ رفض #{row['approval_id']}", key=f"rej_{row['approval_id']}", use_container_width=True):
                            c = sqlite3.connect(DB_PATH)
                            c.execute("UPDATE approvals SET status = 'REJECTED' WHERE approval_id = ?", (int(row["approval_id"]),))
                            c.commit()
                            c.close()
                            st.warning("تم رفض الطلب.")
                            st.rerun()
                    elif not is_admin:
                        st.caption("الاعتماد متاح للأدمن فقط")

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

# 5. إدارة القوائم والسياسات (للأدمن فقط)
if is_admin and tab5 is not None:
    with tab5:
        st.subheader("تعديل أسماء القوائم وسياسة الأكاديمية")
        with st.form("menu_settings_form"):
            st.session_state.academy_policy = st.text_area(
                "سياسة الأكاديمية (تُمرر للوكيل الذكي)",
                value=st.session_state.academy_policy,
                height=90,
            )
            t1 = st.text_input("اسم القائمة الأولى", value=st.session_state.menu_labels["tab1"])
            t2 = st.text_input("اسم القائمة الثانية", value=st.session_state.menu_labels["tab2"])
            t3 = st.text_input("اسم القائمة الثالثة", value=st.session_state.menu_labels["tab3"])
            t4 = st.text_input("اسم القائمة الرابعة", value=st.session_state.menu_labels["tab4"])
            t5 = st.text_input("اسم القائمة الخامسة", value=st.session_state.menu_labels["tab5"])

            if st.form_submit_button("حفظ إعدادات القوائم والسياسة"):
                st.session_state.menu_labels = {"tab1": t1, "tab2": t2, "tab3": t3, "tab4": t4, "tab5": t5}
                st.success("تم تحديث القوائم والسياسة.")
                st.rerun()
