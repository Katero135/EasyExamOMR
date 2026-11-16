"""Bảng điểm học phần: đọc file Excel danh sách lớp, tính điểm, xuất lại Excel theo mẫu của khoa.

Quy tắc tính điểm (giống các công thức trong file mẫu):
  - Điểm tổng kết (hệ 10) = ROUND(Điểm QT × trọng số QT + Điểm thi × trọng số thi, 1)
    chỉ tính khi đã có điểm thi; ô Điểm QT để trống thì coi như 0 (như Excel).
  - Điểm chữ (hệ 4): < 4 → F, ≤ 4,9 → D, ≤ 5,4 → D+, ≤ 5,9 → C, ≤ 6,9 → C+, ≤ 7,9 → B, ≤ 8,4 → B+, còn lại A.
  - Đạt khi điểm tổng kết ≥ 4.
"""
import datetime
import io
import re
import unicodedata
import zipfile
from xml.sax.saxutils import escape
from copy import copy
from decimal import ROUND_HALF_UP, Decimal

import openpyxl
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font
from openpyxl.workbook.properties import CalcProperties

PASS_MARK = 4.0
DEFAULT_WEIGHTS = (0.3, 0.7)
LETTER_FORMULA = ('=IF(G{r}="","",IF(G{r}<4,"F",IF(G{r}<=4.9,"D",IF(G{r}<=5.4,"D+",IF(G{r}<=5.9,"C",'
                  'IF(G{r}<=6.9,"C+",IF(G{r}<=7.9,"B",IF(G{r}<=8.4,"B+","A"))))))))')


class StudentExcelError(ValueError):
    """File danh sách lớp chưa điền đủ — thông điệp hiển thị thẳng cho giảng viên."""


# --------------------------------------------------------------------------- #
# Tính điểm
# --------------------------------------------------------------------------- #
def _num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _dec(x) -> Decimal:
    return Decimal(repr(float(x)))


def round1(x) -> float:
    """Làm tròn 1 chữ số như hàm ROUND của Excel (5 thì làm tròn lên)."""
    d = x if isinstance(x, Decimal) else _dec(x)
    return float(d.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def final_score(process, exam, w_process=DEFAULT_WEIGHTS[0], w_exam=DEFAULT_WEIGHTS[1]):
    exam = _num(exam)
    if exam is None:
        return None
    # Tính bằng số thập phân chính xác: 7,5×0,3 + 6×0,7 = 6,45 → 6,5 (số thực máy tính sẽ ra 6,4499… → 6,4)
    total = _dec(_num(process) or 0) * _dec(w_process) + _dec(exam) * _dec(w_exam)
    return round1(total)


def letter_grade(score):
    if score is None:
        return None
    for limit, letter in ((4, None), (4.9, "D"), (5.4, "D+"), (5.9, "C"), (6.9, "C+"), (7.9, "B"), (8.4, "B+")):
        if letter is None and score < limit:
            return "F"
        if letter and score <= limit:
            return letter
    return "A"


def summarize(finals):
    graded = [f for f in finals if f is not None]
    passed = sum(1 for f in graded if f >= PASS_MARK)
    return {
        "total": len(finals),
        "graded": len(graded),
        "passed": passed,
        "failed": len(graded) - passed,
        "pass_rate": round(passed / len(finals) * 100, 1) if finals else None,
        "average": round(sum(graded) / len(graded), 2) if graded else None,
    }


# --------------------------------------------------------------------------- #
# Đọc file Excel
# --------------------------------------------------------------------------- #
def _norm(text) -> str:
    """Chữ thường, bỏ dấu, gộp khoảng trắng — để 'Học kỳ' = 'HỌC KÌ' = 'hoc ki'."""
    s = unicodedata.normalize("NFD", str(text or "")).replace("đ", "d").replace("Đ", "D")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"\s+", " ", s).strip().lower()
    return re.sub(r"\bky\b", "ki", s)


def _is_placeholder(value) -> bool:
    v = str(value or "").strip()
    return (not v or v == "None" or "<<" in v or ">>" in v
            or _norm(v) in {"ten lop", "ten mon hoc", "ten hoc phan", "hoc ki", "nam hoc", "so tin chi", "ten giang vien"})


