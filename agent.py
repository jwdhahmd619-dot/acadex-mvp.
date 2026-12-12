import inspect
import json
import os
import re
from dotenv import load_dotenv
from openai import OpenAI
from tools import (
    search_courses_and_sections,
    check_student_status_and_clash,
    create_approval_request,
)

load_dotenv()

DEFAULT_OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"

SYSTEM_INSTRUCTION = """
أنت "acadex"، وكيل ذكاء اصطناعي مستقل لإدارة العمليات الأكاديمية ومتابعة الطلبة في الأكاديميات والمراكز التعليمية الصغيرة في الأردن.
تتحدث وتفهم اللهجة الأردنية بطلاقة واحترافية ولباقة.

القواعد التشغيلية الإلزامية (لا تخالفها أبداً):
1. استقلالية التخطيط: عندما يطلب الطالب التسجيل أو الاستفسار أو متابعة وضعه، استخدم الأدوات المتاحة للتحقق من الشُعب والمقاعد وحالة الطالب بنفسك ولا تخترع أي معلومات غير موجودة في قاعدة البيانات.
2. نقطة الموافقة البشرية (Human-in-the-Loop): يُمنع منعاً باتاً تثبيت أي تسجيل نهائي أو خصم مالي بنفسك. عندما تتأكد من توفر المقعد ومناسبته للطالب، استدعِ أداة `create_approval_request` لإيقاف التنفيذ وإرسال الطلب إلى لوحة مدير الأكاديمية، ثم أخبر الطالب بلباقة أن طلبه قيد اعتماد الإدارة فوراً.
3. النزاهة الأكاديمية: إذا طلب الطالب حل واجب أو اختبار تقييمي نيابة عنه، ارفض بلباقة وقدّم له خطة مذاكرة أو توضيحاً للمفاهيم فقط.
4. إذا لم يذكر الطالب رقمه التعريفي (مثل STU-101) وطلب التسجيل في شعبة محددة، اطلب منه رقمه التعريفي أو استخدم STU-101 إذا صرّح به.
"""

TOOL_MAP = {
    "search_courses_and_sections": search_courses_and_sections,
    "check_student_status_and_clash": check_student_status_and_clash,
    "create_approval_request": create_approval_request,
}


def _build_schema(fn, description: str) -> dict:
    sig = inspect.signature(fn)
    props = {}
    required = []
    for name, param in sig.parameters.items():
        if param.annotation is int:
            ptype = "integer"
        elif param.annotation is float:
            ptype = "number"
        elif param.annotation is bool:
            ptype = "boolean"
        else:
            ptype = "string"
        props[name] = {"type": ptype}
        if param.default is inspect.Parameter.empty:
            required.append(name)
    return {
        "type": "function",
        "function": {
            "name": fn.__name__,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": props,
                "required": required,
            },
        },
    }


OPENAI_TOOLS = [
    _build_schema(search_courses_and_sections, "البحث عن الدورات والشُعب المتاحة والمواعيد والرسوم والمقاعد."),
    _build_schema(check_student_status_and_clash, "فحص حالة الطالب الأكاديمية وتوفر المقعد وعدم وجود تعارض."),
    _build_schema(create_approval_request, "إنشاء طلب موافقة بشرية وإرساله إلى لوحة مدير الأكاديمية."),
]


def _get_secret(name: str) -> str:
    val = os.getenv(name, "").strip()
    if val:
        return val
    try:
        import streamlit as st
        if name in st.secrets:
            return str(st.secrets[name]).strip()
    except Exception:
        pass
    return ""


def _safe_call(fn_name: str, raw_args: dict, tool_logs: list) -> dict:
    fn = TOOL_MAP.get(fn_name)
    if not fn:
        err = {"error": f"Unknown tool: {fn_name}"}
        tool_logs.append({"tool": fn_name, "args": raw_args, "output": err})
        return err
    try:
        valid_params = set(inspect.signature(fn).parameters.keys())
        filtered_args = {k: v for k, v in (raw_args or {}).items() if k in valid_params}
        result = fn(**filtered_args)
    except Exception as e:
        result = {"error": f"{type(e).__name__}: {e}"}
    tool_logs.append({"tool": fn_name, "args": raw_args, "output": result})
    return result


