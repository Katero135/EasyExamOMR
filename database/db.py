"""Kết nối cơ sở dữ liệu.

- Có biến môi trường DATABASE_URL (vd chuỗi kết nối Supabase) → dùng PostgreSQL. Đây là chế độ khi chạy trên Vercel,
  vì Vercel không có ổ đĩa lưu lâu dài.
- Không có → dùng file SQLite omr_system.db như cũ (chạy trên máy).

Code trong app.py viết một kiểu (dấu ? cho tham số, row["cột"] hoặc row[0], cur.lastrowid) cho cả hai.
"""
import os
import re
import sqlite3

DB_PATH = os.environ.get("SQLITE_PATH", "omr_system.db")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
IS_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))


# ---------------------------------------------------------------- PostgreSQL
class Row(dict):
    """Dòng kết quả đọc được cả row["tên_cột"] lẫn row[0], giống sqlite3.Row."""
    __slots__ = ("_values",)

    def __init__(self, names, values):
        super().__init__(zip(names, values))
        self._values = values

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return dict.__getitem__(self, key)


def _row_factory(cursor):
    names = [c.name for c in (cursor.description or [])]
    return lambda values: Row(names, values)


_INSERT = re.compile(r"^\s*INSERT\s+INTO\s+(\w+)", re.I)
_NO_ID = {"sessions"}  # bảng không có cột id


def _translate(sql):
    # psycopg dùng %s cho tham số và coi % là ký tự đặc biệt
    return sql.replace("%", "%%").replace("?", "%s")


class PgCursor:
    def __init__(self, cur):
        self._cur = cur
        self.lastrowid = None

    def execute(self, sql, params=()):
        q = _translate(sql)
        m = _INSERT.match(sql)
        want_id = m and m.group(1).lower() not in _NO_ID and "RETURNING" not in sql.upper()
        if want_id:
            q = q.rstrip().rstrip(";") + " RETURNING id"
        self._cur.execute(q, tuple(params))
        if want_id:
            self.lastrowid = self._cur.fetchone()[0]
        return self

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()


class PgConnection:
    def __init__(self):
        import psycopg
        # prepare_threshold=None: bắt buộc khi đi qua bộ gộp kết nối (pooler) của Supabase
        self._conn = psycopg.connect(DATABASE_URL, prepare_threshold=None, row_factory=_row_factory, connect_timeout=10)

    def cursor(self):
        return PgCursor(self._conn.cursor())

    def execute(self, sql, params=()):
        return self.cursor().execute(sql, params)

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


# ---------------------------------------------------------------- chung
def get_db():
    if IS_POSTGRES:
        return PgConnection()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def table_columns(conn, table):
    """Danh sách tên cột của một bảng (thay cho PRAGMA table_info chỉ có ở SQLite)."""
    if IS_POSTGRES:
        rows = conn.execute("SELECT column_name FROM information_schema.columns WHERE table_name = ?", (table,)).fetchall()
        return [r[0] for r in rows]
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]


