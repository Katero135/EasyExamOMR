import io
import os
import re
import time
import shutil
import json
import uuid
import secrets
import base64
import tempfile
from urllib.parse import quote
import cv2
import openpyxl
from fastapi import FastAPI, Request, UploadFile, File, Form, Response
from fastapi.responses import HTMLResponse, FileResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel


from database.db import init_db, get_db, table_columns
from core.exam_parser import (
   parse_raw_exam_text,
   generate_formatted_docx,
   generate_custom_answer_sheet,
   build_variant_preview_data
)
from core.omr_engine import read_sheet, grade, OMRError
from core.security import hash_password, verify_password, is_hashed
from core.gradebook import (
   parse_class_workbook, StudentExcelError, build_gradebook,
   final_score, letter_grade, summarize, DEFAULT_WEIGHTS,
)


app = FastAPI(title="EasyExam OMR System")
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


def asset(path: str) -> str:
   """Gắn thời điểm sửa file vào đường dẫn (vd app.js?v=1731...) để trình duyệt luôn tải bản mới nhất."""
   try:
       return f"{path}?v={int(os.path.getmtime(path.lstrip('/')))}"
   except OSError:
       return path


templates.env.globals["asset"] = asset


init_db()
# Thư mục tạm cho file chỉ dùng trong lúc xử lý (Vercel chỉ cho ghi vào /tmp)
TMP_DIR = tempfile.gettempdir()


# Tự động cập nhật các cột mới cho bảng users nếu chưa có trong DB cũ
def migrate_users_table():
   conn = get_db()
   cur = conn.cursor()
   cols = table_columns(conn, 'users')
   if "academic_rank" not in cols:
       cur.execute("ALTER TABLE users ADD COLUMN academic_rank TEXT DEFAULT ''")
   if "degree" not in cols:
       cur.execute("ALTER TABLE users ADD COLUMN degree TEXT DEFAULT 'ThS'")
   if "email" not in cols:
       cur.execute("ALTER TABLE users ADD COLUMN email TEXT DEFAULT ''")
   if "department" not in cols:
       cur.execute("ALTER TABLE users ADD COLUMN department TEXT DEFAULT 'Khoa Khí tượng, Thuỷ văn và Tài nguyên nước'")
   conn.commit()
   conn.close()


def migrate_plain_passwords():
   """Mã hoá các mật khẩu cũ còn lưu dạng chữ thường (chạy một lần, mật khẩu đăng nhập không đổi)."""
   conn = get_db()
   rows = conn.execute("SELECT id, password FROM users").fetchall()
   for r in rows:
       if not is_hashed(r["password"]):
           conn.execute("UPDATE users SET password = ? WHERE id = ?", (hash_password((r["password"] or "").strip()), r["id"]))
   conn.commit()
   conn.close()


def migrate_ownership():
   """Bảng phiên đăng nhập + cột 'owner' cho lớp và đề (mỗi giảng viên chỉ thấy dữ liệu của mình)."""
   conn = get_db()
   conn.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, username TEXT NOT NULL, expires_at REAL NOT NULL)")
   for table in ("classes", "exams"):
       cols = table_columns(conn, table)
       if "owner" not in cols:
           conn.execute(f"ALTER TABLE {table} ADD COLUMN owner TEXT")
   # Dữ liệu tạo trước khi có phân quyền → giao cho tài khoản đầu tiên của hệ thống
   first = conn.execute("SELECT username FROM users ORDER BY id LIMIT 1").fetchone()
   if first:
       for table in ("classes", "exams"):
           conn.execute(f"UPDATE {table} SET owner = ? WHERE owner IS NULL", (first["username"],))
   conn.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
   conn.commit()
   conn.close()


def migrate_gradebook():
   """Thông tin học phần (số tín chỉ, giảng viên, trọng số điểm) và điểm quá trình của sinh viên."""
   conn = get_db()
   cols = table_columns(conn, 'classes')
   for name, decl in (("credits", "TEXT DEFAULT ''"), ("lecturer", "TEXT DEFAULT ''"),
                      ("weight_process", "REAL DEFAULT 0.3"), ("weight_exam", "REAL DEFAULT 0.7")):
       if name not in cols:
           conn.execute(f"ALTER TABLE classes ADD COLUMN {name} {decl}")
   if "process_score" not in table_columns(conn, 'students'):
       conn.execute("ALTER TABLE students ADD COLUMN process_score REAL")
   conn.commit()
   conn.close()


migrate_users_table()
migrate_plain_passwords()
migrate_ownership()
migrate_gradebook()


# ==================== PHIÊN ĐĂNG NHẬP & PHÂN QUYỀN ====================
SESSION_DAYS = 7
PUBLIC_API = {"/api/login", "/api/register", "/api/logout"}


def _is_https(request: Request) -> bool:
   proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
   return request.url.scheme == "https" or proto == "https"


def start_session(request: Request, response: Response, username: str):
   """Cookie chỉ chứa một mã ngẫu nhiên; tên tài khoản nằm ở máy chủ nên không giả mạo được."""
   token = secrets.token_urlsafe(32)
   conn = get_db()
   conn.execute("INSERT INTO sessions (token, username, expires_at) VALUES (?, ?, ?)",
                (token, username, time.time() + SESSION_DAYS * 86400))
   conn.commit()
   conn.close()
   response.set_cookie(key="user_session", value=token, max_age=SESSION_DAYS * 86400,
                       httponly=True, samesite="lax", secure=_is_https(request))


