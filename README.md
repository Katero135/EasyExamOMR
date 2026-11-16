# EasyExam

Web hỗ trợ giảng viên: soạn đề trắc nghiệm, xáo thành nhiều mã đề, in phiếu trả lời, rồi chấm phiếu bằng ảnh chụp (OMR) và quản lý điểm theo lớp.

## Tính năng

- **Lớp học và bảng điểm học phần** (`core/gradebook.py`, mẫu `static/Mau_DSLop.xlsx` theo mẫu của khoa):
  - **Nhập từ Excel:** đọc học phần, lớp, số tín chỉ, học kỳ, năm học, giảng viên, trọng số điểm, danh sách sinh viên, điểm QT và điểm thi (nếu có). File nhiều sheet thì mỗi sheet là một lớp; sheet mẫu chưa điền bị bỏ qua.
  - **Tính điểm giống công thức Excel của khoa:**
    - Tổng kết = ROUND(QT × 0,3 + Thi × 0,7; 1), trọng số sửa được cho từng lớp.
    - Điểm chữ theo hệ 4: F < 4 ≤ D ≤ 4,9 < D+ ≤ 5,4 < C ≤ 5,9 < C+ ≤ 6,9 < B ≤ 7,9 < B+ ≤ 8,4 < A.
    - Đạt khi tổng kết ≥ 4. Trang lớp hiện kết luận "Cộng danh sách gồm … sinh viên: … đạt, … không đạt".
    - Điểm thi lấy từ kết quả chấm OMR hoặc nhập tay.
  - **Xuất bảng điểm** đúng mẫu của khoa:
    - Bảng tự giãn theo sĩ số.
    - Giữ công thức tổng kết, hệ 4, đếm đạt / không đạt, và dòng ngày tháng tự cập nhật (`TODAY()`).
    - Kết quả được ghi sẵn trong ô, nên xem nhanh trên Finder, Mail hay điện thoại cũng thấy đúng.
- **Đề thi:** dán đề gốc, tự xáo thành nhiều mã đề, xem trước từng mã đề, tải file Word đề và PDF phiếu trả lời.
- **Chấm bài OMR:**
  - Tải nhiều ảnh cùng lúc (JPG, PNG, HEIC). Server chấm 3 phiếu song song, khoảng 0,2 giây mỗi phiếu.
  - **Quét trực tiếp bằng camera:** trình duyệt tự nhận ra 4 ô góc của phiếu và vẽ khung xanh. Có 2 chế độ, đổi bằng nút ở cuối màn hình (web nhớ lựa chọn cho lần sau):
    - **Tự chụp:** giữ phiếu yên khoảng 0,5 giây là tự chụp và chấm. Rút phiếu ra rồi đưa tờ tiếp theo vào.
    - **Bấm chụp:** căn phiếu vào khung rồi bấm nút tròn (hoặc phím Space).
  - Quét xong hiện thông báo nhỏ: tên sinh viên, MSSV, mã đề, số câu đúng và điểm.
  - Chấm được ảnh chụp nghiêng, xoay ngang, ngược đầu, có bóng tay.
  - SBD hoặc mã đề không khớp thì web hỏi chọn tay. Chấm lại cùng sinh viên thì điểm được ghi đè, không bị trùng.

## Chạy trên máy

