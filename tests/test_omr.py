"""Kiểm thử bộ máy OMR.

Chạy:  venv/bin/python -m unittest tests.test_omr -v

- Phiếu giả lập: tô ngẫu nhiên lên ảnh mẫu thật, rồi làm méo phối cảnh, xoay, đổ bóng,
  làm mờ, thêm nhiễu và nén JPEG như ảnh chụp điện thoại.
- Ảnh thật: static/uploads/IMG_1569.HEIC (nếu có).
"""
import os
import random
import tempfile
import unittest

import cv2
import numpy as np

from core.omr_engine import OMREngine, OMRError, grade, load_layout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "tests", "fixtures", "template_1650.png")
REAL_PHOTO = os.path.join(ROOT, "static", "uploads", "IMG_1569.HEIC")
L = load_layout()


def fill(img, x, y, rng, strength=1.0, r=12):
    """Tô một ô như bút chì: không tròn hoàn hảo, đậm nhạt không đều."""
    jitter = rng.uniform(-2, 2), rng.uniform(-2, 2)
    shade = int(255 - 210 * strength)
    cv2.ellipse(img, (int(x + jitter[0]), int(y + jitter[1])), (r + rng.randint(-1, 2), r + rng.randint(-2, 1)),
                rng.uniform(0, 180), 0, 360, (shade, shade, shade), -1)


def make_sheet(rng, num_q=40, sid="123456", variant="102", blanks=(), multi=(), faint=()):
    img = cv2.cvtColor(cv2.imread(TEMPLATE, cv2.IMREAD_GRAYSCALE), cv2.COLOR_GRAY2BGR)
    for ci, d in enumerate(sid):
        if d != "_":
            fill(img, L["student_id"]["xs"][ci], L["student_id"]["ys"][int(d)], rng)
    for ci, d in enumerate(variant):
        fill(img, L["variant"]["xs"][ci], L["variant"]["ys"][int(d)], rng)
    truth = {}
    for blk in L["answer_blocks"]:
        for ri, y in enumerate(blk["ys"]):
            q = blk["first_question"] + ri
            if q > num_q:
                continue
            if q in blanks:
                truth[q] = None
                continue
            k = rng.randrange(4)
            fill(img, blk["xs"][k], y, rng, strength=0.55 if q in faint else rng.uniform(0.8, 1.0))
            truth[q] = "ABCD"[k]
            if q in multi:
                fill(img, blk["xs"][(k + 2) % 4], y, rng)
                truth[q] = "*"
    return img, truth