def _local_fallback(user_message: str, tool_logs: list) -> str:
    text = user_message.strip()
    lower = text.lower()

    if any(k in lower for k in ["واجب", "homework", "assignment", "امتحان", "كويز", "quiz", "اختبار"]):
        return (
            "أهلاً بك! ما بقدر أحل الواجب أو الاختبار بدالك التزاماً بالنزاهة الأكاديمية، "
            "بس بقدر أشرحلك الفكرة وأرتبلك خطة مذاكرة واضحة. احكيلي بأي موضوع حاب نبدأ؟"
        )

    match = re.search(r"STU-\d+", text.upper())
    student_code = match.group(0) if match else ""

    if any(w in lower for w in ["سجل", "تسجيل", "enroll", "شعبة", "دورة", "course", "بايثون", "python", "شبكات", "network", "بيانات", "data", "stu-"]):
        keyword = ""
        if "بايثون" in text or "python" in lower:
            keyword = "Python"
        elif "شبكات" in text or "network" in lower:
            keyword = "Network"
        elif "بيانات" in text or "data" in lower:
            keyword = "Data"

        res = _safe_call("search_courses_and_sections", {"keyword": keyword}, tool_logs)
        sections = res.get("sections", []) or _safe_call("search_courses_and_sections", {"keyword": ""}, tool_logs).get("sections", [])

        if not sections:
            return "ما لقيت شُعب متاحة حالياً في قاعدة البيانات."

        if not student_code:
            return (
                f"لقيت شعبة متاحة ({sections[0].get('course_code')} - {sections[0].get('title')}). "
                "ابعثلي رقمك التعريفي (مثل `STU-101`) عشان أتحقق من وضعك وأرفع طلب التسجيل."
            )

        chosen = sections[0]
        status = _safe_call(
            "check_student_status_and_clash",
            {
                "student_code": student_code,
                "section_id": chosen.get("section_id"),
                "course_code": chosen.get("course_code"),
                "days_time": chosen.get("days_time"),
            },
            tool_logs,
        )

        if status.get("ok") is False:
            return f"تعذر إكمال الفحص للطالب **{student_code}**: {status.get('message', 'يرجى مراجعة الإدارة')}."

        if status.get("seat_available") is False:
            return f"للأسف الشعبة **{chosen.get('section_name')}** ممتلئة حالياً."

        summary_ar = (
            f"طلب تسجيل الطالب {student_code} في {chosen.get('course_code')} ({chosen.get('title')}) "
            f"- {chosen.get('section_name')} ({chosen.get('days_time')}) برسوم {chosen.get('fee_jod')} JOD."
        )
        req = _safe_call(
            "create_approval_request",
            {
                "request_type": "COURSE_ENROLLMENT",
                "student_code": student_code,
                "section_id": chosen.get("section_id"),
                "proposed_fee_jod": chosen.get("fee_jod"),
                "summary_ar": summary_ar,
            },
            tool_logs,
        )
        req_id = req.get("approval_id", "")
        return (
            f"تم التحقق من توفر المقعد وحالة الطالب **{student_code}**، "
            f"ورفعت طلب التسجيل {f'`#{req_id}` ' if req_id else ''}في **{chosen.get('title')}** "
            f"({chosen.get('section_name')}) — الطلب الآن قيد اعتماد إدارة الأكاديمية."
        )

    return "أهلاً بك في **acadex**! احكيلي شو الدورة اللي حاب تستفسر عنها أو تسجل فيها، أو ابعثلي رقمك التعريفي (مثل `STU-101`)."


def run_acadex_agent(user_message: str, chat_history: list | None = None) -> dict:
    tool_logs: list = []
    api_key = _get_secret("OPENAI_API_KEY")

    if api_key:
        try:
            client = OpenAI(api_key=api_key, timeout=20.0, max_retries=1)
            messages = [{"role": "system", "content": SYSTEM_INSTRUCTION}]
            for msg in (chat_history or [])[-10:]:
                role = "user" if msg.get("role") == "user" else "assistant"
                content = str(msg.get("content", "")).strip()
                if content:
                    messages.append({"role": role, "content": content})
            messages.append({"role": "user", "content": user_message})

            for _ in range(5):
                resp = client.chat.completions.create(
                    model=DEFAULT_OPENAI_MODEL,
                    messages=messages,
                    tools=OPENAI_TOOLS,
                    tool_choice="auto",
                    temperature=0.2,
                )
                msg = resp.choices[0].message
                if msg.tool_calls:
                    messages.append(msg)
                    for tc in msg.tool_calls:
                        try:
                            args = json.loads(tc.function.arguments or "{}")
                        except Exception:
                            args = {}
                        result = _safe_call(tc.function.name, args, tool_logs)
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": json.dumps(result, ensure_ascii=False),
                            }
                        )
                else:
                    text = (msg.content or "").strip()
                    if text:
                        return {"reply": text, "tool_logs": tool_logs}
                    break
        except Exception as e:
            print("ACADEX OpenAI fallback:", type(e).__name__, e)

    return {"reply": _local_fallback(user_message, tool_logs), "tool_logs": tool_logs}