Cần Python 3.11 trở lên.

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/uvicorn app:app --port 8000 --reload
```

Mở http://localhost:8000. Lần chạy đầu, web tự tạo file dữ liệu `omr_system.db`. Web không có tài khoản tạo sẵn, nên hãy bấm **Đăng ký** để tạo tài khoản giảng viên.

## Bảo mật

- **Mật khẩu** được mã hoá một chiều bằng PBKDF2-SHA256 (`core/security.py`). Kể cả người có file database cũng không đọc ra được mật khẩu gốc. Database cũ còn mật khẩu dạng chữ thường sẽ tự được mã hoá khi web khởi động; người dùng vẫn đăng nhập bằng mật khẩu cũ.
- **Phiên đăng nhập:** cookie chỉ chứa một mã ngẫu nhiên, lưu ở bảng `sessions` trên server, hết hạn sau 7 ngày. Đăng xuất thì mã bị huỷ. Đổi mật khẩu thì các thiết bị khác bị đăng xuất.
- **Bắt buộc đăng nhập:** mọi API (trừ đăng nhập, đăng ký, đăng xuất), file tải về và ảnh phiếu đã chấm đều cần đăng nhập.
- **Dữ liệu riêng từng giảng viên:** mỗi lớp và đề gắn với người tạo (cột `owner`). Giảng viên khác không xem, sửa, xuất, chấm hay tải được.
  - Dữ liệu tạo trước khi có phân quyền được giao cho tài khoản đầu tiên của hệ thống.
  - Xoá tài khoản thì xoá luôn lớp, sinh viên, điểm và đề của tài khoản đó.
- **Ít lưu file nhạy cảm:**
  - Ảnh gốc phiếu bị xoá ngay sau khi chấm; chỉ giữ ảnh đã đánh dấu kết quả, tên file ngẫu nhiên 128 bit.
  - File Excel danh sách lớp bị xoá ngay sau khi đọc.
  - File Excel bảng điểm được tạo ngay khi tải, không lưu lại trên server.

> **Camera:** trình duyệt chỉ cho mở camera trên trang **HTTPS**, hoặc `localhost` trên chính máy đang chạy web. Muốn quét bằng điện thoại thì web phải chạy trên một địa chỉ HTTPS (ví dụ sau khi deploy).

## Kiểm thử

```bash
venv/bin/python -m unittest discover tests -v
```

- `tests/test_excel.py` (8 test): đọc file danh sách lớp — file mẫu chưa điền bị từ chối, đọc được nhiều kiểu bố trí (nhãn và giá trị cùng ô hoặc ô bên cạnh, cột “Họ và tên” gộp hay “Họ” + “Tên” tách).
- `tests/test_omr.py` (10 nhóm): Phiếu giả lập được làm méo, xoay, đổ bóng, làm mờ, thêm nhiễu và nén JPEG giống ảnh chụp điện thoại. Có thêm một ảnh chụp thật, nhưng chỉ chạy được nếu có file `static/uploads/IMG_1569.HEIC`; file này không được đưa lên GitHub.

Thư mục `test_samples/` có 4 ảnh phiếu mẫu để thử bằng tay trên web.

## Cấu trúc thư mục

| Đường dẫn | Nội dung |
|---|---|
| `app.py` | Toàn bộ API (FastAPI) và trang web |
| `core/omr_engine.py` | Bộ máy đọc phiếu: tìm 4 góc → nắn phẳng → đọc từng ô → chấm điểm |
| `core/omr_layout.json` | Toạ độ các ô trên phiếu, đo tự động từ `template_sheet.pdf` |
| `core/security.py` | Mã hoá và kiểm tra mật khẩu |
| `core/exam_parser.py` | Đọc đề gốc, xáo đề, xuất Word/PDF |
| `database/db.py` | Tạo bảng SQLite |
| `templates/` | Giao diện (`index.html`, `login.html`) |
| `static/js/` | `app.js` (logic trang), `sheet-detect.js` (tìm góc phiếu trong trình duyệt khi quét camera), `motion.js`, `illustrations.js`, `common.js` |
| `static/css/app.css` | Giao diện |
| `static/vendor/` | GSAP, Lenis (đã copy sẵn; `package.json` chỉ ghi lại phiên bản, không cần `npm install`) |
| `tools/build_omr_layout.py` | Đo lại `omr_layout.json` khi đổi mẫu phiếu |
| `tests/` | Kiểm thử OMR |

## Không đưa lên GitHub (đã khai báo trong `.gitignore`)

- `venv/`: cài lại được bằng `requirements.txt`.
- `*.db`: tài khoản, danh sách lớp, điểm sinh viên.
- `static/uploads/`: ảnh phiếu của sinh viên, file đề và phiếu đã tạo.

## Chạy trên Vercel + Supabase

- **Dữ liệu:** có biến môi trường `DATABASE_URL` (chuỗi kết nối Supabase) thì web dùng PostgreSQL; không có thì dùng file `omr_system.db` trên máy như cũ. Bảng tự tạo ở lần chạy đầu và được bật RLS để chặn truy cập qua API công khai của Supabase.
- **File:** web không lưu file nào trên máy chủ. File Word của từng mã đề và phiếu PDF được tạo lại mỗi lần tải. Ảnh phiếu đã chấm gửi thẳng về trình duyệt để xem ngay, không lưu lại.
- **Cấu hình:** `vercel.json` đặt máy chủ ở Singapore (`sin1`), gần Supabase Singapore. `.vercelignore` bỏ `venv`, test, ảnh mẫu, file `.db`.
- **Giới hạn ảnh:** mỗi lần gửi tối đa khoảng 4,5 MB. Ảnh đã được trình duyệt thu nhỏ còn khoảng 0,3–1 MB nên không sao. Riêng ảnh HEIC mở bằng Chrome đang gửi nguyên file, có thể vượt mức này.
- **Camera:** chạy được ngay trên Vercel vì đã có HTTPS, và việc tìm góc phiếu diễn ra trong trình duyệt.