def photograph(img, rng, angle=0.0, persp=0.04, shadow=True, blur=1.2, noise=6, scale=0.75, quality=80, rot90=0):
    """Biến ảnh phẳng thành 'ảnh chụp': đặt lên nền bàn, nghiêng, méo phối cảnh, bóng đổ, mờ, nhiễu, JPEG."""
    h, w = img.shape[:2]
    pad = 220
    canvas = np.full((h + 2 * pad, w + 2 * pad, 3), (70, 95, 120), np.uint8)  # mặt bàn gỗ
    canvas[pad:pad + h, pad:pad + w] = img
    H, W = canvas.shape[:2]
    src = np.float32([[pad, pad], [pad + w, pad], [pad + w, pad + h], [pad, pad + h]])
    d = persp * w
    dst = src + np.float32([[rng.uniform(-d, d), rng.uniform(-d, d)] for _ in range(4)])
    M = cv2.getPerspectiveTransform(src, dst)
    R = np.vstack([cv2.getRotationMatrix2D((W / 2, H / 2), angle, 1.0), [0, 0, 1]])
    out = cv2.warpPerspective(canvas, R @ M, (W, H), borderValue=(70, 95, 120)).astype(np.float32)
    if shadow:  # bóng tay / điện thoại che một phần
        mask = np.zeros((H, W), np.float32)
        x0 = rng.randint(W // 5, W // 2)
        cv2.rectangle(mask, (x0, rng.randint(H // 3, H // 2)), (x0 + W // 3, H), 1.0, -1)
        mask = cv2.GaussianBlur(mask, (0, 0), 40)
        out *= (1 - 0.5 * mask)[..., None]
        grad = np.linspace(1.0, 0.8, W, dtype=np.float32)[None, :, None]  # ánh sáng lệch một phía
        out *= grad
    if blur:
        out = cv2.GaussianBlur(out, (0, 0), blur)
    out += np.random.default_rng(rng.randint(0, 10 ** 6)).normal(0, noise, out.shape).astype(np.float32)
    out = np.clip(out, 0, 255).astype(np.uint8)
    out = cv2.resize(out, (int(W * scale), int(H * scale)), interpolation=cv2.INTER_AREA)
    out = np.ascontiguousarray(np.rot90(out, rot90))
    ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


class OMRSyntheticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = OMREngine()
        cls.tmp = tempfile.mkdtemp()

    def _read(self, img, num_q):
        p = os.path.join(self.tmp, "sheet.jpg")
        cv2.imwrite(p, img)
        return self.engine.read(p, num_q)

    def _check(self, seed, num_q=40, **photo):
        rng = random.Random(seed)
        sid = "".join(str(rng.randrange(10)) for _ in range(6))
        variant = "".join(str(rng.randrange(10)) for _ in range(3))
        img, truth = make_sheet(rng, num_q, sid, variant, blanks={5, 17}, multi={9})
        res = self._read(photograph(img, rng, **photo), num_q)
        self.assertEqual(res.student_id, sid, f"seed {seed}")
        self.assertEqual(res.variant, variant, f"seed {seed}")
        wrong = {q: (truth[q], res.answers.get(q)) for q in truth if truth[q] != res.answers.get(q)}
        self.assertEqual(wrong, {}, f"seed {seed}: sai {wrong}")

    def test_clean_flat_scan(self):
        rng = random.Random(1)
        img, truth = make_sheet(rng, 120, "987654", "305")
        res = self._read(img, 120)
        self.assertEqual((res.student_id, res.variant), ("987654", "305"))
        self.assertEqual(res.answers, truth)

    def test_phone_photos_varied(self):
        cases = [
            dict(angle=0, persp=0.03),
            dict(angle=4, persp=0.05),
            dict(angle=-6, persp=0.06, blur=1.8),
            dict(angle=2, persp=0.08, noise=10, quality=60),
            dict(angle=-3, persp=0.04, scale=0.5),            # ảnh độ phân giải thấp
            dict(angle=2, persp=0.03, rot90=1),               # chụp ngang
            dict(angle=-2, persp=0.03, rot90=2),              # chụp ngược đầu
        ]
        for i, c in enumerate(cases):
            with self.subTest(case=c):
                self._check(100 + i, num_q=60, **c)

    def test_many_random_seeds(self):
        for seed in range(200, 215):
            with self.subTest(seed=seed):
                rng = random.Random(seed)
                self._check(seed, num_q=rng.choice([20, 40, 50, 120]),
                            angle=rng.uniform(-8, 8), persp=rng.uniform(0.02, 0.07),
                            blur=rng.uniform(0.5, 2.0), noise=rng.uniform(3, 10))

    def test_browser_shrunk_sizes(self):
        """Trình duyệt thu nhỏ ảnh trước khi gửi — ô góc không được lẫn với ô vuông nhỏ ở mọi cỡ ảnh."""
        for seed in (5, 305, 405):
            rng = random.Random(seed)
            img, truth = make_sheet(rng, 40, "100005", "602")
            photo = photograph(img, rng, angle=rng.uniform(-5, 5), persp=0.05, scale=1.0)
            for long_side in (2400, 2200, 2000, 1800, 1600):
                with self.subTest(seed=seed, size=long_side):
                    s = long_side / max(photo.shape[:2])
                    res = self._read(cv2.resize(photo, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), 40)
                    self.assertEqual((res.student_id, res.variant), ("100005", "602"))
                    self.assertEqual(res.answers, truth)

    def test_faint_pencil_still_counts(self):
        rng = random.Random(7)
        img, truth = make_sheet(rng, 30, "111222", "101", faint={3, 4, 22})
        res = self._read(photograph(img, rng, angle=2), 30)
        self.assertEqual(res.answers, truth)

    def test_blank_sheet_reads_nothing(self):
        img = cv2.cvtColor(cv2.imread(TEMPLATE, cv2.IMREAD_GRAYSCALE), cv2.COLOR_GRAY2BGR)
        rng = random.Random(3)
        res = self._read(photograph(img, rng, angle=1), 40)
        self.assertEqual(res.student_id, "??????")
        self.assertEqual(res.variant, "???")
        self.assertTrue(all(v is None for v in res.answers.values()))

    def test_missing_sbd_digit_is_question_mark(self):
        rng = random.Random(11)
        img, _ = make_sheet(rng, 10, "12345_", "204")
        res = self._read(photograph(img, rng), 10)
        self.assertEqual(res.student_id, "12345?")

    def test_not_a_sheet_gives_friendly_error(self):
        noise = np.random.default_rng(0).integers(0, 255, (900, 700, 3), dtype=np.uint8)
        with self.assertRaises(OMRError):
            self._read(noise, 40)


class OMRRealPhotoTests(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(REAL_PHOTO), "không có ảnh thật")
    def test_real_photo_with_shadow(self):
        res = OMREngine().read(REAL_PHOTO, 40)
        self.assertEqual(res.variant, "101")
        self.assertEqual(res.student_id, "10008?")   # cột thứ 6 trên phiếu thật để trống
        self.assertEqual(res.answers[1], "A")
        self.assertEqual(res.answers[2], "B")
        self.assertTrue(all(res.answers[q] is None for q in range(3, 41)))


class GradeTests(unittest.TestCase):
    def test_grade(self):
        correct, score, details = grade({1: "A", 2: "*", 3: None, 4: "D"}, {"1": "A", "2": "B", "3": "C", "4": "D"}, 4)
        self.assertEqual((correct, score), (2, 5.0))
        self.assertEqual([d["user_ans"] for d in details], ["A", "Nhiều", "Trống", "D"])


if __name__ == "__main__":
    unittest.main()
