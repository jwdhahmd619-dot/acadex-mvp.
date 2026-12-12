import os
import sqlite3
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
        .block-container {padding-top: 1.4rem; padding-bottom: 2rem;}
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
    cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    )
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
            cur.execute("ALTER TABLE students ADD COLUMN payment_status TEXT DEFAULT 'بانتظار التسوية'")

        defaults = [
            ("STU-101", "طالب جامعة", "بكالوريوس - مسار تقني", "منتظم"),
            ("STU-102", "طالب غير جامعي", "دورات مهارية وتأسيسية", "متابعة مالية"),
            ("STU-103", "حالة مختلفة", "تطوير مهني / مسار خاص", "حالة خاصة"),
        ]
        for code, cat, major, pay in defaults:
            cur.execute(
                """
                UPDATE students
                SET student_category = ?, track_or_major = ?, payment_status = ?
                WHERE student_code = ?
                """,
                (cat, major, pay, code),
            )
    conn.commit()
    conn.close()


def _get_credentials():
    admin_user = os.getenv("ACADEX_ADMIN_USER", "admin").strip()
    admin_pass = os.getenv("ACADEX_ADMIN_PASSCODE", "acadex-admin").strip()
    try:
        if "ADMIN_USERNAME" in st.secrets:
            admin_user = str(st.secrets["ADMIN_USERNAME"]).strip()
        if "ADMIN_PASSCODE" in st.secrets:
            admin_pass = str(st.secrets["ADMIN_PASSCODE"]).strip()
    except Exception:
        pass
    return {
        admin_user: {"password": admin_pass, "role": "admin", "display": "مدير الأكاديمية"},
        "student": {"password": "1234", "role": "student", "display": "طالب / استقبال"},
    }


_ensure_db_ready()

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "user_role" not in st.session_state:
    st.session_state.user_role = ""
if "username" not in st.session_state:
    st.session_state.username = ""

# -------------------- شاشة تسجيل الدخول --------------------
if not st.session_state.authenticated:
    _, center_col, _ = st.columns([1, 1.4, 1])
    with center_col:
        st.title("🎓 تسجيل الدخول إلى acadex")
        st.caption("نظام إدارة العمليات الأكاديمية الذكي")
        with st.container(border=True):
            with st.form("login_form"):
                username_input = st.text_input("اسم المستخدم (Username)", placeholder="مثال: admin أو student")
                password_input = st.text_input("كلمة المرور (Password)", type="password", placeholder="أدخل كلمة المرور")
                submitted = st.form_submit_button("تسجيل الدخول", use_container_width=True)

            if submitted:
                users = _get_credentials()
                u = username_input.strip()
                if u in users and password_input.strip() == users[u]["password"]:
                    st.session_state.authenticated = True
                    st.session_state.username = u
                    st.session_state.user_role = users[u]["role"]
                    st.rerun()
                else:
                    st.error("اسم المستخدم أو كلمة المرور غير صحيحة.")

        st.info(
            "**حسابات التجربة:**\n"
            "- **الإدارة:** اسم المستخدم `admin` | كلمة المرور `acadex-admin`\n"
            "- **الطالب / الاستقبال:** اسم المستخدم `student` | كلمة المرور `1234`"
        )
    st.stop()

# -------------------- إعدادات الأكاديمية والخيارات --------------------
if "academy_name" not in st.session_state:
    st.session_state.academy_name = "أكاديمية المنارة التقنية (acadex)"
if "academy_policy" not in st.session_state:
    st.session_state.academy_policy = "التثبيت النهائي يتم بعد اعتماد الإدارة، والواجبات والاختبارات لا تُحل نيابة عن الطالب."

is_admin = st.session_state.user_role == "admin"

