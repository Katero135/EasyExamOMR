"""Kiểm thử bảng điểm: đọc file danh sách lớp, tính điểm, xuất Excel theo mẫu.

Chạy:  venv/bin/python -m unittest tests.test_excel -v
"""
import os
import tempfile
import unittest

import openpyxl

from core.gradebook import (StudentExcelError, build_gradebook, final_score, letter_grade,
                            parse_class_workbook, parse_student_excel, summarize)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "static", "Mau_DSLop.xlsx")


def save(rows, merge=()):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    for m in merge:
        ws.merge_cells(m)
    fd, path = tempfile.mkstemp(suffix=".xlsx")
    os.close(fd)
    wb.save(path)
    return path


class StudentExcelTests(unittest.TestCase):
    def tearDown(self):
        for p in getattr(self, "_paths", []):
            os.remove(p)

    def _parse(self, rows, merge=()):
        p = save(rows, merge)
        self._paths = getattr(self, "_paths", []) + [p]
        return parse_student_excel(p)

    def test_unfilled_template_is_rejected(self):
        """File mẫu còn nguyên << >> → báo rõ cần điền gì, không tạo lớp tên “TÊN LỚP”."""
        with self.assertRaises(StudentExcelError) as cm:
            parse_student_excel(TEMPLATE)
        self.assertIn("tên học phần", str(cm.exception))
        self.assertIn("tên lớp", str(cm.exception))

    def test_filled_template(self):
        wb = openpyxl.load_workbook(TEMPLATE)
        ws = wb.active
        ws["C7"], ws["G7"], ws["C8"], ws["G8"], ws["G9"], ws["C9"] = (
            "Học phần thử", 3, "LOP_THU_5", "II", "2025-2026", "Nguyễn Văn Giảng")
        ws["E14"], ws["F14"] = 9, 6.8
        fd, p = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        wb.save(p)
        self._paths = [p]
        d = parse_student_excel(p)
        self.assertEqual((d["subject"], d["class_name"]), ("Học phần thử", "LOP_THU_5"))
        self.assertEqual(d["semester_label"], "Học kì II - Năm học 2025-2026")
        self.assertEqual([s["mssv"] for s in d["students"]], ["240002", "240003"])
        self.assertEqual(d["students"][0]["full_name"], "Nguyễn Văn A")
        self.assertEqual((d["credits"], d["lecturer"]), ("3", "Nguyễn Văn Giảng"))
        self.assertEqual((d["weight_process"], d["weight_exam"]), (0.3, 0.7))
        self.assertEqual((d["students"][0]["process"], d["students"][0]["exam"]), (9, 6.8))
        self.assertEqual(d["students"][1]["exam"], None)

    def test_old_layout_with_blank_row(self):
        d = self._parse([
            ["DANH SÁCH LỚP"], ["Môn học:", "Học phần thử"], ["Lớp:", "LOP_THU_2"],
            ["Học kì:", "II", "Năm học:", "2025-2026"], [], ["STT", "MSSV", "Họ", "Tên"],
            [1, 100001, "Lê Minh ", "A"], [2, 100002, "Trần", "B"],
        ], merge=("B2:D2", "B3:D3"))
        self.assertEqual(d["class_name"], "LOP_THU_2")
        self.assertEqual(d["semester_label"], "Học kì II - Năm học 2025-2026")
        self.assertEqual([s["full_name"] for s in d["students"]], ["Lê Minh A", "Trần B"])

    def test_labels_in_same_cell_and_full_name_column(self):
        d = self._parse([
            ["Danh sách sinh viên"], ["Môn học: Thuỷ văn đại cương"], ["Lớp: 15_TV"], ["Học kỳ: HK1", "Năm học: 2026-2027"],
            ["STT", "Mã sinh viên", "Họ và tên"], [1, "0850080001", "Nguyễn Văn An"],
        ])
        self.assertEqual((d["subject"], d["class_name"]), ("Thuỷ văn đại cương", "15_TV"))
        self.assertEqual(d["semester_label"], "Học kì I - Năm học 2026-2027")
        self.assertEqual(d["students"], [{"stt": 1, "mssv": "0850080001", "full_name": "Nguyễn Văn An", "process": None, "exam": None}])

    def test_label_columns_shifted(self):
        d = self._parse([
            [None, "Môn học", None, "Khí hậu học"], [None, "Lớp", None, "13_KH"],
            [None, "STT", "MSSV", "Họ", "Tên"], [None, 1, 1301, "Lê", "Bình"],
        ])
        self.assertEqual((d["subject"], d["class_name"]), ("Khí hậu học", "13_KH"))
        self.assertEqual(d["semester_label"], "Học kì I - Năm học 2025-2026")  # không ghi → mặc định
        self.assertEqual(d["students"][0]["mssv"], "1301")

    def test_missing_class_name(self):
        with self.assertRaises(StudentExcelError) as cm:
            self._parse([["Môn học:", "Toán"], ["STT", "MSSV", "Họ", "Tên"], [1, 1, "A", "B"]])
        self.assertIn("tên lớp", str(cm.exception))

    def test_no_students(self):
        with self.assertRaises(StudentExcelError) as cm:
            self._parse([["Môn học:", "Toán"], ["Lớp:", "L1"], ["STT", "MSSV", "Họ", "Tên"]])
        self.assertIn("danh sách sinh viên", str(cm.exception))

    def test_no_header_row(self):
        with self.assertRaises(StudentExcelError):
            self._parse([["Môn học:", "Toán"], ["Lớp:", "L1"], [1, 1, "A", "B"]])


