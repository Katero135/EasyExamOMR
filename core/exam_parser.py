import re
import random
import io
import os
import openpyxl
from docx import Document
from docx.shared import Pt, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.enum.table import WD_TABLE_ALIGNMENT

import pypdf
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

def parse_raw_exam_text(raw_text: str):
    text = raw_text.replace('\r\n', '\n').strip()
    blocks = re.split(r'\n(?=(?:Câu\s*\d+|\d+)[\.:\)])', text, flags=re.IGNORECASE)
    questions = []

    for b in blocks:
        b_clean = b.strip()
        if not b_clean:
            continue

        m = re.match(r'^(?:Câu\s*)?(\d+)[\.:\)]\s*(.*?)(?=\s*(?:\*)?[A-D][\.:\)])', b_clean, flags=re.DOTALL | re.IGNORECASE)
        if not m:
            continue

        q_num = m.group(1)
        q_text = m.group(2).strip().replace('\n', ' ')

        rest_text = b_clean[m.end():]
        opts = re.findall(r'(\*?)\s*([A-D])[\.:\)]\s*(.*?)(?=\s+(?:\*)?[A-D][\.:\)]|\Z)', rest_text, flags=re.DOTALL)

        if len(opts) >= 4:
            clean_options = []
            for is_correct, label, opt_content in opts[:4]:
                clean_options.append({
                    "text": opt_content.strip().replace('\n', ' '),
                    "is_correct": (is_correct == '*')
                })

            questions.append({
                "num": int(q_num),
                "question": q_text,
                "options": clean_options
            })

    return questions

def format_text_to_html(text: str) -> str:
    """Chuyển công thức hóa học, toán học sang thẻ HTML <sub> và <sup> chuẩn"""
    sub_map = {'₀': '0', '₁': '1', '₂': '2', '₃': '3', '₄': '4', '₅': '5', '₆': '6', '₇': '7', '₈': '8', '₉': '9'}
    for k, v in sub_map.items():
        text = text.replace(k, f"<sub>{v}</sub>")
    text = re.sub(r'\b([A-Za-z]+)(\d+)\b', r'\1<sub>\2</sub>', text)
    return text

def build_variant_preview_data(questions: list, variant_code: str):
    """Xây dựng dữ liệu câu hỏi xem trước theo đúng thứ tự hoán vị của mã đề"""
    seed_val = int(re.sub(r'\D', '', str(variant_code)) or "101")
    rng = random.Random(seed_val)

    shuffled_questions = [dict(q) for q in questions]
    rng.shuffle(shuffled_questions)

    preview_items = []
    labels = ['A', 'B', 'C', 'D']

    for idx, q in enumerate(shuffled_questions, 1):
        shuffled_opts = list(q['options'])
        rng.shuffle(shuffled_opts)

        formatted_opts = []
        correct_lbl = "A"
        for i, opt in enumerate(shuffled_opts):
            lbl = labels[i]
            is_cor = bool(opt.get('is_correct'))
            if is_cor:
                correct_lbl = lbl
            formatted_opts.append({
                "label": lbl,
                "text": format_text_to_html(opt['text']),
                "is_correct": is_cor
            })

        preview_items.append({
            "index": idx,
            "question": format_text_to_html(q['question']),
            "options": formatted_opts,
            "correct_label": correct_lbl
        })

    return preview_items

def add_formatted_text(paragraph, text: str):
    sub_map = {'₀': '_0', '₁': '_1', '₂': '_2', '₃': '_3', '₄': '_4', '₅': '_5', '₆': '_6', '₇': '_7', '₈': '_8', '₉': '_9'}
    sup_map = {'⁰': '^0', '¹': '^1', '²': '^2', '³': '^3', '⁴': '^4', '⁵': '^5', '⁶': '^6', '⁷': '^7', '⁸': '^8', '⁹': '^9'}
    
    for k, v in sub_map.items():
        text = text.replace(k, v)
    for k, v in sup_map.items():
        text = text.replace(k, v)

    text = re.sub(r'\b([A-Za-z]+)(\d+)\b', r'\1_\2', text)

    parts = re.split(r'([_^][0-9A-Za-z]+)', text)
    for p in parts:
        if not p:
            continue
        if p.startswith('_'):
            r = paragraph.add_run(p[1:])
            r.font.subscript = True
        elif p.startswith('^'):
            r = paragraph.add_run(p[1:])
            r.font.superscript = True
        else:
            paragraph.add_run(p)