def session_user(request: Request) -> str | None:
   token = request.cookies.get("user_session")
   if not token:
       return None
   conn = get_db()
   row = conn.execute("SELECT username FROM sessions WHERE token = ? AND expires_at > ?", (token, time.time())).fetchone()
   conn.close()
   return row["username"] if row else None


@app.middleware("http")
async def require_login(request: Request, call_next):
   path = request.url.path
   if path.startswith("/static/uploads/") and not path.startswith("/static/uploads/graded/"):
       # Đề, phiếu, file Excel chỉ tải qua API có kiểm tra chủ sở hữu
       return JSONResponse({"status": "error", "message": "Không tìm thấy file."}, status_code=404)
   protected = (path.startswith("/api/") and path not in PUBLIC_API) or path.startswith("/download/") \
       or path.startswith("/static/uploads/")
   if protected:
       user = await run_in_threadpool(session_user, request)
       if not user:
           return JSONResponse({"status": "error", "message": "Chưa đăng nhập hoặc phiên đã hết hạn."}, status_code=401)
       request.state.user = user
   return await call_next(request)


def _own_class(conn, class_id, user):
   return conn.execute("SELECT * FROM classes WHERE id = ? AND owner = ?", (class_id, user)).fetchone()


def _own_exam(conn, exam_id, user):
   return conn.execute("SELECT * FROM exams WHERE id = ? AND owner = ?", (exam_id, user)).fetchone()


def _not_found(message):
   return JSONResponse({"status": "error", "message": message}, status_code=404)


# ==================== PYDANTIC SCHEMAS ====================
class LoginInput(BaseModel):
   username: str
   password: str


class RegisterInput(BaseModel):
   username: str
   password: str
   raw_name: str
   academic_rank: str | None = ""
   degree: str | None = "ThS"
   email: str | None = ""
   department: str | None = "Khoa Khí tượng, Thuỷ văn và Tài nguyên nước"


class ProfileUpdateInput(BaseModel):
   raw_name: str
   academic_rank: str | None = ""
   degree: str | None = "ThS"
   email: str | None = ""
   department: str


class PasswordChangeInput(BaseModel):
   old_password: str
   new_password: str


class ExamInput(BaseModel):
   subject: str
   title: str
   variant_codes: list[str]
   raw_text: str


class ExamUpdateInput(BaseModel):
   raw_text: str


class ClassUpdateInput(BaseModel):
   name: str
   subject: str
   academic_year: str
   credits: str | None = None
   lecturer: str | None = None
   weight_process: float | None = None
   weight_exam: float | None = None


class AssignClassesInput(BaseModel):
   exam_id: int
   class_ids: list[int]


class StudentUpdateInput(BaseModel):
   full_name: str
   student_code: str
   variant_code: str | None = None
   score: float | None = None
   process_score: float | None = None


# ==================== FAVICON ====================
@app.get('/favicon.ico', include_in_schema=False)
async def favicon():
   if os.path.exists("static/E.png"):
       return FileResponse("static/E.png", media_type="image/png")
   return Response(content=b"", media_type="image/x-icon")


@app.get('/apple-touch-icon.png', include_in_schema=False)
@app.get('/apple-touch-icon-precomposed.png', include_in_schema=False)
async def touch_icon():
   if os.path.exists("static/E.png"):
       return FileResponse("static/E.png", media_type="image/png")
   return Response(content=b"", media_type="image/x-icon")


# ==================== WEB ROUTING ====================
@app.get("/", response_class=HTMLResponse)
async def root():
   return RedirectResponse(url="/login")


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
   if session_user(request):
       return RedirectResponse(url="/dashboard")
   return templates.TemplateResponse(request=request, name="login.html")


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard_page(request: Request):
   if not session_user(request):
       return RedirectResponse(url="/login")
   return templates.TemplateResponse(request=request, name="index.html")


# ==================== AUTH & USER APIs ====================
@app.post("/api/login")
async def api_login(data: LoginInput, request: Request, response: Response):
   conn = get_db()
   user = conn.execute("SELECT * FROM users WHERE username = ?", (data.username.strip().lower(),)).fetchone()
   conn.close()
   if user and verify_password(data.password.strip(), user["password"]):
       start_session(request, response, user["username"])
       return {
           "status": "success",
           "username": user["username"],
           "full_name": user["full_name"],
           "role": user["role"] or "Giảng viên"
       }
   return {"status": "error", "message": "Tài khoản hoặc mật khẩu không chính xác!"}


