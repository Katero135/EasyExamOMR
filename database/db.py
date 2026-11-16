import sqlite3

DB_PATH = "omr_system.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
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