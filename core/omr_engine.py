"""EasyExam — bộ máy đọc phiếu trả lời trắc nghiệm (OMR).

Quy trình:
  1. Đọc ảnh (JPG/PNG/HEIC), xoay đúng chiều theo EXIF.
  2. Tìm 4 ô vuông đen lớn ở 4 góc khung phiếu → nắn phối cảnh về ảnh chuẩn 1650x2310.
  3. Khử bóng đổ / ánh sáng không đều (chia cho nền ước lượng).
  4. Tinh chỉnh cục bộ theo các ô vuông nhỏ đầu mỗi khối (bù giấy cong, in lệch).
  5. Đo độ đậm từng ô tròn, so với mức "ô trống" của chính tờ phiếu → quyết định ô được tô.

Bố cục phiếu nằm trong core/omr_layout.json (sinh từ template_sheet.pdf bằng tools/build_omr_layout.py).
"""
from __future__ import annotations

import itertools
import json
import os
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:  # HEIC là tuỳ chọn
    pass

LAYOUT_PATH = os.path.join(os.path.dirname(__file__), "omr_layout.json")
OPTIONS = ["A", "B", "C", "D"]


class OMRError(Exception):
    """Lỗi có thông điệp thân thiện để hiển thị cho giảng viên."""


@dataclass
class OMRResult:
    student_id: str                      # vd "100080", ký tự '?' = không đọc được chữ số đó
    variant: str                         # vd "101"
    answers: dict                        # {1: "A", 2: None (bỏ trống), 3: "*" (tô nhiều ô)}
    warnings: list = field(default_factory=list)
    annotated: np.ndarray | None = None  # ảnh phiếu đã nắn thẳng, có đánh dấu
    debug: dict = field(default_factory=dict)


def load_layout(path: str = LAYOUT_PATH) -> dict:
    with open(path) as f:
        return json.load(f)


def read_image(path: str) -> np.ndarray:
    if not os.path.exists(path):
        raise OMRError("Không tìm thấy file ảnh đã tải lên.")
    try:
        pil = ImageOps.exif_transpose(Image.open(path))
    except Exception as e:
        raise OMRError("Không đọc được file ảnh. Hãy dùng JPG, PNG hoặc HEIC.") from e
    pil = pil.convert("RGB")
    img = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    h, w = img.shape[:2]
    scale = 2400 / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return img


def flatten_illumination(gray: np.ndarray, k: int) -> np.ndarray:
    """Chia ảnh cho nền sáng ước lượng → nền giấy ~255 dù có bóng đổ."""
    # Nền thay đổi chậm → ước lượng trên ảnh thu nhỏ rồi phóng lại (nhanh hơn hàng chục lần)
    h, w = gray.shape
    f = max(1, k // 9)
    small = cv2.resize(gray, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA)
    ks = max(3, (k // f) | 1)
    bg = cv2.morphologyEx(small, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ks, ks)))
    bg = cv2.GaussianBlur(bg, (0, 0), ks / 4)
    bg = cv2.resize(bg, (w, h), interpolation=cv2.INTER_LINEAR)
    return cv2.divide(gray, np.maximum(bg, 1), scale=255)


# --------------------------------------------------------------------------- #
# 1. Tìm 4 ô định vị ở góc
# --------------------------------------------------------------------------- #
def _square_candidates(gray: np.ndarray):
    h, w = gray.shape
    short = min(h, w)
    norm = flatten_illumination(gray, int(short * 0.06))
    _, dark = cv2.threshold(norm, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    # Mở hình thái: xoá chữ, đường kẻ, ô tròn — chỉ giữ khối đặc
    k = max(5, int(short * 0.012))
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    n, _, stats, cents = cv2.connectedComponentsWithStats(dark)
    cands = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if bw < k or bh < k or bw > short * 0.15 or bh > short * 0.15:
            continue
        if not (0.6 < bw / bh < 1.6):
            continue
        if area / (bw * bh) < 0.7:
            continue
        cands.append((float(cents[i][0]), float(cents[i][1]), float(np.sqrt(area))))
    return cands


def _order(pts: np.ndarray) -> np.ndarray:
    s = pts.sum(1)
    d = np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], dtype=np.float32)


