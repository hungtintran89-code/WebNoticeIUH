# Tiến độ — IUH Watch

> Cập nhật: **22:20 30/12/2026, giờ Việt Nam**.
> Trạng thái: **đã push và CI xanh**; còn xác minh Telegram thật.
> Sau mất điện: đọc file này và [Y_TUONG_CHINH.md](Y_TUONG_CHINH.md), rồi kiểm tra mã và tiến trình thực tế. Không giả định server còn chạy.

## Yêu cầu đã chốt

- Web tối giản: mở localhost thấy ngay MSSV, mật khẩu IUH, Nhận thông báo / Dừng nhận.
- Đọc mục Đăng ký tham gia, lưu database; có bài mới sau khi bật thì gửi Telegram đã liên kết.
- Ưu tiên tool đọc captcha, đăng nhập và lấy thông báo. CI vừa đủ, một job, không ép format/coverage.
- Repo: https://github.com/hungtintran89-code/WebNoticeIUH.git. Commit/push theo từng mốc.
- Cập nhật file này sau mỗi mốc quan trọng. Không ghi mật khẩu, token, cookie hoặc mã Start vào tài liệu.

## Đã làm

- OCR cục bộ với hai mô hình ONNX, đối chiếu biến thể ảnh; CSRF/captcha/cookie cùng phiên. Không bảo đảm đúng mọi captcha; giới hạn thử và có thời gian chờ khi lỗi.
- Đọc đúng bảng đăng ký, dùng ID popup ổn định; đổi số người đăng ký không tạo bài mới.
- SQLite/PostgreSQL: settings, seen, events, notification_outbox. Lưu snapshot và xếp hàng cùng giao dịch.
- Bật lần đầu lấy mốc; bài mới xếp hàng; quét lại không gửi trùng. Dừng hủy hàng chờ; bật lại không gửi dồn.
- Giữ tin lỗi để thử lại có khoảng chờ; khóa database và phiên bản cấu hình tránh công việc cũ ghi đè khi đổi tài khoản/dừng.
- Telegram: token trên web hoặc .env; liên kết Start hết hạn, chỉ nhận đúng chat cá nhân. Không xóa webhook có sẵn.
- Một lệnh app.py chạy web + worker nền. Localhost mở trực tiếp form; public host vẫn yêu cầu mật khẩu quản trị.
- Giao diện một trang đã kiểm tra desktop/mobile, không tràn ngang; tài nguyên font/icon đóng gói sẵn.
- README.md, .env.example, create_env.py đã cập nhật theo luồng tối giản.
- CI một job: dependency, cú pháp, loại file riêng tư, test offline, smoke mô hình OCR thật và HTTP local. Không bắt format, coverage, audit hoặc test trình duyệt.
- Workflow tick chỉ chạy thủ công; chưa bật lịch GitHub khi chưa cấu hình deployment/secrets. Worker local vẫn hoạt động.

## Bằng chứng gần nhất

### Thực tế

- **22:13 ngày 30/12/2026**: xóa cookie lưu để bắt buộc đăng nhập lại; dùng web local yêu cầu worker đăng nhập IUH và đọc bảng thành công.
- Kết quả: **1 hoạt động**, nhận tin **tắt**, **0 gửi**, **0 chờ**. Localhost mở thẳng hai ô IUH.
- Bằng chứng riêng trên máy: data/ui-verification/live-check.json (không đưa lên Git).
- Đợt 21:32 cùng ngày cũng đọc được 1 hoạt động.
- Đây là các lượt xác minh chức năng, không phải phép đo độ chính xác OCR hiện tại trên 50 mẫu độc lập.

### Tự động / giả lập

- **57/57 test Python đạt**, coverage tham khảo 87%; không đặt ngưỡng coverage trong CI.
- Smoke test: nạp cả hai mô hình thật, loại ảnh trắng, chạy HTTP local và kiểm tra CSRF đạt.
- **6/6 test trình duyệt đạt** (3 luồng trên desktop và mobile): form trực tiếp, bài mới/gửi một lần/dừng-bật lại, liên kết Start. IUH/Telegram giả lập, database tạm, không gửi tin thật.
- Đã xem ảnh chụp mobile, xác nhận form tối giản hiển thị đúng. Ảnh trong test-results/ (không đưa lên Git).
- pip check đạt trong .venv-ci. Lint, Bandit và audit đã chạy tham khảo; không phải cổng chặn CI.
- Phạm vi test: mốc, bài mới, trùng, bảng rỗng, retry Telegram, dừng khi fetch, đổi tài khoản, lease database, liên kết sai/hết hạn, bảo vệ public host, không lộ token qua lỗi.