with st.sidebar:
    st.success(f"مرحباً، {st.session_state.username} ({'إدارة' if is_admin else 'طالب'})")
    if st.button("🚪 تسجيل الخروج", use_container_width=True):
        st.session_state.authenticated = False
        st.session_state.user_role = ""
        st.session_state.username = ""
        st.rerun()

    st.divider()
    st.header("📍 خيارات المحافظة والتفضيلات")

    # اختيار واحد (Radio) للمحافظة
    selected_gov = st.radio(
        "اختر المحافظة / الفرع:",
        ["عمّان", "إربد", "الزرقاء", "العقبة", "الكرك", "أونلاين (عن بُعد)"],
        index=0,
    )

    # اختيار واحد (Radio) لنوع الحضور
    study_mode = st.radio(
        "نظام الدوام المفضل:",
        ["مسائي", "صباحي", "نهاية الأسبوع"],
        horizontal=True,
    )

    # خيارات متعددة (Checkbox)
    st.write("**خيارات إضافية:**")
    need_certificate = st.checkbox("أرغب بشهادة معتمدة بعد الدورة", value=True)
    need_installment = st.checkbox("أرغب بتقسيط الرسوم على دفعتين", value=False)
    has_laptop = st.checkbox("لدي جهاز لابتوب شخصي للتطبيق", value=True)

    st.divider()
    if is_admin:
        st.header("🏫 إعدادات الأكاديمية")
        st.session_state.academy_name = st.text_input("اسم الأكاديمية", value=st.session_state.academy_name)
        st.session_state.academy_policy = st.text_area(
            "سياسة الأكاديمية للوكيل",
            value=st.session_state.academy_policy,
            height=80,
        )
        if st.button("🔄 إعادة ضبط قاعدة البيانات", use_container_width=True):
            init_db(reset=True)
            _ensure_db_ready()
            st.session_state.messages = []
            st.success("تمت إعادة ضبط قاعدة البيانات.")
            st.rerun()

    st.info(
        "أكواد الطلبة للتجربة:\n"
        "- `STU-101` (طالب جامعة)\n"
        "- `STU-102` (طالب غير جامعي)\n"
        "- `STU-103` (حالة مختلفة)"
    )

# رأس الصفحة ومؤشرات سريعة
st.title(f"🎓 {st.session_state.academy_name}")
st.caption(f"الفرع المختار: {selected_gov} ({study_mode}) | الصلاحية: {'مدير الأكاديمية' if is_admin else 'طالب / استقبال'}")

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

m1, m2, m3, m4 = st.columns(4)
m1.metric("الطلبة المسجلون", len(students_df))
m2.metric("المقاعد المتاحة", int(sections_df["available_seats"].sum()) if not sections_df.empty else 0)
m3.metric("طلبات بانتظار الاعتماد", int((approvals_df["status"] == "PENDING").sum()) if not approvals_df.empty else 0)
m4.metric("التسجيلات المعتمدة", len(enrollments_df))

tab1, tab2, tab3, tab4 = st.tabs([
    "💬 1. الاستقبال والتسجيل الذكي",
    "👥 2. ملفات الطلبة",
    "📚 3. الدورات والشُعب",
    "✅ 4. الموافقات والإيصالات",
])

with tab1:
    st.subheader("تحدث مع مساعد الأكاديمية الذكي")
    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": f"أهلاً بك في **{st.session_state.academy_name}** (فرع {selected_gov})! كيف بقدر أساعدك اليوم؟ اكتب رقمك الطلابي (مثل `STU-101`) أو اسم الدورة اللي حابب تسجل فيها.",
                "logs": [],
            }
        ]

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("logs"):
                with st.expander("🔍 سجل الأدوات المستدعاة (Tool Calls)", expanded=False):
                    for log in msg["logs"]:
                        st.json(log)

    prompt = st.chat_input("اكتب رسالتك هنا... (مثال: بدي أسجل دورة بايثون أنا STU-101)")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt, "logs": []})
        with st.chat_message("user"):
            st.markdown(prompt)

        extra_prefs = []
        if need_certificate:
            extra_prefs.append("يرغب بشهادة معتمدة")
        if need_installment:
            extra_prefs.append("يرغب بتقسيط الرسوم")
        if has_laptop:
            extra_prefs.append("لديه جهاز لابتوب")
        prefs_text = "، ".join(extra_prefs) if extra_prefs else "بدون خيارات إضافية"

        with st.chat_message("assistant"):
            with st.spinner("جاري التحقق والمعالجة..."):
                history_clean = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages[:-1]]
                context_prefix = (
                    f"[سياق الأكاديمية: {st.session_state.academy_name} | المحافظة/الفرع: {selected_gov} | "
                    f"الوقت المفضل: {study_mode} | تفضيلات الطالب: {prefs_text} | "
                    f"السياسة: {st.session_state.academy_policy}]\n"
                )
                try:
                    result = run_acadex_agent(context_prefix + prompt, history_clean)
                    reply_text = result.get("reply", "")
                    logs = result.get("tool_logs", [])
                except Exception:
                    reply_text = "تعذر إتمام الطلب حالياً بسبب مشكلة مؤقتة في الاتصال. يرجى المحاولة مرة أخرى."
                    logs = []

                st.markdown(reply_text)
                if logs:
                    with st.expander("🔍 سجل الأدوات المستدعاة (Tool Calls)", expanded=False):
                        for log in logs:
                            st.json(log)

        st.session_state.messages.append({"role": "assistant", "content": reply_text, "logs": logs})