def faculty_sheet(ws, name, subject, rows, credits="II", semester="2025-2026", weights=(0.3, 0.7)):
    """Bố cục giống file của khoa (kể cả kiểu ghi lệch: 'Số tín chỉ: II', 'Học kỳ: 2025-2026')."""
    ws["A1"] = "TRƯỜNG ĐH TÀI NGUYÊN VÀ MÔI TRƯỜNG"
    ws["A5"] = "BẢNG ĐIỂM HỌC PHẦN"
    ws["A7"], ws["C7"], ws["E7"], ws["G7"] = "     HỌC PHẦN:", subject, "       SỐ TÍN CHỈ:", credits
    ws["A8"], ws["C8"], ws["E8"], ws["G8"] = "     LỚP: ", name, "       HỌC KỲ:", semester
    ws["A9"], ws["C9"] = "     GIẢNG VIÊN:", "Nguyễn Văn Giảng"
    ws["A11"], ws["B11"], ws["C11"], ws["E11"], ws["F11"], ws["G11"], ws["I11"] = (
        "STT", "MSV", "HỌ VÀ TÊN", "Điểm \nQT\n", "Điểm thi KT HP ", "ĐIỂM \nTỔNG KẾT", "GHI CHÚ")
    for m in ("A7:B7", "C7:D7", "E7:F7", "A8:B8", "C8:D8", "E8:F8", "C11:D12", "G11:H11"):
        ws.merge_cells(m)
    ws["E12"], ws["F12"], ws["G12"], ws["H12"] = weights[0], weights[1], "HỆ 10", "HỆ 4"
    for c, v in zip("ABCEFGHI", (1, 2, 3, 4, 5, 6, 7, 8)):
        ws[f"{c}13"] = v
    for i, (mssv, ho, ten, qt, thi) in enumerate(rows):
        r = 14 + i
        ws[f"A{r}"], ws[f"B{r}"], ws[f"C{r}"], ws[f"D{r}"], ws[f"E{r}"], ws[f"F{r}"] = i + 1, mssv, ho, ten, qt, thi
    end = 14 + len(rows) + 2
    ws[f"A{end}"], ws[f"D{end}"] = "Cộng danh sách gồm", len(rows)
    ws[f"A{end + 1}"] = "Số sinh viên đạt"
    ws[f"M13"], ws[f"N13"] = "079300000000", "KHÔNG ĐƯỢC ĐỌC"   # dữ liệu lạc ngoài bảng