# Lược đồ đầy đủ cho PostgreSQL (đã gồm mọi cột mà các hàm migrate_* trong app.py bổ sung cho SQLite cũ).
# DOUBLE PRECISION thay cho REAL: REAL của Postgres chỉ 4 byte → 6.45 thành 6.4499998 và làm tròn điểm sai.
PG_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    password TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT DEFAULT 'Giảng viên',
    academic_rank TEXT DEFAULT '',
    degree TEXT DEFAULT 'ThS',
    email TEXT DEFAULT '',
    department TEXT DEFAULT 'Khoa Khí tượng, Thuỷ văn và Tài nguyên nước'
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS classes (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    subject TEXT NOT NULL,
    academic_year TEXT DEFAULT '2025-2026',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    owner TEXT,
    credits TEXT DEFAULT '',
    lecturer TEXT DEFAULT '',
    weight_process DOUBLE PRECISION DEFAULT 0.3,
    weight_exam DOUBLE PRECISION DEFAULT 0.7
);
CREATE TABLE IF NOT EXISTS students (
    id SERIAL PRIMARY KEY,
    class_id INTEGER REFERENCES classes(id) ON DELETE CASCADE,
    stt INTEGER,
    student_code TEXT NOT NULL,
    full_name TEXT NOT NULL,
    process_score DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS exams (
    id SERIAL PRIMARY KEY,
    title TEXT NOT NULL,
    subject TEXT NOT NULL,
    num_questions INTEGER DEFAULT 40,
    raw_text TEXT NOT NULL,
    owner TEXT
);
CREATE TABLE IF NOT EXISTS exam_variants (
    id SERIAL PRIMARY KEY,
    exam_id INTEGER REFERENCES exams(id) ON DELETE CASCADE,
    variant_code TEXT NOT NULL,
    answer_key TEXT NOT NULL,
    docx_path TEXT
);
CREATE TABLE IF NOT EXISTS class_assigned_exams (
    id SERIAL PRIMARY KEY,
    class_id INTEGER REFERENCES classes(id) ON DELETE CASCADE,
    exam_id INTEGER REFERENCES exams(id) ON DELETE CASCADE,
    assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS results (
    id SERIAL PRIMARY KEY,
    class_id INTEGER REFERENCES classes(id) ON DELETE CASCADE,
    student_code TEXT NOT NULL,
    variant_code TEXT,
    score DOUBLE PRECISION,
    total_correct INTEGER,
    scanned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    answers TEXT,
    image_path TEXT
);
CREATE INDEX IF NOT EXISTS idx_students_class ON students(class_id);
CREATE INDEX IF NOT EXISTS idx_results_class ON results(class_id, student_code);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(username);
"""


def init_db():
    conn = get_db()
    if IS_POSTGRES:
        # Bật khoá RLS cho mọi bảng: chặn truy cập qua API công khai của Supabase.
        # Ứng dụng kết nối bằng tài khoản chủ CSDL nên không bị ảnh hưởng.
        rls = "".join(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;" for t in (
            "users", "sessions", "classes", "students", "exams", "exam_variants", "class_assigned_exams", "results"))
        conn._conn.execute(PG_SCHEMA + rls)
        conn.commit()
        conn.close()
        return

    cursor = conn.cursor()

    # 1. Bảng User
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        full_name TEXT NOT NULL,
        role TEXT DEFAULT 'Giảng viên'
    )""")
    # Không tạo sẵn tài khoản nào — giảng viên tự đăng ký ở trang đăng nhập.

    # 2. Bảng Lớp học
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS classes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        subject TEXT NOT NULL,
        academic_year TEXT DEFAULT '2025-2026',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")

    # 3. Bảng Sinh viên
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS students (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        class_id INTEGER,
        stt INTEGER,
        student_code TEXT NOT NULL,
        full_name TEXT NOT NULL,
        FOREIGN KEY(class_id) REFERENCES classes(id) ON DELETE CASCADE
    )""")

    # 4. Bảng Đề thi gốc
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS exams (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        subject TEXT NOT NULL,
        num_questions INTEGER DEFAULT 40,
        raw_text TEXT NOT NULL
    )""")

    # 5. Bảng Các mã đề hoán vị (Variants: 101, 102, ...)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS exam_variants (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        exam_id INTEGER,
        variant_code TEXT NOT NULL,
        answer_key TEXT NOT NULL,
        docx_path TEXT,
        FOREIGN KEY(exam_id) REFERENCES exams(id) ON DELETE CASCADE
    )""")

    # 6. Bảng Gán đề thi cho lớp
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS class_assigned_exams (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        class_id INTEGER,
        exam_id INTEGER,
        assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(class_id) REFERENCES classes(id) ON DELETE CASCADE,
        FOREIGN KEY(exam_id) REFERENCES exams(id) ON DELETE CASCADE
    )""")

    # 7. Bảng Kết quả thi OMR
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        class_id INTEGER,
        student_code TEXT NOT NULL,
        variant_code TEXT,
        score REAL,
        total_correct INTEGER,
        scanned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(class_id) REFERENCES classes(id) ON DELETE CASCADE
    )""")

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
