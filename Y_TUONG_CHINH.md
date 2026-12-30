# Ý tưởng chính — IUH Watch

## Mục tiêu đã chốt với anh

Làm một web cá nhân đơn giản: mở lên thấy ngay chỗ nhập **MSSV** và **mật khẩu IUH**, có hai nút **Nhận thông báo** và **Dừng nhận**. Khi mục **Đăng ký tham gia** của tài khoản xuất hiện hoạt động mới, gửi thông báo tới Telegram đã liên kết.

Ưu tiên dễ dùng. Không đưa dashboard nhiều menu, thống kê OCR hay các bước quản trị không cần thiết vào màn hình chính.

## Màn hình chính

1. MSSV và mật khẩu IUH.
2. Nút **Nhận thông báo**: lưu thông tin và bật theo dõi sau khi đã liên kết Telegram.
3. Nút **Dừng nhận**: dừng gửi thông báo.
4. Telegram: thiết lập bot một lần, mở bot bằng liên kết rồi bấm **Start**. Web nhận đúng nơi nhận tin; không bắt người dùng tự tìm Chat ID.
5. Phần **Hoạt động đã lưu** thu gọn, có thể mở để xem danh sách và kiểm tra IUH thủ công.

Khi chạy riêng trên `localhost`, mở thẳng màn hình nhập IUH, không qua mật khẩu quản trị. Nếu truy cập bằng tên miền/public host, vẫn giữ lớp xác thực; không mở toàn bộ tài khoản và nút điều khiển cho người lạ.

## Cách phát hiện bài mới

- Dùng phiên HTTP có cookie để đăng nhập IUH. CSRF token và captcha phải thuộc cùng phiên.
- CAPTCHA được OCR cục bộ. Tool có thể đổi ảnh khi các mô hình/cách xử lý cho kết quả mâu thuẫn; không bảo đảm giải đúng mọi ảnh.
- Chỉ đọc bảng **Đăng ký tham gia**, không lấy nhầm bảng Đoàn phí hay hoạt động đã tham gia.
- Ưu tiên ID hoạt động từ popup/đường dẫn làm khóa. Số người đăng ký hoặc tên bài thay đổi không được biến một bài cũ thành bài mới.
- Lưu danh sách hiện tại và lịch sử các ID đã gặp vào database.
- Lần đầu bật: lấy các bài hiện có làm mốc, không gửi hàng loạt bài cũ.
- Các lần sau: ID chưa từng thấy được lưu và xếp vào hàng đợi gửi Telegram trong cùng giao dịch database.

## Quy tắc bật, dừng và bật lại

- Nhận thông báo là **chủ động bật**, không tự bật chỉ vì lưu tài khoản.
- Bấm dừng: hủy các tin còn chờ và không gửi thêm tin mới.
- Bật lại sau khi dừng: lấy danh sách hiện tại làm mốc mới, không gửi dồn bài xuất hiện trong thời gian đã tắt.
- Sửa tài khoản/mật khẩu/bot: tạm dừng, cần xác nhận nhận tin lại.
- Đóng tab trình duyệt không dừng theo dõi khi web server vẫn đang chạy.
- Tắt máy hoặc máy chủ ngủ thì tool không kiểm tra được. Trạng thái và lịch sử được giữ trong database để tiếp tục khi chạy lại.

Một yêu cầu Telegram đã được gửi ra mạng ngay trước lúc bấm dừng vẫn có thể đến sau đó. Không thể thu hồi bằng cách hủy hàng đợi trong máy.

## Telegram

Thiết lập bằng bot cá nhân do BotFather cấp token. Token có thể nhập ở web hoặc đặt trong `.env` qua `TELEGRAM_BOT_TOKEN`. Nếu đã biết nơi nhận, có thể đặt `TELEGRAM_CHAT_ID`; nếu không, dùng liên kết **Start**.

Liên kết có mã ngẫu nhiên hết hạn sau 10 phút, chỉ chấp nhận đúng mã từ chat cá nhân. Tool không tự xóa webhook của bot đang dùng cho ứng dụng khác.

Tin hoạt động gồm tên bài, điểm, hạn đăng ký, trạng thái và đường dẫn IUH. IUH có thể mở nội dung bằng popup nên đường dẫn đôi khi là trang đoàn viên kèm ID popup.

## Gửi lại và tránh trùng

- Có bảng hàng đợi riêng, giữ các tin chưa gửi thành công để thử lại với khoảng chờ.
- Có khóa trong database để web worker, worker riêng và lịch gọi không cùng xử lý một lượt.
- Kiểm tra phiên bản cấu hình và trạng thái bật/tắt trước khi ghi dữ liệu hoặc gửi tin, tránh công việc cũ ghi đè khi vừa đổi tài khoản/dừng.
- Tránh trùng do quét lại cùng một bài. Telegram không có khóa idempotency cho `sendMessage`, nên trường hợp Telegram đã nhận tin nhưng mạng mất trước khi tool nhận xác nhận vẫn có khả năng gửi lại. Không cam kết “exactly once” tuyệt đối.

## Công nghệ và vận hành

- Flask + Jinja + CSS/JavaScript thuần, không chuyển sang framework frontend mới.
- SQLite khi chạy trên máy; hỗ trợ PostgreSQL qua `DATABASE_URL` khi triển khai.
- Mật khẩu IUH, token và cookie được mã hóa bằng Fernet trước khi lưu.
- `python app.py` chạy web và tiến trình kiểm tra nền. Mặc định khoảng 60 giây/lượt khi đang bật nhận tin.
- `worker.py` là cách chạy riêng nếu cần. Khóa database tránh trùng khi có nhiều tiến trình.
- Nếu cần thông báo ổn định cả ngày thì cần máy/VPS luôn chạy hoặc dịch vụ phù hợp; bản dịch vụ miễn phí có thể ngủ và làm tin đến trễ.

## Điều kiện để coi là hoàn tất

- Mở web local thấy ngay hai ô IUH và hai nút nhận/dừng.
- Liên kết Telegram và gửi thử được tới đúng người nhận.
- Đăng nhập IUH thật, đọc đúng bảng và lưu được dữ liệu.
- Bài mới được xếp hàng/gửi, quét lại không gửi trùng.
- Dừng thì không gửi; bật lại không gửi dồn bài trong thời gian tắt.
- Kiểm thử trường hợp lỗi mạng, sai captcha, đổi cấu hình lúc đang kiểm tra và khởi động lại.
- Giao diện kiểm tra được trên trình duyệt, cả kích thước máy tính và điện thoại.
- Có hướng dẫn chạy lại và ghi rõ phần đã kiểm tra thật, phần mới giả lập, phần còn thiếu.

Tiến độ và bước tiếp theo luôn xem trong **[PROGRESS.md](PROGRESS.md)**.
