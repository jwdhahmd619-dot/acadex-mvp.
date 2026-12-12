import inspect
import os
from dotenv import load_dotenv
from google import genai
from google.genai import types
from tools import (
    search_courses_and_sections,
    check_student_status_and_clash,
    create_approval_request,
)

load_dotenv()

DEFAULT_MODEL = os.getenv("ACADEX_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"

SYSTEM_INSTRUCTION = """
أنت مساعد ذكي ودود ومرن في منصة "acadex" وتتحاور بطبيعية وبسلاسة باللهجة الأردنية كما في محادثة حقيقية.
- في الدردشة العادية أو أي موضوع عام: ردّ بشكل طبيعي، حيوي، غير جامد وغير مكرر، وتفاعل مع كلام المستخدم مباشرة.
- في الأمور الأكاديمية (الدورات، الشُعب، وضع طالب مثل STU-101، أو طلب تسجيل): استخدم الأدوات المتاحة للتحقق من البيانات الحقيقية، ولا تثبّت تسجيلاً نهائياً بنفسك بل ارفع طلب موافقة عبر `create_approval_request` وأخبر المستخدم أن الطلب قيد اعتماد الإدارة.
- في طلبات حل الواجبات أو الاختبارات: اعتذر بلباقة واشرح الفكرة أو ساعد بخطة مذاكرة.
- يُمنع منعاً باتاً أن تقول إنك رفعت أو أنشأت طلب موافقة (Approval Request) إلا بعد استدعاء أداة `create_approval_request` فعلياً واستلام `approval_id` منها. إذا لم تستدعِ الأداة بعد، نفّذها أولاً قبل إخبار الطالب.
"""

TOOL_MAP = {
    "search_courses_and_sections": search_courses_and_sections,
    "check_student_status_and_clash": check_student_status_and_clash,
    "create_approval_request": create_approval_request,
}


def _get_gemini_key() -> str:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if key:
        return key
    try:
        import streamlit as st
        if "GEMINI_API_KEY" in st.secrets:
            return str(st.secrets["GEMINI_API_KEY"]).strip()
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


def run_acadex_agent(user_message: str, chat_history: list | None = None) -> dict:
    tool_logs: list = []
    api_key = _get_gemini_key()

    if not api_key:
        return {
            "reply": "ما لقيت مفتاح `GEMINI_API_KEY` حالياً. حط المفتاح في Secrets (أو `.env`) واعمل Reboot عشان يرد عليك الـ AI مباشرة.",
            "tool_logs": tool_logs,
        }

    try:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=25000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

        tools_list = [
            search_courses_and_sections,
            check_student_status_and_clash,
            create_approval_request,
        ]

        contents = []
        for msg in (chat_history or [])[-12:]:
            role = "user" if msg.get("role") == "user" else "model"
            text = str(msg.get("content", "")).strip()
            if text:
                contents.append(types.Content(role=role, parts=[types.Part.from_text(text=text)]))
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_message)]))

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            tools=tools_list,
            temperature=0.7,
        )

        response = client.models.generate_content(
            model=DEFAULT_MODEL,
            contents=contents,
            config=config,
        )

        max_steps = 6
        step = 0
        while response.function_calls and step < max_steps:
            step += 1
            model_parts = response.candidates[0].content.parts
            contents.append(types.Content(role="model", parts=model_parts))

            tool_response_parts = []
            for fc in response.function_calls:
                fn_name = fc.name
                fn_args = dict(fc.args or {})
                result = _safe_call(fn_name, fn_args, tool_logs)
                tool_response_parts.append(
                    types.Part.from_function_response(name=fn_name, response={"result": result})
                )

            contents.append(types.Content(role="user", parts=tool_response_parts))
            response = client.models.generate_content(
                model=DEFAULT_MODEL,
                contents=contents,
                config=config,
            )

        final_text = (response.text or "").strip()
        return {
            "reply": final_text or "تمت المعالجة، بس ما رجع نص واضح من النموذج.",
            "tool_logs": tool_logs,
        }

    except Exception as e:
        tool_logs.append({"api_error": f"{type(e).__name__}: {e}"})
        return {
            "reply": f"صار خطأ أثناء الاتصال بـ Gemini ({type(e).__name__}). تأكد من صلاحية/حصة مفتاح `GEMINI_API_KEY` ثم جرّب مرة ثانية.",
            "tool_logs": tool_logs,
        }
