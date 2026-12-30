# IUH Watch

Web cá nhân theo dõi mục **Đăng ký tham gia** trên cổng IUH và gửi bài mới về Telegram. Mở web trên máy là thấy ngay **MSSV**, **mật khẩu IUH**, **Nhận thông báo** và **Dừng nhận**.

Đọc [Y_TUONG_CHINH.md](Y_TUONG_CHINH.md) để xem cách hoạt động, [TASKS.md](TASKS.md) để xem checklist và [PROGRESS.md](PROGRESS.md) để tiếp tục phần đang làm sau khi ngắt phiên/mất điện.

## Chạy trên máy

Python 3.11–3.13. Nếu đã có `.venv` và `.env`, chỉ cần:

```powershell
.\.venv\Scripts\python.exe app.py
```

Mở **http://127.0.0.1:5000/**. Web tự chạy vòng kiểm tra nền; không cần mở thêm `worker.py`. Giữ tiến trình này chạy để nhận tin. Đóng tab trình duyệt vẫn được; tắt máy hoặc dừng server thì không kiểm tra được IUH.

Nếu cài mới:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe create_env.py
.\.venv\Scripts\python.exe app.py
```

`create_env.py` sinh các khóa riêng và hỏi mật khẩu quản trị, không ghi đè `.env` đã có. Localhost mở trực tiếp trang nhập IUH; khi truy cập qua public host/tên miền vẫn cần mật khẩu quản trị. Có thể đặt `LOCAL_ACCESS=0` nếu muốn yêu cầu mật khẩu cả trên localhost.

## Dùng web

1. Nhập MSSV, mật khẩu IUH. Nếu mật khẩu đã lưu thì để trống để giữ nguyên.
2. Thiết lập Telegram một lần theo phần bên dưới.
3. Bấm **Xác nhận tài khoản**. Web thử đăng nhập IUH bằng captcha; khi thành công mới mở nút **Nhận thông báo**. Bấm nhận để bắt đầu; lần đọc đầu lấy các hoạt động hiện có làm mốc.
4. Có ID hoạt động mới sau mốc thì tool lưu vào database và xếp hàng gửi Telegram.
5. Khi đang nhận, web hiện **Hủy nhận thông báo**. Bấm hủy để dừng. Bật lại sẽ lấy mốc mới, không gửi dồn bài xuất hiện lúc tắt.

Sửa MSSV cần nhập mật khẩu cho MSSV mới. Sửa cấu hình sẽ tạm dừng trước khi được xác nhận nhận tin lại. Bấm lại Nhận thông báo với thông tin không đổi không reset mốc đang theo dõi.

Nút Xác nhận tài khoản hoạt động cả khi chưa liên kết Telegram. Nhận tin vẫn tắt cho đến khi tài khoản được xác nhận, Telegram được liên kết và anh chủ động bấm Nhận thông báo.

Phần **Hoạt động đã lưu** có thể mở để xem danh sách và bấm **Kiểm tra IUH** thủ công. Kiểm tra thủ công khi đang dừng chỉ cập nhật danh sách, không tự bật nhận tin.

## Liên kết Telegram

1. Mở [@BotFather](https://t.me/BotFather), dùng `/newbot` để tạo bot riêng và lấy token.
2. Dán token vào phần Telegram trên web, bấm **Lưu bot Telegram**.
3. Bấm **Liên kết Telegram**, mở liên kết được tạo và bấm **Start** trong bot.
4. Web tự nhận đúng chat cá nhân và xác nhận liên kết. Quay lại bấm **Nhận thông báo**.

Có thể điền `TELEGRAM_BOT_TOKEN` và `TELEGRAM_CHAT_ID` trong `.env` trước khi chạy. Nếu không biết Chat ID thì để trống và liên kết bằng Start. Không cần gửi token trong chat hỗ trợ.

Liên kết Start hết hạn sau 10 phút. Tool không tự xóa webhook của bot đang được ứng dụng khác sử dụng; dùng bot riêng để tránh xung đột. **Gửi tin thử** tạo một tin kiểm tra riêng, không giả là có bài IUH mới.

## Database và độ tin cậy

- SQLite mặc định: `data/watch.sqlite3`. PostgreSQL: đặt `DATABASE_URL`.
- `events`: danh sách hiện tại và dữ liệu hoạt động; `seen`: các ID đã gặp; `notification_outbox`: tin chờ/đã gửi/đã hủy; `settings`: cấu hình và trạng thái.
- `accounts`: mỗi MSSV có một dòng gồm `username`, `credentials` (MSSV/mật khẩu được mã hóa) và `notifications_enabled` (0/1). Nút Nhận/Hủy cập nhật cờ này; đăng nhập lại đọc lại lựa chọn đã lưu. Dữ liệu cấu hình cũ được chuyển tự động vào bảng khi mở database.
- Phiên trình duyệt mới bắt đầu với hai ô trống và Xác nhận. Xác nhận thành công thì ẩn nút Xác nhận, hiện Nhận hoặc Hủy theo trạng thái. Đây vẫn là web cá nhân với một cấu hình được worker chọn theo dõi tại một thời điểm; bảng accounts lưu lựa chọn theo MSSV, chưa phải hệ thống nhiều người dùng đồng thời.
- ID popup/đường dẫn được dùng để so sánh. Thay tên hoặc số người đăng ký không tạo thông báo mới cho cùng một ID.
- Danh sách và hàng đợi được lưu cùng giao dịch. Tin lỗi được giữ để thử lại, có khoảng chờ tăng dần.
- Khóa database phối hợp web worker, worker riêng và cron; trạng thái cấu hình được kiểm tra lại trước khi ghi/gửi.
- Sau khi bấm dừng, tin đã gửi ra mạng trước đó vẫn có thể đến. Khi Telegram đã nhận tin nhưng phản hồi bị mất trên đường mạng, thử lại có thể tạo tin trùng; không cam kết exactly-once tuyệt đối.

Mật khẩu, bot token và cookie được mã hóa bằng `DATA_ENCRYPTION_KEY`. Giữ nguyên khóa này để đọc lại cấu hình. Không đưa `.env` hoặc `data/` lên Git. Sao lưu database cùng khóa riêng ở nơi an toàn nếu cần phục hồi máy.

## Chu kỳ kiểm tra

Mặc định 60 giây, đổi bằng `POLL_SECONDS` trong khoảng 30–3600 giây. `AUTO_WATCHER=0` tắt vòng nền trong web; khi đó cần chạy `worker.py` riêng hoặc gọi lịch `POST /api/tick` kèm header `X-Cron-Secret`.

Máy/VPS hoặc dịch vụ phải chạy thì mới theo dõi được. Với dịch vụ có cơ chế ngủ, thông báo có thể trễ. `render.yaml`, `gunicorn.conf.py` và workflow `.github/workflows/tick.yml` là cấu hình triển khai hiện có; triển khai yêu cầu database bền vững, HTTPS và các khóa riêng. Workflow `tick` chỉ chạy thủ công khi đã cấu hình secrets `WATCH_URL` và `CRON_SECRET`; mặc định không có lịch tự gọi. Vòng nền trong `app.py` vẫn chạy bình thường. Không lưu SQLite trên ổ đĩa triển khai tạm nếu cần giữ lịch sử qua lần khởi động lại.

## Kiểm thử và xác minh

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Các test giả lập IUH/Telegram để kiểm tra bài mới, mốc, bật/tắt, hàng đợi, khóa và liên kết; không gửi ra ngoài. Kết quả đọc IUH thật gần nhất và tình trạng Telegram thật xem trong `PROGRESS.md`. Không coi test giả lập là bằng chứng tin đã đến Telegram thật.

CI có một job kiểm tra dependency, cú pháp, file riêng tư, test nghiệp vụ và nạp mô hình OCR/HTTP cục bộ. CI không ép format hay tỷ lệ coverage, không đăng nhập IUH hoặc gửi Telegram thật. Test trình duyệt là tùy chọn khi phát triển, không chặn CI.

Đo OCR thủ công bằng `benchmark_login.py` là công cụ riêng, không tự chạy trong web. Kết quả cũ ở `data/benchmark-50-20261230/`: 45/50 phiên thành công; đây là đợt đo qua nhiều lần điều chỉnh, không phải cam kết cho phiên bản hiện tại.

## Nguồn OCR và tài nguyên

Mã vendored `ddddocr` và hai mô hình lấy từ `sml2h3/ddddocr` commit `c40f56f`; giấy phép trong `vendor/LICENSE.ddddocr`. Tool đối chiếu mô hình và nhiều biến thể ảnh, đổi captcha khi chưa thống nhất; có thể đọc sai và không bảo đảm vượt qua mọi captcha. Mỗi lần đăng nhập tối đa 20 ảnh, tối đa 3 lần gửi; lỗi đăng nhập chờ 10 phút trước khi thử lại.

Font Manrope/Newsreader và icon Phosphor được đóng gói trong `static/` cùng giấy phép, không cần tải font từ bên thứ ba khi mở web.
