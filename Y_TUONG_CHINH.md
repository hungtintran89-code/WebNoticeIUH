# Ý tưởng chính — IUH Watch

## Mục tiêu

Một tài khoản IUH của người vận hành chạy trong worker để đọc mục **Đăng ký tham gia**. Mọi người nhận cùng nội dung hoạt động mới. Trang công khai chỉ chọn nơi nhận, không thu thập MSSV hay mật khẩu IUH của người dùng.

## Giao diện

Hai thẻ rõ ràng: **Telegram** bên trái, **Email** bên phải; trên điện thoại xếp dọc.

- Telegram: nút mở bot, Start hoặc `/start` để nhận, `/stop` để hủy. Bot trả lời trạng thái ngay trong chat. Web không đoán trạng thái Telegram khi chưa biết chat ID.
- Email: nhập địa chỉ, nhận mã 6 số, nhập mã để chứng minh sở hữu hộp thư. Sau đó web tra database và hiện đúng một hành động: **Đăng ký nhận** nếu chưa bật, **Hủy nhận** nếu đã bật. Hủy cần thêm mã xác nhận gửi vào hộp thư đó. Người dùng có thể đổi email bằng form trên cùng thẻ.

## Luồng dữ liệu

Worker giữ cookie và tài khoản IUH riêng, dùng OCR cục bộ cho CAPTCHA, lấy ID hoạt động ổn định trong bảng đăng ký. Lần quét đầu tạo mốc. ID mới được lưu vào outbox và phân phối thành `deliveries` cho từng người đang bật nhận. Tin lỗi được thử lại với khoảng chờ. Bỏ nhận sẽ hủy tin còn chờ của riêng người đó.

`subscribers` lưu cặp kênh/địa chỉ và cờ bật. `email_challenges` lưu mã băm, hạn 10 phút, số lần nhập và thời điểm được xin mã tiếp. `settings` giữ thông tin worker đã mã hóa. `events` và `seen` giữ hoạt động và mốc. Database PostgreSQL bền vững cần dùng khi triển khai.

## Vận hành

Gmail App Password được đặt trong `SMTP_APP_PASSWORD`; địa chỉ gửi trong `SMTP_USER`. Bot token đặt trong `TELEGRAM_BOT_TOKEN`. Tài khoản worker từ database cũ tiếp tục được dùng; database mới lấy `IUH_USERNAME` và `IUH_PASSWORD` trong môi trường lúc khởi động. Không đưa các giá trị này vào Git hoặc web công khai.

Worker và bot polling cần máy chủ chạy liên tục. Render free ngủ thì không có lượt quét hoặc nhận lệnh trong lúc ngủ. Có thể chuyển sang máy chủ luôn chạy hoặc một tiến trình worker riêng sau khi xác minh chức năng.

## Phạm vi xác minh hiện tại

Phiên thay đổi này theo yêu cầu không chạy test cục bộ. CI cơ bản chạy sau khi push/PR; cần anh cấu hình Gmail App Password và kiểm tra nhận mã, Start bot, hủy nhận, và tin IUH mới thật. OCR không cam kết đúng mọi ảnh CAPTCHA.