@app.post("/api/register")
async def api_register(data: RegisterInput, request: Request, response: Response):
   username = data.username.strip().lower()
   raw_name = data.raw_name.strip()
   password = data.password.strip()


   if not username or not password or not raw_name:
       return {"status": "error", "message": "Vui lòng điền đầy đủ các thông tin bắt buộc!"}


   # Ghép chuẩn danh xưng học thuật
   prefixes = []
   if data.academic_rank and data.academic_rank.strip():
       rank = data.academic_rank.strip()
       if not rank.endswith('.'):
           rank += '.'
       prefixes.append(rank)
   if data.degree and data.degree.strip():
       deg = data.degree.strip()
       if not deg.endswith('.'):
           deg += '.'
       prefixes.append(deg)


   full_title_name = f"{''.join(prefixes)} {raw_name}" if prefixes else raw_name


   conn = get_db()
   cur = conn.cursor()
   existing = cur.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
   if existing:
       conn.close()
       return {"status": "error", "message": "Tên tài khoản này đã tồn tại trên hệ thống!"}


   cur.execute("""
       INSERT INTO users (username, password, full_name, role, academic_rank, degree, email, department)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?)
   """, (
       username,
       hash_password(password),
       full_title_name,
       "Giảng viên",
       data.academic_rank or "",
       data.degree or "ThS",
       data.email or f"{username}@hcmunre.edu.vn",
       data.department or "Khoa Khí tượng, Thuỷ văn và Tài nguyên nước"
   ))
   conn.commit()
   conn.close()


   start_session(request, response, username)
   return {"status": "success", "username": username, "full_name": full_title_name}


@app.post("/api/logout")
async def api_logout(request: Request, response: Response):
   token = request.cookies.get("user_session")
   if token:
       conn = get_db()
       conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
       conn.commit()
       conn.close()
   response.delete_cookie(key="user_session")
   return {"status": "success"}


@app.get("/api/user/profile")
async def get_user_profile(request: Request):
   username = request.state.user

   conn = get_db()
   user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
   total_classes = conn.execute("SELECT COUNT(*) FROM classes WHERE owner = ?", (username,)).fetchone()[0]
   total_exams = conn.execute("SELECT COUNT(*) FROM exams WHERE owner = ?", (username,)).fetchone()[0]
   total_graded = conn.execute("""SELECT COUNT(*) FROM results r JOIN classes c ON c.id = r.class_id
       WHERE r.score IS NOT NULL AND c.owner = ?""", (username,)).fetchone()[0]
   conn.close()


   if not user:
       return {"status": "error", "message": "Không tìm thấy thông tin tài khoản!"}


   user_dict = dict(user)
   academic_title = user_dict.get("degree") or "ThS"
   if user_dict.get("academic_rank"):
       academic_title = f"{user_dict.get('academic_rank')}.{academic_title}"


   return {
       "status": "success",
       "username": user_dict["username"],
       "full_name": user_dict["full_name"],
       "role": user_dict.get("role") or "Giảng viên",
       "department": user_dict.get("department") or "Khoa Khí tượng, Thuỷ văn và Tài nguyên nước",
       "academic_title": academic_title,
       "email": user_dict.get("email") or f"{user_dict['username']}@hcmunre.edu.vn",
       "stats": {
           "total_classes": total_classes,
           "total_exams": total_exams,
           "total_graded": total_graded
       }
   }


@app.put("/api/user/profile")
async def update_user_profile(payload: ProfileUpdateInput, request: Request):
   username = request.state.user


   raw_name = payload.raw_name.strip()
   if not raw_name:
       return {"status": "error", "message": "Họ và tên không được để trống!"}


   prefixes = []
   if payload.academic_rank and payload.academic_rank.strip():
       rank = payload.academic_rank.strip()
       if not rank.endswith('.'):
           rank += '.'
       prefixes.append(rank)
   if payload.degree and payload.degree.strip():
       deg = payload.degree.strip()
       if not deg.endswith('.'):
           deg += '.'
       prefixes.append(deg)


   full_title_name = f"{''.join(prefixes)} {raw_name}" if prefixes else raw_name


   conn = get_db()
   cur = conn.cursor()
   cur.execute("""
       UPDATE users
       SET full_name = ?, academic_rank = ?, degree = ?, email = ?, department = ?
       WHERE username = ?
   """, (
       full_title_name,
       payload.academic_rank or "",
       payload.degree or "ThS",
       payload.email or f"{username}@hcmunre.edu.vn",
       payload.department,
       username
   ))
   conn.commit()
   conn.close()


   return {
       "status": "success",
       "full_name": full_title_name,
       "department": payload.department
   }


@app.delete("/api/user/profile")
async def delete_user_account(request: Request, response: Response):
   username = request.state.user


   conn = get_db()
   cur = conn.cursor()
   # Xoá cả lớp, sinh viên, điểm, đề của giảng viên này — nếu sau này có người đăng ký trùng tên
   # tài khoản thì cũng không "thừa kế" được dữ liệu cũ.
   class_ids = [r["id"] for r in cur.execute("SELECT id FROM classes WHERE owner = ?", (username,)).fetchall()]
   exam_ids = [r["id"] for r in cur.execute("SELECT id FROM exams WHERE owner = ?", (username,)).fetchall()]
   for cid in class_ids:
       for table in ("students", "results", "class_assigned_exams"):
           cur.execute(f"DELETE FROM {table} WHERE class_id = ?", (cid,))
   for eid in exam_ids:
       cur.execute("DELETE FROM exam_variants WHERE exam_id = ?", (eid,))
       cur.execute("DELETE FROM class_assigned_exams WHERE exam_id = ?", (eid,))
   cur.execute("DELETE FROM classes WHERE owner = ?", (username,))
   cur.execute("DELETE FROM exams WHERE owner = ?", (username,))
   cur.execute("DELETE FROM sessions WHERE username = ?", (username,))
   cur.execute("DELETE FROM users WHERE username = ?", (username,))
   conn.commit()
   conn.close()


   response.delete_cookie(key="user_session")
   return {"status": "success"}