def find_corner_markers(gray: np.ndarray, layout: dict) -> np.ndarray:
    cands = _square_candidates(gray)
    if len(cands) < 4:
        raise OMRError("Không thấy đủ 4 ô vuông đen ở góc phiếu. Hãy chụp lại cho thấy trọn vẹn cả tờ phiếu.")
    # Ô góc là những khối lớn nhất (66px so với 43px của ô nhỏ trên ảnh chuẩn)
    cands.sort(key=lambda c: -c[2])
    cands = cands[:14]
    tc = np.array(layout["corners"], dtype=np.float32)
    t_ratio = np.linalg.norm(tc[1] - tc[0]) / np.linalg.norm(tc[3] - tc[0])

    best, best_score = None, -1e9
    for combo in itertools.combinations(range(len(cands)), 4):
        pts = np.array([cands[i][:2] for i in combo], dtype=np.float32)
        sizes = np.array([cands[i][2] for i in combo])
        # Ô vuông nhỏ chỉ bằng ~0.65 ô góc → yêu cầu 4 ô có kích thước sát nhau để không lẫn
        if sizes.min() < 0.78 * sizes.max():
            continue
        q = _order(pts)
        if len({tuple(p) for p in q}) < 4 or not cv2.isContourConvex(q.reshape(-1, 1, 2)):
            continue
        top, bottom = np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[2] - q[3])
        left, right = np.linalg.norm(q[3] - q[0]), np.linalg.norm(q[2] - q[1])
        ratio = ((top + bottom) / 2) / ((left + right) / 2)
        long_side = (left + right) / 2
        if ratio > 1:  # phiếu nằm ngang (chụp xoay 90°)
            ratio, long_side = 1 / ratio, (top + bottom) / 2
        if abs(ratio - t_ratio) > 0.25 * t_ratio:
            continue
        # Kích thước ô góc phải khớp tỉ lệ với khoảng cách giữa chúng
        exp_size = 66 * long_side / np.linalg.norm(tc[3] - tc[0])
        size_err = abs(np.median(sizes) - exp_size) / exp_size
        if size_err > 0.45:
            continue
        area = cv2.contourArea(q)
        spread = (sizes.max() - sizes.min()) / sizes.max()
        score = area / (gray.shape[0] * gray.shape[1]) - abs(ratio - t_ratio) - size_err * 0.5 - spread
        if score > best_score:
            best, best_score = q, score
    if best is None:
        raise OMRError("Không xác định được khung phiếu. Hãy chụp thẳng, đủ sáng và thấy rõ 4 ô vuông đen ở 4 góc.")
    return best