_LABELS = {
    "nam hoc": "year",
    "hoc ki": "semester", "hk": "semester",
    "mon hoc": "subject", "mon": "subject", "hoc phan": "subject", "ten hoc phan": "subject",
    "lop": "class_name", "lop hoc": "class_name", "ten lop": "class_name",
    "giang vien": "lecturer", "gv": "lecturer", "giang vien giang day": "lecturer",
    "so tin chi": "credits", "tin chi": "credits", "so tc": "credits",
}
_ID_HEADERS = {"mssv", "msv", "ma sv", "ma sinh vien", "so bao danh", "sbd"}
_YEAR_RE = re.compile(r"(\d{4})\s*[-–/]\s*(\d{4})")
_ROMAN = {"i": "I", "1": "I", "ii": "II", "2": "II", "iii": "III", "3": "III", "he": "Hè"}


def _label_of(cell_text):
    if not isinstance(cell_text, str):
        return None
    head = _norm(cell_text).split(":")[0].strip()
    return _LABELS.get(head)


def normalize_semester(val) -> str:
    s = str(val or "").strip()
    if not s or s == "None":
        return "Học kì I"
    n = _norm(s)
    if n.startswith("hoc ki"):
        rest = s.split(maxsplit=2)[-1] if len(s.split()) > 2 else ""
        return f"Học kì {_ROMAN.get(_norm(rest), rest)}".strip()
    if n.startswith("hk"):
        num = s[2:].strip()
        return f"Học kì {_ROMAN.get(_norm(num), num)}"
    return f"Học kì {_ROMAN.get(n, s)}"


def _read_info(rows, header_idx):
    info = {}
    for row in rows[:header_idx]:
        for j, v in enumerate(row):
            key = _label_of(v)
            if not key or key in info:
                continue
            text = str(v)
            value = text.split(":", 1)[1].strip() if ":" in text else ""
            if not value:  # giá trị ở ô bên phải (bỏ qua ô trống do gộp ô)
                for w in row[j + 1:]:
                    if w is None or str(w).strip() == "":
                        continue
                    if _label_of(w):
                        break
                    value = str(w).strip()
                    break
            info[key] = "" if _is_placeholder(value) else value
    # File cũ hay ghi lệch ô: "Học kỳ: 2025-2026" (thực ra là năm học), "Số tín chỉ: II" (thực ra là học kì)
    sem, year, credits = info.get("semester", ""), info.get("year", ""), info.get("credits", "")
    m = _YEAR_RE.search(sem or "")
    if m:
        year = year or f"{m.group(1)}-{m.group(2)}"
        sem = _YEAR_RE.sub("", sem).strip(" -–,") or ""
    if credits and _norm(credits) in _ROMAN and not credits.isdigit():
        sem, credits = sem or credits, ""
    info.update(semester=sem, year=year, credits=credits)
    return info


def _find_header(rows):
    for i, row in enumerate(rows[:60]):
        names = [_norm(v) for v in row]
        if any(n in _ID_HEADERS for n in names):
            cols = {}
            for j, n in enumerate(names):
                if n == "stt":
                    cols["stt"] = j
                elif n in _ID_HEADERS:
                    cols["mssv"] = j
                elif n in ("ho va ten", "ho ten", "ho va ten sinh vien"):
                    cols["full"] = j
                elif n in ("ho", "ho dem", "ho lot"):
                    cols["ho"] = j
                elif n == "ten":
                    cols["ten"] = j
                elif n.startswith("diem qt") or "qua trinh" in n:
                    cols["process"] = j
                elif n.startswith("diem thi") or n.startswith("thi ") or n == "diem thi":
                    cols["exam"] = j
                elif "tong ket" in n:
                    cols["total"] = j
                elif n.startswith("ghi chu"):
                    cols["note"] = j
            return i, cols
    return None, {}


