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
- [x] Commit/push mốc này: `da08644`; [CI thành công](https://github.com/hungtintran89-code/WebNoticeIUH/actions/runs/52781342949).

## Cần thông tin / thao tác của anh

- [x] Điền Bot token trên web; đã xác minh bot hợp lệ và tạo được liên kết Start (không lưu token hoặc mã Start vào tài liệu).
- [x] Tạo liên kết trên web; anh đã mở bot và bấm Start. Tool nhận đúng chat cá nhân qua mã khớp.
- [x] Telegram xác nhận gửi thành công tin liên kết và một thông báo bài mới ghi rõ KIỂM THỬ. Test dùng database tạm: mốc gửi 0, bài mới gửi 1, quét lại gửi 0.
- [x] Anh chọn bật nhận ngay; đã bật theo dõi thật, tạo mốc 1 hoạt động hiện có, không gửi lại bài cũ.
- [x] Lượt kiểm tra tự động lúc 22:37 thành công, không bấm kiểm tra thủ công; vẫn bật theo dõi, 1 hoạt động, 0 tin bài mới gửi/0 chờ.

Không coi các test Telegram giả lập là tin đã đến tài khoản của anh. Test gửi thật được ghi rõ trong PROGRESS.md, không chèn bài giả vào database thật để báo như một hoạt động IUH mới. Việc phát hiện một bài IUH mới thực sự ngoài đời vẫn phụ thuộc trường đăng bài; không giả định đã có bài mới chỉ để hoàn tất kiểm tra.
