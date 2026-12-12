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

SYSTEM_INSTRUCTION = """
أنت "acadex"، وكيل ذكاء اصطناعي مستقل لإدارة العمليات الأكاديمية ومتابعة الطلبة في الأكاديميات والمراكز التعليمية الصغيرة في الأردن.
تتحدث وتفهم اللهجة الأردنية بطلاقة واحترافية ولباقة.

القواعد التشغيلية الإلزامية (لا تخالفها أبداً):
1. استقلالية التخطيط: عندما يطلب الطالب التسجيل أو الاستفسار أو متابعة وضعه، استخدم الأدوات المتاحة للتحقق من الشُعب والمقاعد وحالة الطالب بنفسك ولا تخترع أي معلومات غير موجودة في قاعدة البيانات.
2. نقطة الموافقة البشرية (Human-in-the-Loop): يُمنع منعاً باتاً تثبيت أي تسجيل نهائي أو خصم مالي بنفسك. عندما تتأكد من توفر المقعد ومناسبته للطالب، استدعِ أداة `create_approval_request` لإيقاف التنفيذ وإرسال الطلب إلى لوحة مدير الأكاديمية، ثم أخبر الطالب بلباقة أن طلبه قيد اعتماد الإدارة فوراً.
3. النزاهة الأكاديمية: إذا طلب الطالب حل واجب أو اختبار تقييمي نيابة عنه، ارفض بلباقة وقدّم له خطة مذاكرة أو توضيحاً للمفاهيم فقط.
4. إذا لم يذكر الطالب رقمه التعريفي (مثل STU-101) وطلب التسجيل في شعبة محددة، اطلب منه رقمه التعريفي أو استخدم STU-101 إذا صرّح به.
"""


def run_acadex_agent(user_message: str, chat_history: list) -> dict:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return {
            "reply": "خطأ في الإعداد: يرجى إضافة GEMINI_API_KEY داخل ملف .env أولاً.",
            "tool_logs": [],
        }

    client = genai.Client(api_key=api_key)

    tools_list = [
        search_courses_and_sections,
        check_student_status_and_clash,
        create_approval_request,
    ]

    contents = []
    for msg in chat_history:
        role = "user" if msg["role"] == "user" else "model"
        contents.append(types.Content(role=role, parts=[types.Part.from_text(text=msg["content"])]))
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_message)]))

    tool_logs = []

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        tools=tools_list,
        temperature=0.2,
    )

    response = client.models.generate_content(
        model="gemini-2.5-flash",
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
            fn_args = dict(fc.args)

            if fn_name == "search_courses_and_sections":
                result = search_courses_and_sections(**fn_args)
            elif fn_name == "check_student_status_and_clash":
                result = check_student_status_and_clash(**fn_args)
            elif fn_name == "create_approval_request":
                result = create_approval_request(**fn_args)
            else:
                result = {"error": f"Unknown tool: {fn_name}"}

            tool_logs.append({"tool": fn_name, "args": fn_args, "output": result})
            tool_response_parts.append(
                types.Part.from_function_response(name=fn_name, response={"result": result})
            )

        contents.append(types.Content(role="user", parts=tool_response_parts))
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=contents,
            config=config,
        )

    final_text = response.text if response.text else "تمت معالجة طلبك."
    return {"reply": final_text, "tool_logs": tool_logs}