def _parse_sheet(ws):
    rows = [[c.value for c in r] for r in ws.iter_rows(min_row=1, max_row=ws.max_row)]
    header_idx, cols = _find_header(rows)
    if header_idx is None:
        raise StudentExcelError("Không tìm thấy dòng tiêu đề có cột “MSSV” (hoặc “MSV”). Hãy dùng đúng file mẫu.")
    info = _read_info(rows, header_idx)

    # Cột "Họ và tên" thường gộp 2 ô (Họ đệm | Tên): lấy hết các cột tới cột tiêu đề kế tiếp
    if "full" in cols:
        nxt = min([j for j in cols.values() if j > cols["full"]] or [cols["full"] + 1])
        name_cols = list(range(cols["full"], nxt))
    else:
        name_cols = [cols[k] for k in ("ho", "ten") if k in cols]

    w_process, w_exam = DEFAULT_WEIGHTS
    students = []
    for row in rows[header_idx + 1:]:
        get = lambda k: row[cols[k]] if k in cols and cols[k] < len(row) else None  # noqa: E731
        first_text = _norm(" ".join(str(v) for v in row[:4] if v is not None))
        if "cong danh sach" in first_text or "so sinh vien" in first_text:
            break
        # Dòng trọng số ngay dưới tiêu đề (0,3 | 0,7)
        if not students and get("mssv") in (None, "") and _num(get("process")) and _num(get("exam")) \
                and 0 < _num(get("process")) < 1 and 0 < _num(get("exam")) < 1:
            w_process, w_exam = _num(get("process")), _num(get("exam"))
            continue
        mssv = get("mssv")
        if mssv is None or str(mssv).strip() == "":
            continue
        parts = [str(row[j]).strip() for j in name_cols if j < len(row) and row[j] not in (None, "")]
        full_name = re.sub(r"\s+", " ", " ".join(parts)).strip()
        if not full_name or re.fullmatch(r"[\d.\s]+", full_name):  # dòng đánh số cột 1, 2, 3…
            continue
        if isinstance(mssv, float) and mssv.is_integer():
            mssv = int(mssv)
        try:
            stt = int(get("stt"))
        except (TypeError, ValueError):
            stt = len(students) + 1
        students.append({
            "stt": stt, "mssv": str(mssv).strip(), "full_name": full_name,
            "process": _num(get("process")), "exam": _num(get("exam")),
        })

    missing = [label for key, label in (("subject", "tên học phần"), ("class_name", "tên lớp")) if not info.get(key)]
    if not students:
        missing.append("danh sách sinh viên")
    if missing:
        raise StudentExcelError("File chưa điền " + ", ".join(missing) +
                                ". Hãy điền vào file mẫu (thay các chữ trong << >>) rồi tải lên lại.")

    semester = normalize_semester(info.get("semester"))
    year = info.get("year") or "2025-2026"
    return {
        "sheet": ws.title,
        "subject": info["subject"].strip(),
        "class_name": info["class_name"].strip(),
        "lecturer": info.get("lecturer", "").strip(),
        "credits": info.get("credits", "").strip(),
        "semester": semester,
        "academic_year": year,
        "semester_label": f"{semester} - Năm học {year}",
        "weight_process": w_process,
        "weight_exam": w_exam,
        "students": students,
    }


def parse_class_workbook(file_path: str):
    """Đọc mọi sheet. Mỗi sheet điền đủ = một lớp. Sheet mẫu chưa điền thì bỏ qua (nếu có sheet khác hợp lệ)."""
    wb = openpyxl.load_workbook(file_path, data_only=True)
    classes, errors = [], []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        try:
            classes.append(_parse_sheet(ws))
        except StudentExcelError as e:
            errors.append((ws.title, str(e)))
    if not classes:
        raise StudentExcelError(errors[0][1] if errors else "File không có sheet nào.")
    return {"classes": classes, "skipped": [title for title, _ in errors]}


def parse_student_excel(file_path: str):
    """Lớp đầu tiên trong file (giữ cho code cũ)."""
    return parse_class_workbook(file_path)["classes"][0]


# --------------------------------------------------------------------------- #
# Xuất bảng điểm theo file mẫu
# --------------------------------------------------------------------------- #
def _copy_style(src, dst):
    if src.has_style:
        dst.font, dst.border, dst.fill = copy(src.font), copy(src.border), copy(src.fill)
        dst.number_format, dst.alignment, dst.protection = src.number_format, copy(src.alignment), copy(src.protection)


def _split_name(full):
    parts = str(full or "").split()
    return (" ".join(parts[:-1]), parts[-1]) if len(parts) > 1 else ("", full or "")


def _mssv_value(code):
    code = str(code or "").strip()
    return int(code) if code.isdigit() and not code.startswith("0") and len(code) < 16 else code


