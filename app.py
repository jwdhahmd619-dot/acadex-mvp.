import os
import sqlite3
import pandas as pd
import streamlit as st
from seed_data import init_db, DB_PATH
from agent import run_acadex_agent
from tools import execute_approved_action

st.set_page_config(page_title="acadex | Academic AI Agent", page_icon="🎓", layout="wide")

if not os.path.exists(DB_PATH):
    init_db(reset=True)

st.title("🎓 acadex — وكيل الذكاء الاصطناعي لإدارة العمليات الأكاديمية")
st.caption("نموذج أولي عامل (MVP) | مسابقة RoboCraft 2.0.0 — مسار المشاريع الصغيرة والمتوسطة")

with st.sidebar:
    st.header("⚙️ لوحة التحكم والاختبار")
    st.info("أكواد الطلبة الافتراضيين للتجربة:\n- `STU-101` (طالب جامعة)\n- `STU-102` (طالب غير جامعي)\n- `STU-103` (حالة مختلفة)")
    if st.button("🔄 إعادة ضبط قاعدة البيانات الافتراضية", use_container_width=True):
        init_db(reset=True)
        st.session_state.messages = []
        st.success("تمت إعادة ضبط قاعدة البيانات بنجاح!")
        st.rerun()

tab1, tab2, tab3 = st.tabs([
    "💬 1. نافذة الطالب والوكيل الذكي",
    "✅ 2. نقطة الموافقة البشرية (لوحة المدير)",
    "🗄️ 3. قاعدة البيانات الحية والإيصالات (PDF)",
])

with tab1:
    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": "أهلاً فيك بأكاديمية acadex! 👋 احكيلي شو الدورة اللي حابب تسجل فيها أو تستفسر عنها، أو أعطيني رقمك الطلابي (مثل STU-101) لنساعدك فوراً.",
                "logs": [],
            }
        ]

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("logs"):
                with st.expander("🔍 سجل الأدوات المستدعاة ذاتياً (Tool Calls)"):
                    for log in msg["logs"]:
                        st.json(log)

    prompt = st.chat_input("اكتب رسالتك باللهجة الأردنية... (مثال: مرحبا، أنا STU-101 بدي أسجل بدورة بايثون المسا)")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt, "logs": []})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("الوكيل يخطط ويستعلم من الأدوات..."):
                history_clean = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages[:-1]]
                result = run_acadex_agent(prompt, history_clean)
                st.markdown(result["reply"])
                if result["tool_logs"]:
                    with st.expander("🔍 سجل الأدوات المستدعاة ذاتياً (Tool Calls)", expanded=True):
                        for log in result["tool_logs"]:
                            st.json(log)

        st.session_state.messages.append(
            {"role": "assistant", "content": result["reply"], "logs": result["tool_logs"]}
        )

with tab2:
    st.subheader("طلبات بانتظار موافقة مدير الأكاديمية (Human-in-the-Loop)")
    conn = sqlite3.connect(DB_PATH)
    approvals_df = pd.read_sql_query("SELECT * FROM approvals ORDER BY approval_id DESC", conn)
    conn.close()

    if approvals_df.empty:
        st.info("لا توجد طلبات معلقة حالياً. اطلب التسجيل في دورة من نافذة الطالب لتظهر هنا.")
    else:
        for _, row in approvals_df.iterrows():
            with st.container(border=True):
                c1, c2 = st.columns([3, 1])
                with c1:
                    st.markdown(f"**طلب رقم #{row['approval_id']}** | الطالب: `{row['student_code']}` | الحالة: **{row['status']}**")
                    st.write(row["summary_ar"])
                    st.caption(f"الرسوم المقترحة: {row['proposed_fee_jod']} دينار أردني | رقم الشعبة: {row['section_id']}")
                with c2:
                    if row["status"] == "PENDING":
                        if st.button(f"✅ اعتماد وتنفيذ #{row['approval_id']}", key=f"app_{row['approval_id']}", use_container_width=True):
                            conn = sqlite3.connect(DB_PATH)
                            conn.execute("UPDATE approvals SET status = 'APPROVED' WHERE approval_id = ?", (int(row["approval_id"]),))
                            conn.commit()
                            conn.close()
                            exec_res = execute_approved_action(int(row["approval_id"]))
                            if exec_res.get("ok"):
                                st.success(f"تم التثبيت وتوليد الإيصال: {exec_res['receipt_pdf']}")
                                st.rerun()
                            else:
                                st.error(exec_res.get("error"))
                        if st.button(f"❌ رفض #{row['approval_id']}", key=f"rej_{row['approval_id']}", use_container_width=True):
                            conn = sqlite3.connect(DB_PATH)
                            conn.execute("UPDATE approvals SET status = 'REJECTED' WHERE approval_id = ?", (int(row["approval_id"]),))
                            conn.commit()
                            conn.close()
                            st.warning("تم رفض الطلب وإيقاف التنفيذ.")
                            st.rerun()

with tab3:
    st.subheader("حالة المقاعد والشُعب في قاعدة البيانات الحية (SQLite)")
    conn = sqlite3.connect(DB_PATH)
    st.dataframe(pd.read_sql_query("SELECT * FROM sections", conn), use_container_width=True)

    st.subheader("سجل التسجيلات المنفذة والإيصالات المولّدة")
    enr_df = pd.read_sql_query("SELECT * FROM enrollments ORDER BY enrollment_id DESC", conn)
    conn.close()
    st.dataframe(enr_df, use_container_width=True)

    if not enr_df.empty:
        for _, erow in enr_df.iterrows():
            pdf_file = erow["receipt_path"]
            if pdf_file and os.path.exists(pdf_file):
                with open(pdf_file, "rb") as f:
                    st.download_button(
                        label=f"📄 تحميل إيصال وجدول الطالب {erow['student_code']} (PDF)",
                        data=f,
                        file_name=os.path.basename(pdf_file),
                        mime="application/pdf",
                        key=f"dl_{erow['enrollment_id']}",
                    )