def generate_formatted_docx(questions: list, variant_code: str, subject: str, class_name: str, output_path: str):
    doc = Document()
    style = doc.styles['Normal']
    font = style.font
    font.name = 'Times New Roman'
    font.size = Pt(12)

    section = doc.sections[0]
    section.top_margin = Inches(0.47)
    section.bottom_margin = Inches(0.47)
    section.left_margin = Inches(0.59)
    section.right_margin = Inches(0.40)

    # 1. Header bảng 2 cột chuẩn 12pt
    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False

    cell_left, cell_right = table.cell(0, 0), table.cell(0, 1)
    cell_left.width = Inches(3.6)
    cell_right.width = Inches(3.7)

    p_left = cell_left.paragraphs[0]
    p_left.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_left.paragraph_format.line_spacing = 1.15
    p_left.paragraph_format.space_after = Pt(0)
    p_left.paragraph_format.space_before = Pt(0)

    r_school = p_left.add_run("TRƯỜNG ĐẠI HỌC\nTÀI NGUYÊN VÀ MÔI TRƯỜNG\nTHÀNH PHỐ HỒ CHÍ MINH\n")
    r_school.font.name = 'Times New Roman'
    r_school.font.size = Pt(12)

    r_dept = p_left.add_run("KHOA KHÍ TƯỢNG, THUỶ VĂN\nVÀ TÀI NGUYÊN NƯỚC")
    r_dept.font.name = 'Times New Roman'
    r_dept.bold = True
    r_dept.font.size = Pt(12)

    p_right = cell_right.paragraphs[0]
    p_right.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_right.paragraph_format.line_spacing = 1.15
    p_right.paragraph_format.space_after = Pt(0)
    p_right.paragraph_format.space_before = Pt(0)

    r_title = p_right.add_run("ĐỀ THI KẾT THÚC HỌC PHẦN\n")
    r_title.font.name = 'Times New Roman'
    r_title.bold = True
    r_title.font.size = Pt(12)

    r_sem = p_right.add_run("HỌC KỲ II NĂM HỌC 2025-2026\n")
    r_sem.font.name = 'Times New Roman'
    r_sem.bold = True
    r_sem.font.size = Pt(12)

    r_code = p_right.add_run(f"Mã đề: {variant_code}")
    r_code.font.name = 'Times New Roman'
    r_code.bold = True
    r_code.font.size = Pt(12)

    p_info = doc.add_paragraph()
    p_info.paragraph_format.space_before = Pt(8)
    p_info.paragraph_format.space_after = Pt(6)
    p_info.paragraph_format.line_spacing = 1.15

    r_sub = p_info.add_run(f"MÔN THI: {subject.upper()}\n")
    r_sub.font.name = 'Times New Roman'
    r_sub.bold = True
    r_sub.font.size = Pt(12)

    r_cls = p_info.add_run(f"Lớp: {class_name}\n")
    r_cls.font.name = 'Times New Roman'
    r_cls.font.size = Pt(12)

    r_name = p_info.add_run("Họ tên thí sinh: .................................................................\n")
    r_name.font.name = 'Times New Roman'
    r_name.bold = True
    r_name.font.size = Pt(12)

    r_sbd = p_info.add_run("Số báo danh: ......................................................................")
    r_sbd.font.name = 'Times New Roman'
    r_sbd.bold = True
    r_sbd.font.size = Pt(12)

    # Dùng seed theo mã đề để kết quả đảo đồng bộ 100% với bản xem trước
    seed_val = int(re.sub(r'\D', '', str(variant_code)) or "101")
    rng = random.Random(seed_val)

    shuffled_questions = [dict(q) for q in questions]
    rng.shuffle(shuffled_questions)

    answer_key = {}
    labels = ['A', 'B', 'C', 'D']
    tab_positions = [Inches(0.1), Inches(1.85), Inches(3.70), Inches(5.55)]

    for idx, q in enumerate(shuffled_questions, 1):
        shuffled_opts = list(q['options'])
        rng.shuffle(shuffled_opts)

        current_display = {}
        for i, opt in enumerate(shuffled_opts):
            lbl = labels[i]
            current_display[lbl] = opt['text']
            if opt.get('is_correct'):
                answer_key[str(idx)] = lbl

        p_q = doc.add_paragraph()
        p_q.paragraph_format.space_before = Pt(5)
        p_q.paragraph_format.space_after = Pt(2)
        p_q.paragraph_format.line_spacing = 1.15
        r_q_num = p_q.add_run(f"Câu {idx}. ")
        r_q_num.font.name = 'Times New Roman'
        r_q_num.bold = True
        r_q_num.font.size = Pt(12)
        add_formatted_text(p_q, q['question'])

        max_len = max(len(t) for t in current_display.values())

        if max_len < 25:
            p_opt = doc.add_paragraph()
            p_opt.paragraph_format.space_before = Pt(1)
            p_opt.paragraph_format.space_after = Pt(4)
            p_opt.paragraph_format.line_spacing = 1.15
            for pos in tab_positions:
                p_opt.paragraph_format.tab_stops.add_tab_stop(pos, WD_TAB_ALIGNMENT.LEFT)

            for lbl in labels:
                p_opt.add_run('\t')
                r_lbl = p_opt.add_run(f"{lbl}. ")
                r_lbl.font.name = 'Times New Roman'
                r_lbl.bold = True
                r_lbl.font.size = Pt(12)
                add_formatted_text(p_opt, current_display[lbl])

        elif max_len < 45:
            for row_labels in [('A', 'B'), ('C', 'D')]:
                p_opt = doc.add_paragraph()
                p_opt.paragraph_format.space_before = Pt(1)
                p_opt.paragraph_format.space_after = Pt(2)
                p_opt.paragraph_format.line_spacing = 1.15
                p_opt.paragraph_format.tab_stops.add_tab_stop(Inches(0.2), WD_TAB_ALIGNMENT.LEFT)
                p_opt.paragraph_format.tab_stops.add_tab_stop(Inches(3.7), WD_TAB_ALIGNMENT.LEFT)

                for lbl in row_labels:
                    p_opt.add_run('\t')
                    r_lbl = p_opt.add_run(f"{lbl}. ")
                    r_lbl.font.name = 'Times New Roman'
                    r_lbl.bold = True
                    r_lbl.font.size = Pt(12)
                    add_formatted_text(p_opt, current_display[lbl])
        else:
            for lbl in labels:
                p_opt = doc.add_paragraph()
                p_opt.paragraph_format.left_indent = Inches(0.2)
                p_opt.paragraph_format.space_before = Pt(1)
                p_opt.paragraph_format.space_after = Pt(1)
                p_opt.paragraph_format.line_spacing = 1.15
                r_lbl = p_opt.add_run(f"{lbl}. ")
                r_lbl.font.name = 'Times New Roman'
                r_lbl.bold = True
                r_lbl.font.size = Pt(12)
                add_formatted_text(p_opt, current_display[lbl])

    p_end = doc.add_paragraph("\n----HẾT---")
    p_end.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_end = p_end.runs[0]
    r_end.font.name = 'Times New Roman'
    r_end.bold = True
    r_end.font.size = Pt(12)

    doc.save(output_path)
    return answer_key

