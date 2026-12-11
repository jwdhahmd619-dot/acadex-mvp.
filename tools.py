import os
import sqlite3
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

DB_PATH = "acadex.db"
OUTPUT_DIR = "outputs"


def _get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def search_courses_and_sections(keyword: str = "") -> dict:
    """يبحث في قاعدة البيانات عن المساقات والشُعب المتاحة، مواعيدها، وعدد المقاعد الشاغرة."""
    conn = _get_conn()
    cur = conn.cursor()
    q = f"%{keyword.strip()}%"
    cur.execute(
        """
        SELECT s.section_id, s.course_code, c.title, c.level, c.fee_jod,
               s.section_name, s.days_time, s.room, s.total_seats, s.available_seats
        FROM sections s
        JOIN courses c ON s.course_code = c.code
        WHERE c.title LIKE ? OR c.code LIKE ? OR s.section_name LIKE ? OR s.days_time LIKE ?
        """,
        (q, q, q, q),
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return {"matches_count": len(rows), "sections": rows}


def check_student_status_and_clash(student_code: str, target_section_id: int) -> dict:
    """يفحص حالة الطالب الافتراضي، نسبة التزامه، وتوفر المقاعد في الشعبة المستهدفة."""
    conn = _get_conn()
    cur = conn.cursor()

    cur.execute("SELECT * FROM students WHERE student_code = ?", (student_code.strip().upper(),))
    student = cur.fetchone()

    cur.execute(
        """
        SELECT s.*, c.title, c.fee_jod
        FROM sections s
        JOIN courses c ON s.course_code = c.code
        WHERE s.section_id = ?
        """,
        (target_section_id,),
    )
    section = cur.fetchone()
    conn.close()

    if not student:
        return {"ok": False, "reason": f"لم يتم العثور على الطالب {student_code} في السجل الافتراضي."}
    if not section:
        return {"ok": False, "reason": f"لم يتم العثور على الشعبة رقم {target_section_id}."}

    has_seat = section["available_seats"] > 0
    at_risk = student["attendance_rate"] < 75.0 or (
        student["total_assignments"] > 0
        and (student["completed_assignments"] / student["total_assignments"]) < 0.6
    )

    return {
        "ok": True,
        "student": dict(student),
        "section": dict(section),
        "seat_available": has_seat,
        "student_at_academic_risk": at_risk,
    }


def create_approval_request(
    request_type: str,
    student_code: str,
    section_id: int,
    proposed_fee_jod: float,
    summary_ar: str,
) -> dict:
    """ينشئ طلب موافقة بشرية معلقاً (PENDING) ليقرره مدير الأكاديمية قبل التنفيذ النهائي."""
    conn = _get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO approvals (request_type, student_code, section_id, proposed_fee_jod, summary_ar, status)
        VALUES (?, ?, ?, ?, ?, 'PENDING')
        """,
        (request_type, student_code.strip().upper(), section_id, float(proposed_fee_jod), summary_ar),
    )
    approval_id = cur.lastrowid
    conn.commit()
    conn.close()
    return {
        "approval_id": approval_id,
        "status": "PENDING",
        "message": f"تم إيقاف التنفيذ النهائي وإنشاء طلب الموافقة رقم #{approval_id} لمدير الأكاديمية.",
    }


def generate_enrollment_pdf(approval_id: int, student_code: str, section_info: dict, fee_jod: float) -> str:
    """يولّد ملف PDF حقيقي لإيصال التسجيل والجدول الدراسي بعد موافقة المدير."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    filename = f"acadex_receipt_approval_{approval_id}_{student_code}.pdf"
    filepath = os.path.join(OUTPUT_DIR, filename)

    c = canvas.Canvas(filepath, pagesize=A4)
    width, height = A4

    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, height - 60, "ACADEX - Official Enrollment & Schedule Confirmation")

    c.setFont("Helvetica", 11)
    lines = [
        f"Approval Reference ID: #{approval_id}",
        f"Issued At: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"Student ID (Synthetic): {student_code}",
        f"Course Code: {section_info.get('course_code', 'N/A')}",
        f"Course Title: {section_info.get('title', 'N/A')}",
        f"Section: {section_info.get('section_name', 'N/A')}",
        f"Schedule: {section_info.get('days_time', 'N/A')}",
        f"Room: {section_info.get('room', 'N/A')}",
        f"Approved Fee (JOD): {fee_jod:.2f}",
        "Status: APPROVED BY ADMIN & RECORDED IN DATABASE",
    ]

    y = height - 105
    for line in lines:
        c.drawString(50, y, line)
        y -= 24

    c.showPage()
    c.save()
    return filepath


def execute_approved_action(approval_id: int) -> dict:
    """ينفذ الإجراء الفعلي في قاعدة البيانات ويولّد ملف PDF بعد اعتماد المدير."""
    conn = _get_conn()
    cur = conn.cursor()

    cur.execute("SELECT * FROM approvals WHERE approval_id = ?", (approval_id,))
    appr = cur.fetchone()
    if not appr:
        conn.close()
        return {"ok": False, "error": "طلب الموافقة غير موجود."}

    if appr["status"] != "APPROVED":
        conn.close()
        return {"ok": False, "error": f"الطلب ليس معتمداً (الحالة الحالية: {appr['status']})."}

    section_id = appr["section_id"]
    student_code = appr["student_code"]

    cur.execute(
        """
        SELECT s.*, c.title
        FROM sections s
        JOIN courses c ON s.course_code = c.code
        WHERE s.section_id = ?
        """,
        (section_id,),
    )
    sec = cur.fetchone()
    if not sec or sec["available_seats"] <= 0:
        conn.close()
        return {"ok": False, "error": "لا توجد مقاعد شاغرة متبقية في الشعبة."}

    cur.execute(
        "UPDATE sections SET available_seats = available_seats - 1 WHERE section_id = ?",
        (section_id,),
    )
    cur.execute(
        "UPDATE students SET enrolled_section_id = ? WHERE student_code = ?",
        (section_id, student_code),
    )

    pdf_path = generate_enrollment_pdf(approval_id, student_code, dict(sec), appr["proposed_fee_jod"])

    cur.execute(
        """
        INSERT INTO enrollments (student_code, section_id, fee_jod, receipt_path)
        VALUES (?, ?, ?, ?)
        """,
        (student_code, section_id, appr["proposed_fee_jod"], pdf_path),
    )

    conn.commit()
    conn.close()
    return {
        "ok": True,
        "approval_id": approval_id,
        "student_code": student_code,
        "section_name": sec["section_name"],
        "remaining_seats": sec["available_seats"] - 1,
        "receipt_pdf": pdf_path,
    }