with tab2:
    st.subheader("ملفات الطلبة وحالاتهم")
    if not is_admin:
        st.warning("هذه القائمة مخصصة لحساب الإدارة فقط (`admin`).")
    else:
        col_f1, col_f2 = st.columns([2, 1])
        search_q = col_f1.text_input("بحث برقم الطالب أو الاسم أو التخصص", placeholder="مثال: STU-101 أو جامعة")
        cat_filter = col_f2.selectbox(
            "تصفية حسب الفئة",
            ["الكل", "طالب جامعة", "طالب غير جامعي", "حالة مختلفة"],
        )

        view_df = students_df.copy()
        if cat_filter != "الكل" and "student_category" in view_df.columns:
            view_df = view_df[view_df["student_category"] == cat_filter]
        if search_q.strip():
            q = search_q.strip().lower()
            mask = pd.Series(False, index=view_df.index)
            for c in view_df.columns:
                mask = mask | view_df[c].astype(str).str.lower().str.contains(q, na=False)
            view_df = view_df[mask]

        st.dataframe(view_df, use_container_width=True, hide_index=True)

with tab3:
    st.subheader("الدورات والشُعب والمواعيد المتاحة")
    course_search = st.text_input("ابحث عن مساق أو يوم أو وقت", placeholder="مثال: Python أو أحد أو مساءً")
    sec_view = sections_df.copy()
    if course_search.strip():
        q = course_search.strip().lower()
        mask = pd.Series(False, index=sec_view.index)
        for c in ["course_code", "title", "section_name", "days_time", "room"]:
            if c in sec_view.columns:
                mask = mask | sec_view[c].astype(str).str.lower().str.contains(q, na=False)
        sec_view = sec_view[mask]
    st.dataframe(sec_view, use_container_width=True, hide_index=True)

with tab4:
    st.subheader("طلبات الموافقة البشرية والإيصالات")
    if not is_admin:
        st.warning("اعتماد أو رفض طلبات التسجيل متاح فقط لحساب الإدارة (`admin`).")
    else:
        if approvals_df.empty:
            st.info("لا توجد طلبات معلقة أو مسجلة حالياً.")
        else:
            for _, row in approvals_df.iterrows():
                with st.container(border=True):
                    c1, c2 = st.columns([3, 1])
                    with c1:
                        st.markdown(
                            f"**طلب #{row['approval_id']}** | الطالب: `{row['student_code']}` | الحالة: **{row['status']}**"
                        )
                        st.write(row["summary_ar"])
                        st.caption(f"الرسوم المقترحة: {row['proposed_fee_jod']} دينار أردني | رقم الشعبة: {row['section_id']}")
                    with c2:
                        if row["status"] == "PENDING":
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
                                    st.error(exec_res.get("error", "تعذر تنفيذ الاعتماد."))
                            if st.button(f"❌ رفض #{row['approval_id']}", key=f"rej_{row['approval_id']}", use_container_width=True):
                                c = sqlite3.connect(DB_PATH)
                                c.execute("UPDATE approvals SET status = 'REJECTED' WHERE approval_id = ?", (int(row["approval_id"]),))
                                c.commit()
                                c.close()
                                st.warning("تم رفض الطلب.")
                                st.rerun()

    st.divider()
    st.subheader("سجل التسجيلات المعتمدة وتحميل الإيصالات")
    st.dataframe(enrollments_df, use_container_width=True, hide_index=True)
    if not enrollments_df.empty:
        for _, erow in enrollments_df.iterrows():
            pdf_file = erow.get("receipt_path")
            if pdf_file and os.path.exists(pdf_file):
                with open(pdf_file, "rb") as f:
                    st.download_button(
                        label=f"📄 تحميل إيصال الطالب {erow['student_code']} (PDF)",
                        data=f,
                        file_name=os.path.basename(pdf_file),
                        mime="application/pdf",
                        key=f"dl_{erow['enrollment_id']}",
                    )