def build_gradebook(template_path: str, info: dict, students: list) -> bytes:
    """Điền thông tin lớp + điểm vào file mẫu, giữ công thức để Excel tự tính và tự kết luận.

    info: subject, class_name, credits, semester, academic_year, lecturer, weight_process, weight_exam
    students: [{stt, mssv, full_name, process, exam}]
    """
    tpl = openpyxl.load_workbook(template_path).worksheets[0]
    rows = [[c.value for c in r] for r in tpl.iter_rows(min_row=1, max_row=tpl.max_row)]
    header_idx, cols = _find_header(rows)
    header_row = header_idx + 1                       # số dòng Excel (1-based)
    # Dòng dữ liệu đầu tiên của mẫu: dòng đầu tiên dưới tiêu đề có STT = 1 và tên là chữ
    data_start = next(r for r in range(header_row + 1, tpl.max_row + 1)
                      if tpl.cell(r, 1).value == 1 and isinstance(tpl.cell(r, 3).value, str))
    data_end = data_start
    while isinstance(tpl.cell(data_end + 1, 1).value, (int, float)):
        data_end += 1
    weight_row = data_start - 2

    # Ghi vào chính bản sao của file mẫu → giữ bảng màu riêng của file (Numbers/Excel), khổ giấy, lề in…
    wb = openpyxl.load_workbook(template_path)
    for extra in wb.worksheets[1:]:
        wb.remove(extra)
    ws = wb.worksheets[0]
    ws.title = re.sub(r"[\\/*?:\[\]]", "-", str(info.get("class_name") or "Bang diem"))[:31]
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    # Xoá phần thân + chân của mẫu (sẽ vẽ lại theo số sinh viên)
    for m in list(ws.merged_cells.ranges):
        if m.max_row >= data_start:
            ws.unmerge_cells(str(m))
    ws.conditional_formatting = type(ws.conditional_formatting)()
    for r in range(data_start, tpl.max_row + 1):
        for c in range(1, tpl.max_column + 1):
            cell = ws.cell(r, c)
            cell.value = None
            cell.style = "Normal"
        ws.row_dimensions[r].height = None
    max_col = 9  # A..I

    def copy_row(src_r, dst_r):
        for c in range(1, max_col + 1):
            s, d = tpl.cell(src_r, c), ws.cell(dst_r, c)
            d.value = s.value
            _copy_style(s, d)
        if tpl.row_dimensions[src_r].height:
            ws.row_dimensions[dst_r].height = tpl.row_dimensions[src_r].height

    # 1. Phần đầu (quốc hiệu, tiêu đề, thông tin lớp, tiêu đề bảng) giữ nguyên từ mẫu
    # Điền thông tin lớp vào ô ngay sau nhãn (sau vùng gộp của nhãn)
    values = {
        "subject": info.get("subject"), "class_name": info.get("class_name"), "credits": info.get("credits"),
        "semester": str(info.get("semester") or "").replace("Học kì", "").strip(),
        "year": info.get("academic_year"), "lecturer": info.get("lecturer"),
    }
    for r in range(1, header_row):
        for c in range(1, max_col + 1):
            key = _label_of(ws.cell(r, c).value)
            if not key or key not in values:
                continue
            end_col = c
            for m in ws.merged_cells.ranges:
                if m.min_row <= r <= m.max_row and m.min_col <= c <= m.max_col:
                    end_col = m.max_col
            ws.cell(r, end_col + 1).value = values[key] or None
    wp, we = info.get("weight_process", DEFAULT_WEIGHTS[0]), info.get("weight_exam", DEFAULT_WEIGHTS[1])
    ws.cell(weight_row, 5).value, ws.cell(weight_row, 6).value = wp, we

    # 2. Danh sách sinh viên + công thức tính điểm
    n = max(1, len(students))
    s_first, s_last = data_start, data_start + n - 1
    cached = {}   # kết quả tính sẵn cho các ô công thức (xem _inject_cached_values)
    finals = []
    for i in range(n):
        r = data_start + i
        copy_row(data_start, r)
        for c in range(1, max_col + 1):
            ws.cell(r, c).value = None
        if i < len(students):
            st = students[i]
            ho, ten = _split_name(st.get("full_name"))
            ws.cell(r, 1).value = st.get("stt") or i + 1
            ws.cell(r, 2).value = _mssv_value(st.get("mssv"))
            ws.cell(r, 3).value, ws.cell(r, 4).value = ho, ten
            ws.cell(r, 5).value = _num(st.get("process"))
            ws.cell(r, 6).value = _num(st.get("exam"))
        ws.cell(r, 7).value = f'=IF(COUNT(F{r})>0,ROUND(E{r}*$E${weight_row}+F{r}*$F${weight_row},1),"")'
        ws.cell(r, 8).value = LETTER_FORMULA.format(r=r)
        g = final_score(students[i].get("process"), students[i].get("exam"), wp, we) if i < len(students) else None
        finals.append(g) if i < len(students) else None
        cached[f"G{r}"] = "" if g is None else g
        cached[f"H{r}"] = letter_grade(g) or ""
        ws.cell(r, 5).number_format = ws.cell(r, 6).number_format = ws.cell(r, 7).number_format = "0.0"
    ws.conditional_formatting.add(f"H{s_first}:H{s_last}",
                                  CellIsRule(operator="equal", formula=['"F"'], font=Font(color="FFFF0000", bold=True)))

    # 3. Phần cuối: tổng số, đạt / không đạt, ngày tháng, chữ ký
    delta = s_last - data_end
    total_row = None
    for src_r in range(data_end + 1, tpl.max_row + 1):
        dst_r = src_r + delta
        copy_row(src_r, dst_r)
        for c in range(10, tpl.max_column + 1):  # bỏ mọi thứ ngoài bảng (cột J trở đi)
            ws.cell(dst_r, c).value = None
        label = _norm(" ".join(str(v) for v in (tpl.cell(src_r, c).value for c in range(1, 4)) if v is not None))
        n_total = len(students)
        n_pass = sum(1 for g in finals if g is not None and g >= PASS_MARK)
        n_fail = sum(1 for g in finals if g is not None and g < PASS_MARK)
        rate = lambda k: (k / n_total) if n_total else ""  # noqa: E731
        if "cong danh sach" in label:
            total_row = dst_r
            ws.cell(dst_r, 1).value = "Cộng danh sách gồm"
            ws.cell(dst_r, 4).value = f"=COUNTA(B{s_first}:B{s_last})"
            ws.cell(dst_r, 5).value = f'=IF(D{dst_r}>0,1,"")'
            cached[f"D{dst_r}"], cached[f"E{dst_r}"] = n_total, (1 if n_total else "")
        elif "khong dat" in label and total_row:
            ws.cell(dst_r, 4).value = f'=COUNTIF(G{s_first}:G{s_last},"<{PASS_MARK:g}")'
            ws.cell(dst_r, 5).value = f'=IF(D{total_row}>0,D{dst_r}/D{total_row},"")'
            cached[f"D{dst_r}"], cached[f"E{dst_r}"] = n_fail, rate(n_fail)
        elif "dat" in label and total_row:
            ws.cell(dst_r, 4).value = f'=COUNTIF(G{s_first}:G{s_last},">={PASS_MARK:g}")'
            ws.cell(dst_r, 5).value = f'=IF(D{total_row}>0,D{dst_r}/D{total_row},"")'
            cached[f"D{dst_r}"], cached[f"E{dst_r}"] = n_pass, rate(n_pass)
        for c in range(1, max_col + 1):
            v = ws.cell(dst_r, c).value
            if isinstance(v, str) and "ngay" in _norm(v) and "DAY(" in v.upper():
                # Ngày tự cập nhật theo ngày mở file
                ws.cell(dst_r, c).value = ('="TP. Hồ Chí Minh, ngày "&DAY(TODAY())&" tháng "&MONTH(TODAY())'
                                           '&" năm "&YEAR(TODAY())')
                today = datetime.date.today()
                cached[ws.cell(dst_r, c).coordinate] = f"TP. Hồ Chí Minh, ngày {today.day} tháng {today.month} năm {today.year}"
    for m in tpl.merged_cells.ranges:
        if m.min_row > data_end:
            ws.merge_cells(start_row=m.min_row + delta, start_column=m.min_col,
                           end_row=m.max_row + delta, end_column=m.max_col)

    ws.print_area = f"A1:I{tpl.max_row + delta}"
    wb.calculation = CalcProperties(fullCalcOnLoad=True)  # Excel/Numbers tính lại công thức ngay khi mở
    buf = io.BytesIO()
    wb.save(buf)
    return _inject_cached_values(buf.getvalue(), cached)