@app.post("/api/user/change-password")
async def change_password(payload: PasswordChangeInput, request: Request):
   username = request.state.user


   conn = get_db()
   cur = conn.cursor()
   user = cur.execute("SELECT password FROM users WHERE username = ?", (username,)).fetchone()

   if not user or not verify_password(payload.old_password.strip(), user["password"]):
       conn.close()
       return {"status": "error", "message": "Mật khẩu hiện tại không chính xác!"}


   new_password = payload.new_password.strip()
   if not new_password:
       conn.close()
       return {"status": "error", "message": "Mật khẩu mới không được để trống!"}
   cur.execute("UPDATE users SET password = ? WHERE username = ?", (hash_password(new_password), username))
   # Đăng xuất mọi thiết bị khác, giữ lại phiên hiện tại
   cur.execute("DELETE FROM sessions WHERE username = ? AND token != ?", (username, request.cookies.get("user_session", "")))
   conn.commit()
   conn.close()
   return {"status": "success"}


# ==================== QUẢN LÝ LỚP HỌC ====================
def _weights(c):
   wp = c["weight_process"] if c["weight_process"] is not None else DEFAULT_WEIGHTS[0]
   we = c["weight_exam"] if c["weight_exam"] is not None else DEFAULT_WEIGHTS[1]
   return wp, we


def _class_students(conn, class_id):
   """Sinh viên + điểm thi (bảng results). Điểm thi chính là điểm chấm OMR hoặc nhập tay."""
   return conn.execute("""
       SELECT s.*, r.score, r.variant_code
       FROM students s
       LEFT JOIN results r ON s.student_code = r.student_code AND s.class_id = r.class_id
       WHERE s.class_id = ? ORDER BY s.stt ASC
   """, (class_id,)).fetchall()


@app.get("/api/classes")
async def get_classes(request: Request):
   conn = get_db()
   rows = conn.execute("""
       SELECT c.*, COUNT(s.id) as student_count
       FROM classes c
       LEFT JOIN students s ON c.id = s.class_id
       WHERE c.owner = ?
       GROUP BY c.id ORDER BY c.id DESC
   """, (request.state.user,)).fetchall()
   conn.close()
   return [dict(r) for r in rows]


@app.get("/api/classes/{class_id}")
async def get_class_detail(class_id: int, request: Request):
   conn = get_db()
   c = _own_class(conn, class_id, request.state.user)
   if not c:
       conn.close()
       return {"status": "error", "message": "Lớp không tồn tại!"}


   assigned = conn.execute("""
       SELECT e.id, e.title, e.subject, e.num_questions
       FROM class_assigned_exams cae
       JOIN exams e ON cae.exam_id = e.id
       WHERE cae.class_id = ?
   """, (class_id,)).fetchone()


   students = _class_students(conn, class_id)
   conn.close()

   wp, we = _weights(c)
   rows = []
   for s in students:
       d = dict(s)
       d["final_score"] = final_score(d.get("process_score"), d.get("score"), wp, we)
       d["letter"] = letter_grade(d["final_score"])
       d["passed"] = None if d["final_score"] is None else d["final_score"] >= 4
       rows.append(d)

   return {
       "id": c["id"],
       "name": c["name"],
       "subject": c["subject"],
       "academic_year": c["academic_year"],
       "credits": c["credits"] or "",
       "lecturer": c["lecturer"] or "",
       "weight_process": wp,
       "weight_exam": we,
       "assigned_exam": dict(assigned) if assigned else None,
       "summary": summarize([r["final_score"] for r in rows]),
       "students": rows
   }


@app.put("/api/classes/{class_id}")
async def update_class(class_id: int, payload: ClassUpdateInput, request: Request):
   conn = get_db()
   if not _own_class(conn, class_id, request.state.user):
       conn.close()
       return _not_found("Lớp không tồn tại!")
   conn.execute(
       "UPDATE classes SET name = ?, subject = ?, academic_year = ? WHERE id = ?",
       (payload.name, payload.subject, payload.academic_year, class_id)
   )
   extra = {k: v for k, v in (("credits", payload.credits), ("lecturer", payload.lecturer),
                              ("weight_process", payload.weight_process), ("weight_exam", payload.weight_exam))
            if v is not None}
   for k in ("weight_process", "weight_exam"):
       if k in extra and not (0 <= extra[k] <= 1):
           conn.close()
           return {"status": "error", "message": "Trọng số điểm phải nằm trong khoảng 0 – 1 (vd 0.3 và 0.7)."}
   for k, v in extra.items():
       conn.execute(f"UPDATE classes SET {k} = ? WHERE id = ?", (v, class_id))
   conn.commit()
   conn.close()
   return {"status": "success"}


@app.delete("/api/classes/{class_id}")
async def delete_class(class_id: int, request: Request):
   conn = get_db()
   if not _own_class(conn, class_id, request.state.user):
       conn.close()
       return _not_found("Lớp không tồn tại!")
   conn.execute("DELETE FROM classes WHERE id = ?", (class_id,))
   conn.execute("DELETE FROM students WHERE class_id = ?", (class_id,))
   conn.execute("DELETE FROM results WHERE class_id = ?", (class_id,))
   conn.execute("DELETE FROM class_assigned_exams WHERE class_id = ?", (class_id,))
   conn.commit()
   conn.close()
   return {"status": "success"}