## Git và việc còn lại

- Đã khởi tạo nhánh main, remote origin đúng repo. .env, data/, database, môi trường ảo và log bị Git bỏ qua.
- Đã commit và push bản đầu tiên: `90282ff` — `feat: add minimal IUH notice watcher and core CI`.
- GitHub Actions đã chạy thật trên Ubuntu/Python 3.13: **một job thành công, tất cả bước đạt**, gồm test nghiệp vụ và nạp hai mô hình OCR. [Run 52779144716](https://github.com/hungtintran89-code/WebNoticeIUH/actions/runs/52779144716).
- GitHub cảnh báo mô hình common.onnx lớn hơn mức khuyến nghị 50 MB; push vẫn thành công. Không đổi cách tải mô hình trong mốc này.
- **Thiếu cấu hình Telegram thật**: chưa xác minh tin thử đến đúng người nhận. Điền TELEGRAM_BOT_TOKEN trong .env hoặc web; liên kết Start hoặc đặt TELEGRAM_CHAT_ID. Không gửi token trong chat.
- Khi có bot: xác minh nơi nhận, gửi tin ghi rõ kiểm thử; giữ riêng dữ liệu giả với hoạt động IUH thật.
- Không đánh dấu toàn bộ task xong khi Telegram thật chưa được xác minh.

## File chính

| File | Vai trò |
|---|---|
| app.py, templates/, static/ | Web tối giản, cấu hình, trạng thái trực tiếp |
| watcher.py, captcha_ocr.py | Đăng nhập/OCR, đọc bảng, gửi hàng đợi |
| worker.py | Vòng nền, kiểm tra thủ công, heartbeat |
| store.py, configuration.py, crypto.py | Database, khóa, cấu hình mã hóa |
| telegram_api.py, telegram_link.py | Bot API, liên kết Start |
| tools/, tests/ | Kiểm tra chức năng và smoke; trình duyệt tùy chọn |
| .github/workflows/ci.yml | CI một job |
| data/watch.sqlite3 | Database thật, không xóa để làm sạch |

## Chạy lại sau mất điện

```powershell
cd C:\TaiLieuHoc\Project\ToolReadCaptcha
.\.venv-ci\Scripts\python.exe app.py
```

- Bản đã kiểm tra gần nhất dùng .venv-ci; .venv cũ chưa được đồng bộ dependency. Cài mới theo README.md vào .venv cũng được.
- Mở http://127.0.0.1:5000/. App tự chạy worker; không cần chạy thêm worker.py.
- Trước khi mở thêm server, kiểm tra /health và xác minh tiến trình đang giữ cổng. Không tắt tiến trình không rõ nguồn gốc.
- Bản server thật hiện tại đã khởi động lại sau khi sửa giao diện/local-access. Không bật auto-reload.
- Giữ nguyên DATA_ENCRYPTION_KEY; sao lưu riêng database và khóa. Không đưa .env lên Git.
- Sau khi tiến trình chết đột ngột, lease cũ có thể cần khoảng 5 phút hết hạn; không xóa khóa khi có worker khác còn chạy.

## Nhật ký mốc

| Thời điểm (VN) | Mốc |
|---|---|
| 30/12/2026, 21:32 | Đọc IUH thật, lưu 1 hoạt động |
| 30/12/2026, 21:45 | Tạo tài liệu ý tưởng/tiến độ; thu gọn web theo yêu cầu |
| 30/12/2026, sau 22:08 | 57 test, smoke OCR/HTTP đạt; giảm CI theo phản hồi mới |
| 30/12/2026, 22:13 | Đăng nhập mới IUH thành công; 6 test trình duyệt đạt |
| 30/12/2026, 22:20 | Push 90282ff thành công; CI một job xanh trên GitHub; kiểm tra lại cấu hình Telegram vẫn trống |
