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

# تنسيق بصري نظيف ومرتب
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


def _get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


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

    # إضافة أعمدة إضافية بأمان إذا لم تكن موجودة في جدول students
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

        # تعبئة افتراضية مرتبة للأكواد الثلاثة إذا كانت موجودة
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


def _get_admin_pin() -> str:
    try:
        if "ADMIN_PASSCODE" in st.secrets:
            return str(st.secrets["ADMIN_PASSCODE"]).strip()
    except Exception:
        pass
    return os.getenv("ACADEX_ADMIN_PASSCODE", "acadex-admin").strip()


_ensure_db_ready()

# إعدادات هوية الأكاديمية ووضع الخصوصية
if "academy_name" not in st.session_state:
    st.session_state.academy_name = "أكاديمية المنارة التقنية (acadex)"
if "academy_city" not in st.session_state:
    st.session_state.academy_city = "عمان - الأردن"
if "academy_policy" not in st.session_state:
    st.session_state.academy_policy = "التثبيت النهائي يتم بعد اعتماد الإدارة، والواجبات والاختبارات لا تُحل نيابة عن الطالب."
if "admin_unlocked" not in st.session_state:
    st.session_state.admin_unlocked = False

with st.sidebar:
    st.header("🏫 هوية الأكاديمية والخصوصية")
    st.session_state.academy_name = st.text_input("اسم الأكاديمية", value=st.session_state.academy_name)
    st.session_state.academy_city = st.text_input("الفرع / المدينة", value=st.session_state.academy_city)
    st.session_state.academy_policy = st.text_area(
        "سياسة الأكاديمية للوكيل",
        value=st.session_state.academy_policy,
        height=85,
    )

    st.divider()
    st.subheader("🔐 صلاحيات لوحة الإدارة")
    if not st.session_state.admin_unlocked:
        pin_input = st.text_input("رمز دخول الإدارة", type="password", placeholder="أدخل رمز الإدارة")
        if st.button("دخول لوحة الإدارة", use_container_width=True):
            if pin_input.strip() == _get_admin_pin():
                st.session_state.admin_unlocked = True
                st.success("تم فتح صلاحيات الإدارة.")
                st.rerun()
            else:
                st.error("رمز الدخول غير صحيح.")
    else:
        st.success("وضع الإدارة مفعّل")
        if st.button("قفل لوحة الإدارة", use_container_width=True):
            st.session_state.admin_unlocked = False
            st.rerun()

    st.divider()
    st.info(
        "أكواد الطلبة للتجربة:\n"
        "- `STU-101` (طالب جامعة)\n"
        "- `STU-102` (طالب غير جامعي)\n"
        "- `STU-103` (حالة مختلفة)"
    )

    if st.button("🔄 إعادة ضبط قاعدة البيانات", use_container_width=True):
        init_db(reset=True)
        _ensure_db_ready()
        st.session_state.messages = []
        st.success("تمت إعادة ضبط قاعدة البيانات.")
        st.rerun()

# رأس الصفحة ومؤشرات سريعة
st.title(f"🎓 {st.session_state.academy_name}")
st.caption(f"نظام إدارة العمليات الأكاديمية الذكي | {st.session_state.academy_city} | وضع خصوصية: {'إدارة' if st.session_state.admin_unlocked else 'طالب / استقبال'}")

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
m1.metric("الطلبة المسجلون في النظام", len(students_df))
m2.metric("المقاعد المتاحة إجمالاً", int(sections_df["available_seats"].sum()) if not sections_df.empty else 0)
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
                "content": f"أهلاً بك في **{st.session_state.academy_name}**! كيف بقدر أساعدك اليوم؟ احكيلي شو الدورة اللي بتدور عليها أو اكتب رقمك الطلابي (مثل `STU-101`).",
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

    prompt = st.chat_input("اكتب رسالتك هنا... (مثال: شو الدورات المتاحة أو بدي أسجل أنا STU-101)")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt, "logs": []})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("جاري التحقق والمعالجة..."):
                history_clean = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages[:-1]]
                context_prefix = (
                    f"[سياق الأكاديمية: {st.session_state.academy_name} - {st.session_state.academy_city}. "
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
    if not st.session_state.admin_unlocked:
        st.warning("هذه القائمة مخصصة للإدارة. أدخل رمز دخول الإدارة من الشريط الجانبي لعرض تفاصيل ملفات الطلبة.")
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
    if not st.session_state.admin_unlocked:
        st.warning("اعتماد أو رفض طلبات التسجيل متاح فقط بعد تسجيل دخول الإدارة من الشريط الجانبي.")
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
