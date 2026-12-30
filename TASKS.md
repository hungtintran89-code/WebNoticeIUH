# Nhiệm vụ — IUH Watch

Theo dõi toàn bộ yêu cầu đang làm; bằng chứng chi tiết và hướng dẫn chạy lại nằm trong [PROGRESS.md](PROGRESS.md). Thiết kế đã chốt nằm trong [Y_TUONG_CHINH.md](Y_TUONG_CHINH.md).

## Đã xác minh

- [x] Mở localhost thấy ngay MSSV và mật khẩu, không cần màn quản trị riêng.
- [x] Giao diện một trang với Nhận thông báo / Dừng nhận, Telegram và danh sách thu gọn.
- [x] Đăng nhập IUH thật và lưu danh sách mục Đăng ký tham gia vào database.
- [x] Có tiêu đề, nội dung, link hoạt động; dùng ID ổn định để tránh trùng khi đổi sức chứa.
- [x] Mốc ban đầu không gửi bài cũ; bài mới gửi một lần khi quét lại (đã kiểm tra bằng Telegram giả lập).
- [x] Dừng không gửi; bật lại lấy mốc mới, không gửi dồn (giả lập).
- [x] Giữ hàng đợi khi gửi lỗi và thử lại có khoảng chờ (giả lập).
- [x] Liên kết Start chỉ chấp nhận đúng mã và chat cá nhân (giả lập).
- [x] Kiểm tra form, bài mới, bật/dừng và liên kết trên desktop/mobile bằng trình duyệt riêng.
- [x] Lưu ý tưởng và cập nhật tiến độ để tiếp tục sau mất điện.
- [x] Commit/push lên repo anh đưa, CI vừa đủ một job đã xanh.

## Mốc tiếp tục sau phản hồi của anh

- [x] Lưu tài khoản khi chưa có Telegram vẫn đọc IUH và hiển thị kết quả.
- [x] Nút Kiểm tra IUH tự dùng lại được khi lượt kiểm tra kết thúc.
- [x] Nút Nhận/Dừng đồng bộ khi thao tác ở tab khác, giữ nguyên thông tin đang sửa.
- [x] Xác minh một tiến trình Python mới khôi phục tài khoản mã hóa, mốc và hàng đợi, gửi tiếp một lần bằng Telegram giả lập.
- [x] Cập nhật server đang dùng, kiểm tra IUH thật qua giao diện đã sửa: 22:29, đăng nhập mới, đọc được 1 hoạt động, không gửi Telegram.
- [ ] Commit/push mốc này và xác nhận CI.

## Cần thông tin / thao tác của anh

- [ ] Điền Bot token do @BotFather cấp vào web hoặc TELEGRAM_BOT_TOKEN trong .env; không gửi token vào chat.
- [ ] Tạo liên kết trên web, mở bot và bấm Start (cách anh đã chọn).
- [ ] Xác minh tin thử gửi tới đúng Telegram thật; sau đó bật Nhận thông báo.

Chưa thể tự tạo liên kết tới bot thật khi token còn trống. Không coi các test Telegram giả lập là tin đã đến tài khoản của anh. Không chèn bài giả vào database thật để báo như một hoạt động IUH mới.
