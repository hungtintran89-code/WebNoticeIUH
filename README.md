# IUH Watch

[![CI](https://github.com/hungtintran89-code/WebNoticeIUH/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/hungtintran89-code/WebNoticeIUH/actions/workflows/ci.yml)

**Nhận thông báo khi mục Đăng ký tham gia trên cổng IUH có hoạt động mới.** Một tài khoản IUH riêng được worker dùng để đọc danh sách; người đăng ký nhận tin không cần cung cấp MSSV hoặc mật khẩu IUH.

**Trang sử dụng:** [https://iuh-watch.vercel.app/](https://iuh-watch.vercel.app/)

## Đăng ký nhận tin

| Kênh | Bật nhận tin | Hủy nhận tin |
| --- | --- | --- |
| Telegram | Mở bot từ [trang web](https://iuh-watch.vercel.app/) và bấm **Start**, hoặc gửi `/start` trong cuộc trò chuyện riêng. | Gửi `/stop` cho bot. |
| Email | Nhập địa chỉ trên web, nhận mã 6 số qua email và nhập mã. Xác minh thành công sẽ bật nhận tin ngay. | Sau khi xác minh email trong phiên hiện tại, bấm **Hủy đăng ký nhận tin** trên web. |

Mã email có hiệu lực 10 phút, tối đa 5 lần nhập sai; cùng một địa chỉ cần chờ 90 giây trước khi xin mã mới. Lần quét tạo mốc đầu tiên không gửi dồn các bài đã có từ trước; các hoạt động phát hiện sau mốc mới được xếp hàng thông báo.

## Cách hệ thống hoạt động

```mermaid
flowchart LR
    IUH["Cổng IUH<br/>Đăng ký tham gia"] --> W["Worker trên Render<br/>đăng nhập, đọc CAPTCHA, quét hoạt động"]
    W --> DB[(PostgreSQL / Supabase)]
    DB --> S["Bộ gửi trên Render"]
    S --> T["Telegram bot"]
    S --> E["Brevo Email API"]
    T --> R["Người đăng ký"]
    E --> R
    R --> V["Web trên Vercel"]
    V --> A["Flask trên Render"]
    A --> DB
```

- Worker dùng **một tài khoản IUH** và phiên đăng nhập của tài khoản đó. CAPTCHA được đọc bằng mô hình OCR chạy trong ứng dụng. Worker quét mặc định mỗi 60 giây sau khi lượt trước kết thúc.
- Hoạt động được lưu vào `events`; `seen` ghi mốc đã gặp. Hoạt động mới được xếp vào hàng gửi riêng cho từng người nhận trong `deliveries`, rồi gửi qua Telegram hoặc Email. Lượt gửi lỗi được thử lại.
- Lần quét thành công đầu tiên chỉ tạo mốc, không phát lại hoạt động cũ. Nếu chưa kết nối hoặc đăng nhập IUH thành công, `events` có thể vẫn trống dù trang web và bot đang hoạt động.
- Vercel hiện **chuyển tiếp yêu cầu** tới ứng dụng Flask trên Render theo [`vercel/vercel.json`](vercel/vercel.json). Web, worker và bot cùng dùng dữ liệu production trong PostgreSQL.

## Chạy trên máy của anh

Yêu cầu: Python 3.11–3.13. Các lệnh dưới đây dành cho PowerShell trên Windows:

```powershell
git clone https://github.com/hungtintran89-code/WebNoticeIUH.git
cd WebNoticeIUH
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe create_env.py
```

Mở file `.env` vừa tạo và điền tài khoản worker `IUH_USERNAME`, `IUH_PASSWORD`. Để nhận tin, cấu hình `TELEGRAM_BOT_TOKEN` từ BotFather và/hoặc một kênh Email:

- **Brevo:** `BREVO_API_KEY` cùng `BREVO_SENDER_EMAIL` đã xác minh. Ứng dụng gửi qua HTTPS API và ưu tiên cách này nếu có API key.
- **Gmail trên máy:** `SMTP_USER` cùng `SMTP_APP_PASSWORD` (Google App Password) khi không dùng Brevo.

`create_env.py` tự tạo `APP_SECRET_KEY`, `DATA_ENCRYPTION_KEY` và `CRON_SECRET`; lệnh sẽ không ghi đè `.env` đang có. Giữ các khóa này riêng tư. Nếu dùng lại database cũ, **phải giữ nguyên `DATA_ENCRYPTION_KEY`** để đọc cấu hình worker đã mã hóa.

```powershell
.\.venv\Scripts\python.exe app.py
```

Mở [http://127.0.0.1:5000/](http://127.0.0.1:5000/). Mặc định bản chạy local dùng `data/watch.sqlite3`; ứng dụng cần tiếp tục chạy để worker quét IUH và nhận lệnh Telegram.

Các biến và giá trị mặc định khác nằm trong [`.env.example`](.env.example). Trên Linux/macOS, thay `py` bằng `python3` và `.venv\Scripts\python.exe` bằng `.venv/bin/python`.

## Triển khai production

| Thành phần | Cấu hình cần thiết |
| --- | --- |
| PostgreSQL | Tạo database bền vững và đặt `DATABASE_URL` cho Render. Local có thể dùng SQLite; production đặt `REQUIRE_DATABASE_URL=1`. |
| Render | Dùng [`render.yaml`](render.yaml), hoặc tạo Python Web Service với build command `pip install -r requirements.txt` và **start command `gunicorn -c gunicorn.conf.py --bind 0.0.0.0:$PORT app:app`**. File Gunicorn này khởi động worker nền. |
| Tài khoản IUH | Đặt `IUH_USERNAME` và `IUH_PASSWORD` cho **một** tài khoản worker riêng. Lần khởi động đầu lưu cấu hình đã mã hóa trong database. |
| Telegram | Đặt `TELEGRAM_BOT_TOKEN`. Người dùng tự gửi `/start` hoặc `/stop`; không cần lưu sẵn Chat ID của từng người. |
| Email | Đặt `BREVO_API_KEY` và `BREVO_SENDER_EMAIL` đã xác minh. Dùng **Brevo API key**, không phải SMTP key. Gmail SMTP chỉ là đường dự phòng phù hợp khi chạy local. |
| Bí mật ứng dụng | Đặt `APP_SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `CRON_SECRET`; bật `COOKIE_SECURE=1` và `AUTO_WATCHER=1`. Không đổi `DATA_ENCRYPTION_KEY` khi vẫn dùng dữ liệu đã mã hóa. |
| Vercel | Đặt Root Directory là `vercel`. Cấu hình hiện tại chuyển tiếp tới `https://webnoticeiuh.onrender.com`; nếu đổi tên dịch vụ Render, cập nhật URL trong [`vercel/vercel.json`](vercel/vercel.json). |

Với Render Free, nếu dịch vụ ngủ khi không có truy cập thì worker cũng dừng. Có thể cho cron bên ngoài gọi `HEAD` hoặc `GET https://webnoticeiuh.onrender.com/health` mỗi 10 phút để giữ web thức. `/health` **không tự quét IUH**; worker thực hiện việc quét khi tiến trình đang chạy. `POLL_SECONDS` (mặc định 60) điều khiển khoảng cách giữa các lượt quét. Workflow [`.github/workflows/tick.yml`](.github/workflows/tick.yml) chỉ chạy khi bấm thủ công, không phải lịch quét nền.

### Khi Render không kết nối được cổng IUH

Nếu `/api/status` báo `last_error=ConnectTimeout`, `last_error_phase=fetch_events` nhưng máy của anh vào IUH được, có thể chạy bộ thu thập trên máy đó. Bộ thu thập **chỉ dùng tài khoản IUH và `CRON_SECRET`**; Render tiếp tục giữ Supabase, danh sách người đăng ký và khóa Email/Telegram. Không cần chuyển các khóa gửi tin sang máy thu thập.

1. Triển khai nhánh có `POST /api/ingest-snapshot` lên Render. Trong Render đặt `IUH_SCAN_MODE=collector` và giữ `AUTO_WATCHER=1`. Worker Render sẽ tiếp tục nhận lệnh Telegram và gửi lại tin lỗi, nhưng không chiếm lượt kết nối IUH. Cron ping `/health` mỗi 10 phút vẫn cần để hạn chế Render Free ngủ.
2. Trong `.env` trên máy truy cập được IUH, đặt `IUH_USERNAME`, `IUH_PASSWORD` và `CRON_SECRET` **trùng giá trị trên Render**. Xem trước dữ liệu thật mà chưa gửi tin:

   ```powershell
   .\.venv\Scripts\python.exe tools\collect_iuh.py
   ```

3. Nếu Supabase chưa có `events` và muốn gửi bù **chỉ bài mới đã xác nhận** một lần tới tất cả người đang bật, dùng đúng key hiện trên trang IUH. Ví dụ bài `#myModal_4509`:

   ```powershell
   .\.venv\Scripts\python.exe tools\collect_iuh.py --push --backfill-key '#myModal_4509' --confirm-backfill
   ```

   Lệnh này gửi tin **thật**. Server chỉ chấp nhận key có trong trang IUH vừa đọc và lưu trạng thái đã gửi để chạy lại không phát trùng. Nếu chỉ muốn tạo mốc mà chưa phát bài nào, dùng `--push` không kèm `--backfill-key`.

4. Sau đó chạy liên tục:

   ```powershell
   .\.venv\Scripts\python.exe tools\collect_iuh.py --push --interval 60
   ```

   Giữ máy và tiến trình này hoạt động; nếu đóng terminal hoặc máy ngủ thì ngừng quét. Có thể dùng Windows Task Scheduler chạy lệnh này lúc đăng nhập và tự khởi động lại nếu thoát. Một máy chủ luôn bật có mạng truy cập được IUH sẽ ổn định hơn máy cá nhân. Xem `/api/status`: `last_success` phải cập nhật, `events`/`seen` tăng khi lưu, và `deliveries` phản ánh kết quả gửi. Không đưa `CRON_SECRET` vào URL hoặc Git.

## Kiểm tra và xử lý sự cố

Nếu cần khắc phục lâu dài lỗi kết nối và chọn cách chạy luôn bật, xem [hướng dẫn chẩn đoán mạng và triển khai ổn định](NETWORK_RECOVERY.md). Công cụ `tools/diagnose_iuh_network.py` kiểm tra DNS/TCP/TLS/HTTP ngay trên runtime host mà không dùng tài khoản IUH.

| Kiểm tra | Ý nghĩa |
| --- | --- |
| `GET /health` trả 200 | Web đang trả lời; chưa chứng minh worker đã đọc được IUH. |
| `GET /api/status` với header `X-Cron-Secret` | Trả tuổi heartbeat, `last_check`, `last_success`, lỗi gần nhất, số `events`/`seen`, người nhận đang bật và trạng thái hàng gửi. Không công khai khóa hoặc địa chỉ người nhận. |
| `events=0`, `last_success` trống | Worker chưa lưu được lần quét IUH thành công. Kiểm tra `last_error` và `last_error_phase` trước khi xem luồng gửi tin. |
| `last_error=ConnectTimeout`, `last_error_phase=fetch_events` | Kết nối từ nơi chạy worker tới IUH bị timeout **trước bước đăng nhập và OCR**. Ping `/health` hoặc tăng timeout không chứng minh đã khắc phục được kết nối đó. |

Muốn kiểm tra luồng hoạt động mới mà không truy cập cổng trường hoặc gửi tin thật:

```powershell
.\.venv\Scripts\python.exe tools\simulate_activity.py
```

Script này tạo SQLite tạm, trang IUH và người nhận giả; nó xác nhận bài ở lần đọc đầu cũng được gửi, phát một hoạt động mới tới 2 Email và 2 Telegram giả, rồi quét lại để kiểm tra không gửi trùng. Smoke check cho các luồng đăng ký và gửi giả:

```powershell
.\.venv\Scripts\python.exe tools\smoke_check.py
.\.venv\Scripts\python.exe tools\check_collector.py
.\.venv\Scripts\python.exe tools\check_delivery_outbox.py
```

Quản trị viên có thể xem trước một đợt thử thật trên Render bằng `tools/send_test_broadcast.py --url https://webnoticeiuh.onrender.com`. Chỉ khi thêm `--send`, công cụ mới gửi một tin ghi rõ **[THỬ NGHIỆM]** tới mọi người đang bật nhận; `CRON_SECRET` local phải trùng Render. Server giới hạn một đợt mỗi giờ. Tin thử nằm trong `deliveries`, **không** tạo hoạt động IUH trong `events` hoặc `seen`.

CI trong [`.github/workflows/ci.yml`](.github/workflows/ci.yml) chạy một job `ci` trên PR vào `main`, push lên `main` và khi chạy thủ công. CI kiểm tra repository, nạp OCR, smoke check và luồng collector offline; CI không dùng tài khoản IUH hoặc gửi thông báo thật.

## Dữ liệu và giới hạn

Database lưu cấu hình worker đã mã hóa (`settings`), hoạt động và mốc đã gặp (`events`, `seen`), trạng thái nhận tin (`subscribers`), mã email dạng băm có hạn dùng (`email_challenges`) và hàng gửi (`deliveries`). Không commit `.env`, database local, mật khẩu, API key hoặc bot token.

Mỗi bài được lưu cùng việc cần gửi trong `notification_outbox`, bằng cùng một transaction. Lần quét đầu cũng tạo việc gửi; `seen` chỉ chống lưu trùng, không quyết định bài đã gửi. Worker có thể tiếp tục từ database sau restart hoặc khi IUH mất kết nối. Việc tạo hàng gửi cho từng người và chuyển trạng thái `pending → queued` cũng nằm trong cùng một transaction.

Trạng thái bài: `pending` chờ tạo hàng gửi; `queued` còn người chưa gửi thành công; `sent` mọi người còn nhận tin đã được nhà cung cấp chấp nhận; `cancelled` mọi lượt đều bị hủy do người nhận hủy đăng ký. Người gửi lỗi được thử lại với backoff; người đã gửi thành công không được xếp lại trong các lần xử lý bình thường. Danh sách người nhận cố định khi tạo hàng gửi; người đăng ký sau không tự nhận lại các bài đã xử lý. Khi chưa có người nhận, bài vẫn chờ. Tạm dừng không xóa hàng gửi.

Quản trị viên xem cột boolean `sent` trong view **`event_delivery_status`**; cột này được tính từ trạng thái hàng gửi, tránh hai cờ độc lập lệch nhau. `GET /api/status` có khóa bổ sung `notification_outbox` và `event_notifications` (tối đa 50 bài), gồm trạng thái và số lượt sent/pending/cancelled, không chứa địa chỉ người nhận.

Khi triển khai bản nâng cấp, migration một lần khôi phục việc gửi cho bài đã lưu nhưng từng bị bỏ qua bởi quy tắc mốc ban đầu, đồng thời sửa các cờ sent cũ còn lượt chưa gửi. Bài khôi phục được ghi nhãn **[GỬI BÙ]**. Vì migration có thể tạo thông báo thật cho người đang bật nhận, cần xem trước các bài và phạm vi nhận trước khi áp dụng production. Không xóa `seen`, receipts hoặc chạy lại migration để thử gửi lại.

OCR có thể đọc sai CAPTCHA; worker giới hạn số lần thử và thử lại ở chu kỳ sau. Nếu IUH không thể truy cập từ nơi chạy worker, hệ thống không có hoạt động mới để phát dù người dùng vẫn đăng ký được. Trạng thái `sent` của hàng gửi nghĩa là nhà cung cấp đã chấp nhận yêu cầu, chưa xác nhận người nhận đã mở tin; một tin có thể lặp nếu kết nối mất sau khi nhà cung cấp nhận nhưng trước khi database ghi nhận kết quả.

Hàng đợi bảo vệ bài đã thu thập thành công. Nó không khôi phục được bài xuất hiện rồi bị IUH gỡ giữa hai lần quét, không bảo đảm Email vào Inbox, và không tạo cam kết 24/7 cho compute Free.

Tài liệu tiếp theo: [ý tưởng chính](Y_TUONG_CHINH.md) · [việc cần làm](TASKS.md) · [tiến độ](PROGRESS.md) · [ghi chú bảo mật](SECURITY_NOTES.md).