def generate_custom_answer_sheet(subject_name: str, output_path: str, template_pdf="template_sheet.pdf"):
    possible_paths = [
        template_pdf,
        "template_sheet.pdf",
        "PhieuTL_tf4bak_De_KTDC_03_09_2026.pdf",
        "PhieuTL_tf4bak_De_KTDC_03_09_2026.pdf.pdf",
        os.path.join("static", "template_sheet.pdf"),
        os.path.join(os.getcwd(), template_pdf)
    ]
    
    found_template = None
    for p in possible_paths:
        if os.path.exists(p):
            found_template = p
            break
            
    if not found_template:
        raise FileNotFoundError("Không tìm thấy file mẫu phiếu PDF! Hãy đặt file mẫu với tên 'template_sheet.pdf' vào thư mục gốc.")

    template_pdf = found_template

    # Font có dấu tiếng Việt: file đi kèm dự án (dùng được trên Vercel) hoặc font của máy Mac / Linux
    font_name = 'Helvetica'
    for path in ("static/fonts/Arimo-Regular.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            pdfmetrics.registerFont(TTFont('SheetFont', path))
            font_name = 'SheetFont'
            break
        except Exception:
            continue

    packet = io.BytesIO()
    can = canvas.Canvas(packet, pagesize=(550, 770))

    can.setFillColorRGB(1, 1, 1)
    can.rect(78, 676, 280, 11, fill=True, stroke=False)

    can.setFillColorRGB(0, 0, 0)
    can.setFont(font_name, 9)
    can.drawString(82, 678, subject_name.upper())

    can.save()
    packet.seek(0)

    overlay_pdf = pypdf.PdfReader(packet)
    original_pdf = pypdf.PdfReader(template_pdf)
    writer = pypdf.PdfWriter()

    page = original_pdf.pages[0]
    page.merge_page(overlay_pdf.pages[0])
    writer.add_page(page)

    writer.write(output_path)  # đường dẫn file hoặc io.BytesIO

    return output_path