class GradebookTests(unittest.TestCase):
    def test_final_score_matches_excel_round(self):
        self.assertEqual(final_score(7.5, 6), 6.5)      # 6,45 → 6,5 (không bị 6,4 do sai số số thực)
        self.assertEqual(final_score(8.5, 7), 7.5)
        self.assertEqual(final_score(9, 6.8), 7.5)
        self.assertEqual(final_score(None, 5), 3.5)     # thiếu điểm QT → coi như 0
        self.assertIsNone(final_score(8, None))         # chưa có điểm thi → chưa tổng kết
        self.assertEqual(final_score(10, 10, 0.4, 0.6), 10.0)

    def test_letter_grade_boundaries(self):
        cases = {0: "F", 3.9: "F", 4: "D", 4.9: "D", 5.0: "D+", 5.4: "D+", 5.5: "C", 5.9: "C", 6.0: "C+",
                 6.9: "C+", 7.0: "B", 7.9: "B", 8.0: "B+", 8.4: "B+", 8.5: "A", 10: "A", None: None}
        for score, letter in cases.items():
            self.assertEqual(letter_grade(score), letter, score)

    def test_summary(self):
        s = summarize([4.0, 3.9, None, 8.0])
        self.assertEqual((s["total"], s["graded"], s["passed"], s["failed"]), (4, 3, 2, 1))
        self.assertEqual(s["pass_rate"], 50.0)

    def test_workbook_with_many_classes(self):
        wb = openpyxl.Workbook()
        tpl = wb.active
        tpl.title = "Mẫu"
        faculty_sheet(tpl, "<<TÊN LỚP>>", "<<TÊN HỌC PHẦN>>", [(240002, "Nguyễn Văn", "A", None, None)])
        faculty_sheet(wb.create_sheet("BD"), "LOP_THU_3", "Học phần thử",
                      [(9990000001, "Phạm Văn", "Một", 9, 6.8), (9990000002, "Đỗ Thị Hai", "Ba", 7.5, 6)])
        faculty_sheet(wb.create_sheet("TV"), "LOP_THU_4", "Học phần thử",
                      [(9990000003, "Hoàng Văn ", "Bốn", 0, 0)], weights=(0.4, 0.6))
        fd, p = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        wb.save(p)
        self.addCleanup(os.remove, p)
        d = parse_class_workbook(p)
        self.assertEqual(d["skipped"], ["Mẫu"])
        bd, tv = d["classes"]
        self.assertEqual((bd["class_name"], bd["subject"], bd["lecturer"]), ("LOP_THU_3", "Học phần thử", "Nguyễn Văn Giảng"))
        # 'Số tín chỉ: II' + 'Học kỳ: 2025-2026' được hiểu là học kì II, năm học 2025-2026
        self.assertEqual((bd["semester_label"], bd["credits"]), ("Học kì II - Năm học 2025-2026", ""))
        self.assertEqual([s["full_name"] for s in bd["students"]], ["Phạm Văn Một", "Đỗ Thị Hai Ba"])
        self.assertEqual([(s["process"], s["exam"]) for s in bd["students"]], [(9, 6.8), (7.5, 6)])
        self.assertEqual((tv["weight_process"], tv["weight_exam"]), (0.4, 0.6))
        self.assertEqual(tv["students"][0]["full_name"], "Hoàng Văn Bốn")

    def test_export_fills_template_with_formulas(self):
        students = [{"stt": i + 1, "mssv": str(9990000001 + i), "full_name": f"Nguyễn Văn Sinh Viên{i}",
                     "process": 8, "exam": 3 + i * 0.5} for i in range(14)]
        students.append({"stt": 15, "mssv": "0850080001", "full_name": "Lê B", "process": None, "exam": None})
        info = {"subject": "Học phần thử", "class_name": "LOP_THU_1", "credits": "3", "semester": "Học kì II",
                "academic_year": "2025-2026", "lecturer": "Nguyễn Văn Giảng", "weight_process": 0.3, "weight_exam": 0.7}
        data = build_gradebook(TEMPLATE, info, students)
        fd, p = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        with open(p, "wb") as f:
            f.write(data)
        self.addCleanup(os.remove, p)
        ws = openpyxl.load_workbook(p).active
        vals = {c.coordinate: c.value for row in ws.iter_rows() for c in row if c.value is not None}
        self.assertEqual((vals["C7"], vals["G7"], vals["C8"], vals["G8"], vals["G9"], vals["C9"]),
                         ("Học phần thử", "3", "LOP_THU_1", "II", "2025-2026", "Nguyễn Văn Giảng"))
        # 15 sinh viên ở dòng 14…28 (mẫu chỉ có 10 dòng → bảng tự giãn), công thức đúng từng dòng
        self.assertEqual(vals["B14"], 9990000001)
        self.assertEqual(vals["B28"], "0850080001")           # MSSV có số 0 đầu giữ dạng chữ
        self.assertEqual((vals["C14"], vals["D14"]), ("Nguyễn Văn Sinh", "Viên0"))
        self.assertEqual(vals["G20"], '=IF(COUNT(F20)>0,ROUND(E20*$E$12+F20*$F$12,1),"")')
        self.assertTrue(vals["H28"].startswith('=IF(G28="","",IF(G28<4,"F"'))
        # Phần cuối dời xuống theo số sinh viên, công thức đếm trỏ đúng vùng
        total_row = next(int(k[1:]) for k, v in vals.items() if k.startswith("A") and v == "Cộng danh sách gồm")
        self.assertEqual(total_row, 31)
        self.assertEqual(vals[f"D{total_row}"], "=COUNTA(B14:B28)")
        self.assertEqual(vals[f"D{total_row + 1}"], '=COUNTIF(G14:G28,">=4")')
        self.assertEqual(vals[f"D{total_row + 2}"], '=COUNTIF(G14:G28,"<4")')
        self.assertIn("TODAY()", vals[f"E{total_row + 4}"])
        self.assertIn(f"A{total_row + 1}:C{total_row + 1}", [str(m) for m in ws.merged_cells.ranges])
        self.assertFalse([k for k in vals if k[0] in "JKLMNOP"])
        # Kết quả ghi sẵn trong ô công thức (cho trình xem nhanh không tự tính công thức)
        cached = openpyxl.load_workbook(p, data_only=True).active
        self.assertEqual((cached["G14"].value, cached["H14"].value), (4.5, "D"))    # 8×0,3 + 3×0,7 = 4,5
        self.assertEqual((cached["G15"].value, cached["H15"].value), (4.9, "D"))    # 2,4 + 2,45 = 4,85 → 4,9
        self.assertEqual((cached["G28"].value, cached["H28"].value), (None, None))  # chưa có điểm thi → ô trống
        self.assertEqual(cached[f"D{total_row}"].value, 15)
        self.assertEqual((cached[f"D{total_row + 1}"].value, cached[f"D{total_row + 2}"].value), (14, 0))
        self.assertTrue(cached[f"E{total_row + 4}"].value.startswith("TP. Hồ Chí Minh, ngày "))
        # Đọc lại chính file vừa xuất → ra đúng lớp và điểm
        back = parse_student_excel(p)
        self.assertEqual((back["class_name"], len(back["students"])), ("LOP_THU_1", 15))
        self.assertEqual(back["students"][2]["exam"], 4.0)


if __name__ == "__main__":
    unittest.main()