def _inject_cached_values(xlsx: bytes, cached: dict) -> bytes:
    """Ghi sẵn kết quả vào các ô công thức (openpyxl chỉ ghi công thức, ô kết quả để trống).

    Excel/Numbers vẫn tự tính lại khi mở; còn trình xem nhanh (Finder, Mail, Zalo, điện thoại) không tính
    công thức nên nhờ giá trị ghi sẵn mới hiện đúng điểm tổng kết, điểm chữ, số đạt / không đạt và ngày.
    """
    def fill(m):
        coord, attrs, formula = m.group(1), m.group(2), m.group(3)
        if coord not in cached:
            return m.group(0)
        v = cached[coord]
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return f'<c r="{coord}"{attrs}>{formula}<v>{v:g}</v></c>' if isinstance(v, int) else f'<c r="{coord}"{attrs}>{formula}<v>{repr(float(v))}</v></c>'
        return f'<c r="{coord}"{attrs} t="str">{formula}<v>{escape(str(v))}</v></c>'

    src = zipfile.ZipFile(io.BytesIO(xlsx))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                text = data.decode("utf-8")
                text = re.sub(r'<c r="([A-Z]+\d+)"((?:\s+(?!t=)[a-z]+="[^"]*")*)>(<f>.*?</f>)<v\s*/?>(?:</v>)?</c>', fill, text)
                data = text.encode("utf-8")
            dst.writestr(item, data)
    return out.getvalue()
