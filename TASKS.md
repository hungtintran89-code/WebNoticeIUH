# Nhiệm vụ — IUH Watch

## Một nút theo cờ tài khoản

- [x] Phiên mới chỉ hiện hai ô trống và Xác nhận, không dùng xác nhận có sẵn trên máy chủ.
- [x] Thành công ẩn Xác nhận; cờ 0 hiện Nhận, cờ 1 hiện Hủy. Khi sửa thông tin quay lại Xác nhận.
- [x] Bảng accounts lưu MSSV, credentials mã hóa và notifications_enabled; migration dữ liệu cũ, giữ lựa chọn khi đăng nhập lại.
- [x] 62 test Python, 12 test desktop/mobile và smoke OCR/HTTP đạt. Luồng profile mới đăng nhập IUH thật đạt; giữ nguyên cờ nhận của anh.
- [x] Commit/push từng mốc nhỏ, cập nhật PR #1, web localhost đã nạp bản mới.

Worker vẫn theo dõi cấu hình đang chọn, chưa hỗ trợ nhiều tài khoản theo dõi đồng thời. Các dòng accounts lưu lựa chọn riêng, không có nghĩa các tài khoản đều được quét cùng lúc.

## Điều chỉnh luồng xác nhận tài khoản

- [x] Xác nhận tài khoản riêng, đăng nhập IUH trước khi cho bật nhận.
- [x] Giữ thử lại captcha trong giới hạn; báo sai tài khoản/mật khẩu khi IUH trả lỗi rõ ràng.
- [x] Hiện Nhận hoặc Hủy theo trạng thái; đổi thông tin cần xác nhận lại.
- [x] Bỏ phần Telegram đã liên kết bên dưới, giữ nút Gửi tin thử; màu xanh đậm hơn.
- [x] 60 test Python và 10 test trình duyệt đạt; commit từng mốc nhỏ và đã mở PR #1.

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
