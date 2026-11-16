"""Đo bố cục phiếu trả lời từ file mẫu và ghi ra core/omr_layout.json.

Chạy lại script này nếu đổi file template_sheet.pdf:
    qlmanage -t -s 2310 -o /tmp template_sheet.pdf     # (macOS) render PDF ra PNG 1650x2310
    venv/bin/python tools/build_omr_layout.py /tmp/template_sheet.pdf.png

Toạ độ trong JSON tính theo ảnh chuẩn 1650 x 2310 px (gấp 3 lần khổ PDF 550 x 770 pt).
"""
import json
import os
import sys

import cv2
import numpy as np


def cluster(vals, tol):
    vals = sorted(vals)
    groups = [[vals[0]]]
    for v in vals[1:]:
        if v - groups[-1][-1] <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [float(np.mean(g)) for g in groups]


def main(path):
    img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    H, W = img.shape
    assert (W, H) == (1650, 2310), f"Ảnh mẫu phải 1650x2310, nhận {W}x{H}"
    _, b = cv2.threshold(img, 128, 255, cv2.THRESH_BINARY_INV)

    # --- Ô vuông đen (mở hình thái để tách khỏi đường viền khung) ---
    opened = cv2.morphologyEx(b, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (25, 25)))
    n, _, stats, cents = cv2.connectedComponentsWithStats(opened)
    squares = [(float(cents[i][0]), float(cents[i][1]), int(stats[i][2])) for i in range(1, n) if stats[i][4] > 900]
    big = [s for s in squares if s[2] > 55]
    small = [s for s in squares if s[2] <= 55]
    assert len(big) == 4, f"Cần 4 ô góc lớn, tìm thấy {len(big)}: {big}"
    big.sort(key=lambda s: (s[1] > H / 2, s[0] > W / 2))  # TL, TR, BL, BR
    tl, tr, bl, br = big
    corners = [[tl[0], tl[1]], [tr[0], tr[1]], [br[0], br[1]], [bl[0], bl[1]]]

    # --- Ô tròn rỗng ---
    cnts, hier = cv2.findContours(b, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    circles = []
    for i, c in enumerate(cnts):
        x, y, w, h = cv2.boundingRect(c)
        if hier[0][i][3] != -1 or not (22 < w < 40) or not (0.85 < w / h < 1.15):
            continue
        a = cv2.contourArea(c)
        if 4 * np.pi * a / (cv2.arcLength(c, True) ** 2) > 0.8:
            circles.append((x + w / 2, y + h / 2))
    circles = np.array(circles)

    def grid(x0, x1, y0, y1):
        sel = circles[(circles[:, 0] > x0) & (circles[:, 0] < x1) & (circles[:, 1] > y0) & (circles[:, 1] < y1)]
        return cluster(sel[:, 0].tolist(), 8), cluster(sel[:, 1].tolist(), 8)

    radius = 13.0

    # Số báo danh & mã đề: giữa 2 hàng ô vuông nhỏ y≈310 và y≈763
    sq_top = sorted([s for s in small if s[1] < 400], key=lambda s: s[0])
    sq_bot = sorted([s for s in small if 700 < s[1] < 800], key=lambda s: s[0])
    sbd_x, sbd_y = grid(1080, 1340, 330, 745)
    made_x, made_y = grid(1400, 1540, 330, 745)
    assert len(sbd_x) == 6 and len(sbd_y) == 10, (sbd_x, sbd_y)
    assert len(made_x) == 3 and len(made_y) == 10, (made_x, made_y)

    # Đáp án: 5 cột x 2 khối x 12 câu
    sq_rows = cluster([s[1] for s in small if s[1] > 900], 10)  # 3 hàng ô vuông: 990, 1526, 2062
    assert len(sq_rows) == 3, sq_rows
    col_sq = sorted([s for s in small if abs(s[1] - sq_rows[0]) < 10], key=lambda s: s[0])
    assert len(col_sq) == 5
    answer_blocks = []
    for ci, sq in enumerate(col_sq):
        for bi in range(2):
            top = sq_rows[bi]
            bottom = sq_rows[bi + 1]
            xs, ys = grid(sq[0] + 15, sq[0] + 260, top + 20, bottom - 20)
            assert len(xs) == 4 and len(ys) == 12, (ci, bi, xs, ys)
            answer_blocks.append({
                "first_question": ci * 24 + bi * 12 + 1,
                "xs": xs, "ys": ys,
                "anchors": [[sq[0], top], [sq[0], bottom]],
            })

    layout = {
        "size": [W, H],
        "bubble_radius": radius,
        "corners": corners,
        "student_id": {"xs": sbd_x, "ys": sbd_y, "anchors": [[sq_top[0][0], sq_top[0][1]], [sq_bot[0][0], sq_bot[0][1]]]},
        "variant": {"xs": made_x, "ys": made_y, "anchors": [[sq_top[1][0], sq_top[1][1]], [sq_bot[1][0], sq_bot[1][1]]]},
        "answer_blocks": answer_blocks,
        "anchor_size": 43,
    }
    out = os.path.join(os.path.dirname(__file__), "..", "core", "omr_layout.json")
    with open(out, "w") as f:
        json.dump(layout, f, indent=1)
    print("Đã ghi", os.path.normpath(out), "—", len(answer_blocks), "khối đáp án")


if __name__ == "__main__":
    main(sys.argv[1])