# --------------------------------------------------------------------------- #
# 2. Đọc phiếu
# --------------------------------------------------------------------------- #
class OMREngine:
    def __init__(self, layout: dict | None = None):
        self.L = layout or load_layout()
        self.W, self.H = self.L["size"]
        self.r = self.L["bubble_radius"]
        a = self.L["anchor_size"]
        tpl = np.full((a + 24, a + 24), 255, np.uint8)
        tpl[12:12 + a, 12:12 + a] = 0
        self._anchor_tpl = tpl

    # ---- nắn ảnh ----
    def warp(self, img: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        src = find_corner_markers(gray, self.L)
        dst = np.array(self.L["corners"], dtype=np.float32)
        # 4 ô góc giống hệt nhau → thử cả 4 hướng xoay, chọn hướng mà các ô vuông nhỏ khớp nhiều nhất
        anchors = [a for g in ("student_id", "variant") for a in self.L[g]["anchors"]]
        anchors += [a for b in self.L["answer_blocks"] for a in b["anchors"]]
        s = 0.5  # chấm điểm hướng ở nửa độ phân giải cho nhanh
        a = int(self.L["anchor_size"] * s)
        tpl = np.full((a + 12, a + 12), 255, np.uint8)
        tpl[6:6 + a, 6:6 + a] = 0
        best, best_score = None, -1.0
        for k in range(4):
            src_k = np.roll(src, -k, axis=0)
            Ms = cv2.getPerspectiveTransform(src_k, dst * s)
            small = cv2.warpPerspective(gray, Ms, (int(self.W * s), int(self.H * s)), borderValue=255)
            norm = flatten_illumination(small, 31)
            score = 0.0
            for x, y in anchors:
                x0, y0 = max(0, int(x * s - a)), max(0, int(y * s - a))
                roi = norm[y0:int(y * s + a), x0:int(x * s + a)]
                if roi.shape[0] >= tpl.shape[0] and roi.shape[1] >= tpl.shape[1]:
                    score += max(0.0, float(cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED).max()))
            if score > best_score:
                best, best_score = cv2.getPerspectiveTransform(src_k, dst), score
        if best_score / len(anchors) < 0.45:
            raise OMRError("Ảnh không giống phiếu trả lời của EasyExam (không thấy các ô định vị). Hãy dùng đúng mẫu phiếu tải từ hệ thống.")
        return cv2.warpPerspective(img, best, (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255))

    # ---- tinh chỉnh theo ô vuông nhỏ ----
    def anchor_offset(self, norm: np.ndarray, x: float, y: float, search: int = 45):
        a = self._anchor_tpl.shape[0]
        x0, y0 = int(x - a / 2 - search), int(y - a / 2 - search)
        x1, y1 = int(x + a / 2 + search), int(y + a / 2 + search)
        x0, y0 = max(0, x0), max(0, y0)
        roi = norm[y0:y1, x0:x1]
        if roi.shape[0] < a or roi.shape[1] < a:
            return np.zeros(2), 0.0
        res = cv2.matchTemplate(roi, self._anchor_tpl, cv2.TM_CCOEFF_NORMED)
        _, conf, _, loc = cv2.minMaxLoc(res)
        fx, fy = x0 + loc[0] + a / 2, y0 + loc[1] + a / 2
        if conf < 0.55:
            return np.zeros(2), float(conf)
        return np.array([fx - x, fy - y]), float(conf)

    def _offsets(self, norm, anchors):
        return [self.anchor_offset(norm, ax, ay) for ax, ay in anchors]

    @staticmethod
    def _interp(offs, anchors, y):
        (o1, c1), (o2, c2) = offs
        if c1 < 0.55 and c2 < 0.55:
            return np.zeros(2)
        if c1 < 0.55:
            return o2
        if c2 < 0.55:
            return o1
        y1, y2 = anchors[0][1], anchors[1][1]
        t = np.clip((y - y1) / (y2 - y1), 0, 1)
        return o1 * (1 - t) + o2 * t

    # ---- đo ô tròn ----
    def darkness(self, ink: np.ndarray, cx: float, cy: float, search: int = 3):
        """Độ đậm trung bình (0..255) trong lõi ô tròn; dò lệch ±search px để bù sai số nhỏ."""
        r_in = int(self.r * 0.62)
        best, bx, by = -1.0, cx, cy
        for dy in range(-search, search + 1):
            for dx in range(-search, search + 1):
                x, y = int(round(cx + dx)), int(round(cy + dy))
                patch = ink[y - r_in:y + r_in + 1, x - r_in:x + r_in + 1]
                if patch.shape != (2 * r_in + 1, 2 * r_in + 1):
                    continue
                v = float(patch[self._disk(r_in)].mean())
                if v > best:
                    best, bx, by = v, x, y
        return max(best, 0.0), (bx, by)

    _disk_cache: dict = {}

    def _disk(self, r):
        if r not in self._disk_cache:
            yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
            self._disk_cache[r] = (xx ** 2 + yy ** 2) <= r * r
        return self._disk_cache[r]

    # ---- quy trình chính ----
    def read(self, image_path: str, num_questions: int = 120) -> OMRResult:
        img = read_image(image_path)
        warped = self.warp(img)
        gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
        norm = flatten_illumination(gray, 61)
        ink = 255 - norm  # 0 = giấy trắng, cao = mực/chì

        # Gom toạ độ tất cả các ô cần đo
        groups = []  # (kind, key, [(label, x, y)])
        for name in ("student_id", "variant"):
            g = self.L[name]
            offs = self._offsets(norm, g["anchors"])
            for ci, x in enumerate(g["xs"]):
                cells = []
                for di, y in enumerate(g["ys"]):
                    o = self._interp(offs, g["anchors"], y)
                    cells.append((str(di), x + o[0], y + o[1]))
                groups.append((name, ci, cells))
        for blk in self.L["answer_blocks"]:
            offs = self._offsets(norm, blk["anchors"])
            for ri, y in enumerate(blk["ys"]):
                q = blk["first_question"] + ri
                if q > num_questions:
                    continue
                o = self._interp(offs, blk["anchors"], y)
                groups.append(("answer", q, [(OPTIONS[k], x + o[0], y + o[1]) for k, x in enumerate(blk["xs"])]))

        measured = []
        for kind, key, cells in groups:
            vals = [(lbl, *self.darkness(ink, x, y)) for lbl, x, y in cells]
            measured.append((kind, key, vals))

        all_vals = np.array([v[1] for _, _, vals in measured for v in vals])
        empty_level = float(np.percentile(all_vals, 50))
        hi = float(np.percentile(all_vals, 99.5))
        # Ngưỡng: cách mức ô trống ít nhất 45 đơn vị, hoặc 40% quãng tới ô đậm nhất
        thresh = empty_level + max(45.0, 0.40 * (hi - empty_level))

        vis = warped.copy()
        warnings = []
        sid, var, answers = {}, {}, {}
        for kind, key, vals in measured:
            marked = [v for v in vals if v[1] >= thresh]
            if len(marked) > 1:
                # Giữ ô đậm nhất nếu các ô khác chỉ là vết mờ / tẩy chưa sạch
                marked.sort(key=lambda v: -v[1])
                top = marked[0][1]
                if marked[1][1] < empty_level + 0.55 * (top - empty_level):
                    marked = marked[:1]
            if kind == "answer":
                if not marked:
                    answers[key] = None
                elif len(marked) == 1:
                    answers[key] = marked[0][0]
                else:
                    answers[key] = "*"
                    warnings.append(f"Câu {key}: tô nhiều hơn một ô")
            else:
                target = sid if kind == "student_id" else var
                target[key] = marked[0][0] if len(marked) == 1 else "?"
            for lbl, d, (x, y) in vals:
                color = (0, 0, 0)
                if any(m[0] == lbl for m in marked):
                    color = (98, 114, 79) if len(marked) == 1 else (63, 71, 168)
                    cv2.circle(vis, (x, y), int(self.r + 4), color, 3)
                elif d >= thresh * 0.75:
                    cv2.circle(vis, (x, y), int(self.r + 3), (85, 124, 194), 2)  # gần ngưỡng
                else:
                    cv2.circle(vis, (x, y), 2, (190, 180, 166), -1)

        student_id = "".join(sid[i] for i in sorted(sid))
        variant = "".join(var[i] for i in sorted(var))
        if "?" in student_id:
            warnings.append("Số báo danh có cột tô thiếu hoặc tô nhiều ô")
        if "?" in variant:
            warnings.append("Mã đề có cột tô thiếu hoặc tô nhiều ô")

        return OMRResult(
            student_id=student_id, variant=variant, answers=answers, warnings=warnings, annotated=vis,
            debug={"empty_level": round(empty_level, 1), "threshold": round(thresh, 1), "darkest": round(hi, 1)},
        )


_engine: OMREngine | None = None


def read_sheet(image_path: str, num_questions: int = 120) -> OMRResult:
    global _engine
    if _engine is None:
        _engine = OMREngine()
    return _engine.read(image_path, num_questions)


def grade(answers: dict, answer_key: dict, num_questions: int):
    """So đáp án đọc được với đáp án đúng. Trả về (số câu đúng, điểm thang 10, chi tiết)."""
    details, correct = [], 0
    for q in range(1, num_questions + 1):
        user = answers.get(q)
        key = answer_key.get(str(q)) or answer_key.get(q)
        ok = user is not None and user != "*" and user == key
        correct += ok
        details.append({
            "num": q,
            "user_ans": {None: "Trống", "*": "Nhiều"}.get(user, user),
            "correct_ans": key or "---",
            "is_correct": ok,
        })
    score = round(correct / num_questions * 10, 2) if num_questions else 0.0
    return correct, score, details
