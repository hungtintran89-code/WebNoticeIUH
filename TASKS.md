# Nhiệm vụ — IUH Watch

## Đã triển khai trên nhánh `feat/public-subscriptions-rebased`

- [x] Một worker IUH dùng tài khoản riêng đã lưu, giữ OCR và bộ đọc hoạt động.
- [x] Giao diện công khai hai thẻ Telegram/Email, không có form MSSV và mật khẩu IUH.
- [x] Telegram `/start` bật và `/stop` hủy theo từng chat cá nhân.
- [x] Email gửi mã 6 số bằng Brevo HTTPS khi có API key; Gmail SMTP là lựa chọn local. Sau xác nhận hiện nút nhận hoặc hủy theo database.
- [x] Hủy Email phải xác nhận mã lần nữa; giới hạn xin mã và nhập sai.
- [x] Hàng gửi riêng mỗi người, thử lại khi gửi lỗi, hủy tin còn chờ khi bỏ nhận.
- [x] Cấu hình `.env.example`, Render và CI một job cơ bản.
- [x] Ghi hướng dẫn và tiến độ để tiếp tục sau khi ngắt phiên.

## Bước cần thực hiện sau khi nhận nhánh

- [x] Đã đo 100 lần đăng nhập IUH thật: 98 thành công, 2 lỗi được phân tích và sửa OCR; bản cuối 32/32. Xem báo cáo cục bộ trong `data/benchmark-100-20261231/` và PROGRESS.md.
- [ ] Trên Brevo, anh tạo API key và xác minh địa chỉ gửi. Trên Render đặt `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`; không gửi key vào chat và không commit `.env`. Gmail App Password chỉ cần nếu dùng SMTP local.
- [ ] Anh kiểm tra mã email, nút đăng ký/hủy, bot Start/Stop và một tin IUH mới thực tế.
- [ ] Theo dõi CI trên GitHub sau khi push/PR; sửa lỗi phát hiện được.

Xem [README.md](README.md), [Y_TUONG_CHINH.md](Y_TUONG_CHINH.md) và [PROGRESS.md](PROGRESS.md).