@app.put("/api/students/{student_id}")
async def update_student_info(student_id: int, payload: StudentUpdateInput, request: Request):
   conn = get_db()
   cur = conn.cursor()

   st = cur.execute("""SELECT s.* FROM students s JOIN classes c ON c.id = s.class_id
       WHERE s.id = ? AND c.owner = ?""", (student_id, request.state.user)).fetchone()
   if not st:
       conn.close()
       return {"status": "error", "message": "Không tìm thấy sinh viên!"}


   class_id = st["class_id"]
   old_code = st["student_code"]


   cur.execute("""
       UPDATE students
       SET full_name = ?, student_code = ?, process_score = ?
       WHERE id = ?
   """, (payload.full_name, payload.student_code, payload.process_score, student_id))
   if payload.student_code != old_code:
       cur.execute("UPDATE results SET student_code = ? WHERE class_id = ? AND student_code = ?",
                   (payload.student_code, class_id, old_code))


   if payload.score is not None or payload.variant_code:
       cur.execute("DELETE FROM results WHERE class_id = ? AND student_code = ?", (class_id, payload.student_code))
       cur.execute("""
           INSERT INTO results (class_id, student_code, variant_code, score, total_correct)
           VALUES (?, ?, ?, ?, ?)
       """, (class_id, payload.student_code, payload.variant_code or "", payload.score, 0))


   conn.commit()
   conn.close()
   return {"status": "success"}


@app.get("/api/classes/{class_id}/export")
async def export_class_excel(class_id: int, request: Request):
   """Bảng điểm học phần theo mẫu của khoa: có công thức tổng kết, điểm chữ, đếm đạt / không đạt, ngày tháng."""
   conn = get_db()
   c = _own_class(conn, class_id, request.state.user)
   if not c:
       conn.close()
       return _not_found("Lớp không tồn tại!")
   students = _class_students(conn, class_id)
   me = conn.execute("SELECT full_name FROM users WHERE username = ?", (request.state.user,)).fetchone()
   conn.close()

   sem, _, year = (c["academic_year"] or "").partition(" - Năm học ")
   wp, we = _weights(c)
   info = {
       "subject": c["subject"], "class_name": c["name"], "credits": c["credits"] or "",
       "semester": sem.strip(), "academic_year": year.strip(),
       "lecturer": c["lecturer"] or (me["full_name"] if me else ""),
       "weight_process": wp, "weight_exam": we,
   }
   rows = [{"stt": s["stt"], "mssv": s["student_code"], "full_name": s["full_name"],
            "process": s["process_score"], "exam": s["score"]} for s in students]
   data = await run_in_threadpool(build_gradebook, "static/Mau_DSLop.xlsx", info, rows)
   export_filename = f"Bang_diem_{c['name']}.xlsx".replace(" ", "_").replace("/", "-")
   return Response(
       content=data,
       media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
       headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(export_filename)}"},
   )


@app.post("/api/upload-class-excel")
async def upload_class_excel(request: Request, file: UploadFile = File(...)):
   # Tên file tạm ngẫu nhiên (không dùng tên người dùng gửi lên) và xoá ngay sau khi đọc
   temp_path = os.path.join(TMP_DIR, f"{uuid.uuid4().hex}.xlsx")
   with open(temp_path, "wb") as b:
       shutil.copyfileobj(file.file, b)
   try:
       data = await run_in_threadpool(parse_class_workbook, temp_path)
   except StudentExcelError as e:
       return {"status": "error", "message": str(e)}
   except Exception:
       return {"status": "error", "message": "Không đọc được file Excel. Hãy dùng file .xlsx theo đúng mẫu."}
   finally:
       os.remove(temp_path)

   conn = get_db()
   cur = conn.cursor()
   created = []
   for k in data["classes"]:
       cur.execute("""INSERT INTO classes (name, subject, academic_year, owner, credits, lecturer, weight_process, weight_exam)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                   (k["class_name"], k["subject"], k["semester_label"], request.state.user,
                    k["credits"], k["lecturer"], k["weight_process"], k["weight_exam"]))
       class_id = cur.lastrowid
       for s in k["students"]:
           cur.execute("INSERT INTO students (class_id, stt, student_code, full_name, process_score) VALUES (?, ?, ?, ?, ?)",
                       (class_id, s["stt"], s["mssv"], s["full_name"], s["process"]))
           if s["exam"] is not None:  # file đã có điểm thi → lưu luôn
               cur.execute("INSERT INTO results (class_id, student_code, variant_code, score, total_correct) VALUES (?, ?, '', ?, 0)",
                           (class_id, s["mssv"], s["exam"]))
       created.append({"id": class_id, "name": k["class_name"], "students": len(k["students"])})
   conn.commit()
   conn.close()
   return {"status": "success", "class_id": created[0]["id"], "classes": created, "skipped": data["skipped"]}


# ==================== QUẢN LÝ ĐỀ THI ====================
@app.post("/api/create-variants-exam")
async def create_exam_variants(payload: ExamInput, request: Request):
   questions = parse_raw_exam_text(payload.raw_text)
   if not questions:
       return {"status": "error", "message": "Không nhận diện được câu hỏi nào từ text!"}


   conn = get_db()
   cur = conn.cursor()
   cur.execute("INSERT INTO exams (title, subject, num_questions, raw_text, owner) VALUES (?, ?, ?, ?, ?)",
               (payload.title, payload.subject, len(questions), payload.raw_text, request.state.user))
   exam_id = cur.lastrowid


   for raw_code in payload.variant_codes:
       code = raw_code.strip()[:3]
       if not code:
           continue
       # Gắn mã đề thi vào tên file để hai đề trùng môn/mã không ghi đè lên nhau
       out_filename = f"De_{payload.subject}_{code}__e{exam_id}.docx".replace(" ", "_").replace("/", "-")
       answer_key = generate_formatted_docx(questions, code, payload.subject, "Toàn bộ", io.BytesIO())
       cur.execute("INSERT INTO exam_variants (exam_id, variant_code, answer_key, docx_path) VALUES (?, ?, ?, ?)",
                   (exam_id, code, json.dumps(answer_key), out_filename))


   conn.commit()
   conn.close()
   return {"status": "success"}


@app.get("/api/exams")
async def get_exams(request: Request):
   conn = get_db()
   exams = conn.execute("SELECT * FROM exams WHERE owner = ? ORDER BY id DESC", (request.state.user,)).fetchall()
   result = []
   for e in exams:
       variants = conn.execute("SELECT variant_code, docx_path, answer_key FROM exam_variants WHERE exam_id = ?", (e["id"],)).fetchall()
       assigned_classes = conn.execute("""
           SELECT c.name FROM classes c
           JOIN class_assigned_exams cae ON c.id = cae.class_id
           WHERE cae.exam_id = ?
       """, (e["id"],)).fetchall()

       result.append({
           "id": e["id"],
           "title": e["title"],
           "subject": e["subject"],
           "num_questions": e["num_questions"],
           "variants": [
               {
                   "variant_code": v["variant_code"],
                   "docx_filename": v["docx_path"],
                   "answer_key": json.loads(v["answer_key"]) if v["answer_key"] else {}
               } for v in variants
           ],
           "assigned_classes": [c["name"] for c in assigned_classes]
       })
   conn.close()
   return result


@app.get("/api/exams/{exam_id}")
async def get_exam_detail(exam_id: int, request: Request):
   conn = get_db()
   exam = _own_exam(conn, exam_id, request.state.user)
   if not exam:
       conn.close()
       return {"status": "error", "message": "Không tìm thấy đề thi!"}


   variants = conn.execute("SELECT variant_code, docx_path, answer_key FROM exam_variants WHERE exam_id = ?", (exam_id,)).fetchall()
   assigned_classes = conn.execute("""
       SELECT c.name FROM classes c
       JOIN class_assigned_exams cae ON c.id = cae.class_id
       WHERE cae.exam_id = ?
   """, (exam_id,)).fetchall()
   conn.close()


   return {
       "id": exam["id"],
       "title": exam["title"],
       "subject": exam["subject"],
       "num_questions": exam["num_questions"],
       "raw_text": exam["raw_text"],
       "assigned_classes": [c["name"] for c in assigned_classes],
       "variants": [
           {
               "variant_code": v["variant_code"],
               "docx_filename": v["docx_path"],
               "answer_key": json.loads(v["answer_key"]) if v["answer_key"] else {}
           } for v in variants
       ]
   }


@app.put("/api/exams/{exam_id}")
async def update_exam_content(exam_id: int, payload: ExamUpdateInput, request: Request):
   questions = parse_raw_exam_text(payload.raw_text)
   if not questions:
       return {"status": "error", "message": "Không nhận diện được câu hỏi nào!"}


   conn = get_db()
   cur = conn.cursor()
   exam = _own_exam(conn, exam_id, request.state.user)
   if not exam:
       conn.close()
       return {"status": "error", "message": "Đề thi không tồn tại!"}


   cur.execute("UPDATE exams SET raw_text = ?, num_questions = ? WHERE id = ?",
               (payload.raw_text, len(questions), exam_id))


   assigned_classes = cur.execute("""
       SELECT c.name FROM classes c
       JOIN class_assigned_exams cae ON c.id = cae.class_id
       WHERE cae.exam_id = ?
   """, (exam_id,)).fetchall()
   class_label = ", ".join([c["name"] for c in assigned_classes]) if assigned_classes else "Toàn bộ"


   variants = cur.execute("SELECT variant_code, docx_path FROM exam_variants WHERE exam_id = ?", (exam_id,)).fetchall()
   for v in variants:
       code = v["variant_code"]
       answer_key = generate_formatted_docx(questions, code, exam['subject'], class_label, io.BytesIO())
       cur.execute("UPDATE exam_variants SET answer_key = ? WHERE exam_id = ? AND variant_code = ?",
                   (json.dumps(answer_key), exam_id, code))


   conn.commit()
   conn.close()
   return {"status": "success"}


@app.delete("/api/exams/{exam_id}")
async def delete_exam(exam_id: int, request: Request):
   conn = get_db()
   if not _own_exam(conn, exam_id, request.state.user):
       conn.close()
       return _not_found("Không tìm thấy đề thi!")
   conn.execute("DELETE FROM exams WHERE id = ?", (exam_id,))
   conn.execute("DELETE FROM exam_variants WHERE exam_id = ?", (exam_id,))
   conn.execute("DELETE FROM class_assigned_exams WHERE exam_id = ?", (exam_id,))
   conn.commit()
   conn.close()
   return {"status": "success"}


@app.get("/api/exams/{exam_id}/assigned-classes")
async def get_assigned_classes(exam_id: int, request: Request):
   conn = get_db()
   if not _own_exam(conn, exam_id, request.state.user):
       conn.close()
       return []
   rows = conn.execute("SELECT class_id FROM class_assigned_exams WHERE exam_id = ?", (exam_id,)).fetchall()
   conn.close()
   return [r["class_id"] for r in rows]


@app.post("/api/exams/assign-classes")
async def assign_exam_to_classes(payload: AssignClassesInput, request: Request):
   conn = get_db()
   cur = conn.cursor()
   if not _own_exam(conn, payload.exam_id, request.state.user):
       conn.close()
       return _not_found("Không tìm thấy đề thi!")

   cur.execute("DELETE FROM class_assigned_exams WHERE exam_id = ?", (payload.exam_id,))
   for cid in payload.class_ids:
       if not _own_class(conn, cid, request.state.user):
           continue
       cur.execute("INSERT INTO class_assigned_exams (class_id, exam_id) VALUES (?, ?)", (cid, payload.exam_id))

   assigned_classes = cur.execute("""
       SELECT c.name FROM classes c
       JOIN class_assigned_exams cae ON c.id = cae.class_id
       WHERE cae.exam_id = ?
   """, (payload.exam_id,)).fetchall()
   class_label = ", ".join([c["name"] for c in assigned_classes]) if assigned_classes else "Toàn bộ"


   exam = cur.execute("SELECT * FROM exams WHERE id = ?", (payload.exam_id,)).fetchone()
   if exam:
       questions = parse_raw_exam_text(exam["raw_text"])
       variants = cur.execute("SELECT variant_code, docx_path FROM exam_variants WHERE exam_id = ?", (payload.exam_id,)).fetchall()
       for v in variants:
           code = v["variant_code"]
           answer_key = generate_formatted_docx(questions, code, exam['subject'], class_label, io.BytesIO())
           cur.execute("UPDATE exam_variants SET answer_key = ? WHERE exam_id = ? AND variant_code = ?",
                       (json.dumps(answer_key), payload.exam_id, code))


   conn.commit()
   conn.close()
   return {"status": "success"}


@app.get("/api/exams/{exam_id}/download-sheet")
async def download_answer_sheet(exam_id: int, request: Request):
   conn = get_db()
   exam = _own_exam(conn, exam_id, request.state.user)
   conn.close()

   if not exam:
       return {"status": "error", "message": "Không tìm thấy đề thi!"}


   sheet_filename = f"Phieu_Tra_Loi_{exam['subject']}.pdf".replace(" ", "_").replace("/", "-")
   buf = io.BytesIO()
   await run_in_threadpool(generate_custom_answer_sheet, exam["subject"], buf, "template_sheet.pdf")
   return Response(
       content=buf.getvalue(),
       media_type="application/pdf",
       headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(sheet_filename)}"},
   )


@app.get("/api/exams/{exam_id}/variants/{variant_code}/preview")
async def preview_exam_variant(exam_id: int, variant_code: str, request: Request):
   conn = get_db()
   exam = _own_exam(conn, exam_id, request.state.user)
   assigned_classes = conn.execute("""
       SELECT c.name FROM classes c
       JOIN class_assigned_exams cae ON c.id = cae.class_id
       WHERE cae.exam_id = ?
   """, (exam_id,)).fetchall()
   conn.close()


   if not exam:
       return {"status": "error", "message": "Không tìm thấy đề thi!"}


   class_label = ", ".join([c["name"] for c in assigned_classes]) if assigned_classes else "Toàn bộ"
   questions = parse_raw_exam_text(exam["raw_text"])
   preview_items = build_variant_preview_data(questions, variant_code)


   return {
       "status": "success",
       "title": exam["title"],
       "subject": exam["subject"],
       "variant_code": variant_code,
       "class_label": class_label,
       "questions": preview_items
   }


# ==================== CHẤM BÀI THI OMR ====================
def _migrate_results_table():
    conn = get_db()
    cols = table_columns(conn, 'results')
    if "answers" not in cols:
        conn.execute("ALTER TABLE results ADD COLUMN answers TEXT")
    if "image_path" not in cols:
        conn.execute("ALTER TABLE results ADD COLUMN image_path TEXT")
    conn.commit()
    conn.close()


_migrate_results_table()


def _match_code(read_code: str, candidates: list[str]) -> str | None:
    """Khớp mã đọc được (có thể chứa '?') với danh sách mã. Chỉ trả về khi khớp DUY NHẤT."""
    read_code = (read_code or "").strip()
    if not read_code or set(read_code) == {"?"}:
        return None
    exact = [c for c in candidates if str(c).strip() == read_code]
    if exact:
        return exact[0]
    # Mã sinh viên trong danh sách có thể dài hơn 6 ô trên phiếu → so phần cuối
    def fits(c):
        c = str(c).strip()
        tail = c[-len(read_code):] if len(c) >= len(read_code) else None
        return tail is not None and all(r == "?" or r == t for r, t in zip(read_code, tail))
    hits = [c for c in candidates if fits(c)]
    return hits[0] if len(hits) == 1 else None


def _annotated_data_url(img, max_side=1400):
    h, w = img.shape[:2]
    k = max_side / max(h, w)
    if k < 1:
        img = cv2.resize(img, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 78])
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode() if ok else None


@app.post("/api/scan-and-grade")
async def scan_and_grade(
    request: Request,
    class_id: int = Form(...),
    sheet_image: UploadFile = File(...),
    student_code: str | None = Form(None),   # giảng viên chọn tay khi không nhận ra SBD
    variant_code: str | None = Form(None),   # giảng viên chọn tay khi không nhận ra mã đề
):
    ext = os.path.splitext(sheet_image.filename or "")[1].lower()
    if ext not in {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}:
        ext = ".jpg"
    scan_id = uuid.uuid4().hex   # 128 bit ngẫu nhiên → không đoán được đường dẫn ảnh
    temp_path = os.path.join(TMP_DIR, f"{scan_id}{ext}")
    with open(temp_path, "wb") as b:
        shutil.copyfileobj(sheet_image.file, b)

    conn = get_db()
    try:
        if not _own_class(conn, class_id, request.state.user):
            return {"status": "error", "message": "Lớp không tồn tại!"}
        assigned = conn.execute("""
            SELECT e.id, e.title, e.num_questions
            FROM class_assigned_exams cae JOIN exams e ON cae.exam_id = e.id
            WHERE cae.class_id = ?
        """, (class_id,)).fetchone()
        if not assigned:
            return {"status": "error", "message": "Lớp học này chưa được gán đề thi. Hãy gán đề trước khi chấm."}

        num_q = assigned["num_questions"]
        try:
            # Chạy ở luồng riêng để nhiều phiếu được chấm song song
            sheet = await run_in_threadpool(read_sheet, temp_path, num_q)
        except OMRError as e:
            return {"status": "error", "message": str(e)}
        finally:
            # Ảnh gốc không giữ lại trên máy chủ
            if os.path.exists(temp_path):
                os.remove(temp_path)

        # Ảnh đánh dấu kết quả gửi thẳng về trình duyệt để xem ngay, không lưu trên máy chủ
        image_url = await run_in_threadpool(_annotated_data_url, sheet.annotated)

        variants = {r["variant_code"]: r["answer_key"] for r in conn.execute(
            "SELECT variant_code, answer_key FROM exam_variants WHERE exam_id = ?", (assigned["id"],)).fetchall()}
        students = conn.execute("SELECT student_code, full_name FROM students WHERE class_id = ?", (class_id,)).fetchall()
        names = {str(s["student_code"]).strip(): s["full_name"] for s in students}

        matched_variant = variant_code if variant_code in variants else _match_code(sheet.variant, list(variants))
        matched_student = student_code if student_code in names else _match_code(sheet.student_id, list(names))

        base = {
            "read_student_id": sheet.student_id,
            "read_variant": sheet.variant,
            "warnings": sheet.warnings,
            "image_url": image_url,
            "variants": sorted(variants),
            "students": [{"code": c, "name": n} for c, n in sorted(names.items(), key=lambda x: x[1])],
            "scan_id": scan_id,
        }

        if not matched_variant:
            return {**base, "status": "needs_input", "missing": "variant",
                    "message": f"Không khớp được mã đề “{sheet.variant}” với các mã của bộ đề “{assigned['title']}”. Hãy chọn mã đề đúng."}

        answer_key = json.loads(variants[matched_variant])
        correct, score, details = grade(sheet.answers, answer_key, num_q)
        result = {
            **base,
            "variant_code": matched_variant,
            "correct_count": correct,
            "total_questions": num_q,
            "score": score,
            "details": details,
        }

        if not matched_student:
            return {**result, "status": "needs_input", "missing": "student",
                    "message": f"Không tìm thấy sinh viên có SBD “{sheet.student_id}” trong lớp. Hãy chọn sinh viên để lưu điểm."}

        conn.execute("DELETE FROM results WHERE class_id = ? AND student_code = ?", (class_id, matched_student))
        conn.execute("""
            INSERT INTO results (class_id, student_code, variant_code, score, total_correct, answers, image_path)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (class_id, matched_student, matched_variant, score, correct,
              json.dumps({str(k): v for k, v in sheet.answers.items()}), None))
        conn.commit()
        return {**result, "status": "success", "student_code": matched_student, "student_name": names[matched_student]}
    finally:
        conn.close()


@app.get("/download/{filename}")
async def download_doc(filename: str, request: Request):
   name = os.path.basename(filename)
   conn = get_db()
   v = conn.execute("""SELECT v.variant_code, e.id AS exam_id, e.subject, e.raw_text
       FROM exam_variants v JOIN exams e ON e.id = v.exam_id
       WHERE v.docx_path = ? AND e.owner = ?""", (name, request.state.user)).fetchone()
   if not v:
       conn.close()
       return _not_found("Không tìm thấy file.")
   assigned = conn.execute("""SELECT c.name FROM classes c JOIN class_assigned_exams cae ON c.id = cae.class_id
       WHERE cae.exam_id = ?""", (v["exam_id"],)).fetchall()
   conn.close()
   class_label = ", ".join(c["name"] for c in assigned) if assigned else "Toàn bộ"
   buf = io.BytesIO()
   await run_in_threadpool(generate_formatted_docx, parse_raw_exam_text(v["raw_text"]), v["variant_code"],
                           v["subject"], class_label, buf)
   nice_name = re.sub(r"__e\d+(?=\.docx$)", "", name)
   return Response(
       content=buf.getvalue(),
       media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
       headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nice_name)}"},
   )


if __name__ == "__main__":
   import uvicorn
   uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)