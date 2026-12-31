# IUH Watch

Một tài khoản IUH riêng cho worker đọc mục **Đăng ký tham gia**. Khi có hoạt động mới, worker gửi cùng tin tới tất cả người đã đăng ký qua Telegram hoặc Email. Người nhận không nhập MSSV hay mật khẩu IUH trên trang công khai.

## Trang nhận tin

- **Telegram:** mở bot từ nút trên web, bấm Start hoặc gửi `/start` để nhận. Gửi `/stop` trong bot để hủy. Mỗi cuộc trò chuyện cá nhân có trạng thái riêng.
- **Email:** nhập địa chỉ, nhận mã 6 số qua kênh gửi mail đã cấu hình, rồi nhập mã trên web. Mã đúng sẽ lập tức bật nhận tin (`subscribers.enabled=1`) và hiện **Đã đăng ký nhận tin** cùng nút **Hủy đăng ký nhận tin**. Bấm hủy trong phiên vừa xác minh sẽ tắt nhận ngay (`enabled=0`) và hủy các lượt gửi đang chờ cho địa chỉ đó. Mã hết hạn sau 10 phút, tối đa 5 lần nhập sai và mỗi địa chỉ chỉ xin mã mới sau 90 giây.
- Bài đang có khi worker tạo mốc đầu tiên không được gửi dồn; chỉ hoạt động mới sau mốc mới phát tin.

## Chạy trên máy

Python 3.11–3.13:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe create_env.py
```

Điền `IUH_USERNAME`, `IUH_PASSWORD`, `TELEGRAM_BOT_TOKEN` và một cách gửi mail vào `.env`. **Brevo:** đặt `BREVO_API_KEY` và `BREVO_SENDER_EMAIL` đã xác minh trong Brevo. **Gmail trên máy:** nếu không có `BREVO_API_KEY`, đặt `SMTP_USER` và `SMTP_APP_PASSWORD`. Khi có cả hai cấu hình, Brevo được ưu tiên. Không đưa các giá trị này vào Git. Nếu `.env` và database đã có từ bản cũ, giữ nguyên chúng; worker tiếp tục dùng tài khoản IUH mã hóa trong database.

Để tạo App Password, bật xác minh 2 bước cho tài khoản Google, mở trang [App passwords](https://myaccount.google.com/apppasswords), tạo một mật khẩu cho IUH Watch rồi điền vào hai biến `SMTP_*`. Không gửi App Password qua chat. Sau khi sửa `.env`, khởi động lại `app.py`. Nhập email của anh trên web, lấy mã 6 số rồi xác nhận; địa chỉ được bật nhận tin ngay.

```powershell
.\.venv\Scripts\python.exe app.py
```

Mở <http://127.0.0.1:5000/>. Web khởi động một worker nền. Worker cần tiến trình máy chủ luôn chạy để quét IUH và nhận lệnh bot. Mặc định kiểm tra IUH mỗi 60 giây (`POLL_SECONDS`, giới hạn 30–3600).

Muốn thử riêng giao diện Email khi chưa cấu hình nhà cung cấp gửi thư, chạy `.\.venv-ci\Scripts\python.exe tools\local_email_trial.py --port 5051`. Mở <http://127.0.0.1:5051/> để đăng ký và <http://127.0.0.1:5051/__local_test_code> để xem mã 6 số. Bản thử chỉ nghe trên máy này, dùng SQLite tạm, không đăng nhập IUH và không gửi Email/Telegram thật; dừng tiến trình sẽ xóa database tạm.

## Triển khai Render

`render.yaml` tạo web service. Đặt `APP_SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `CRON_SECRET`, `DATABASE_URL`, `IUH_USERNAME`, `IUH_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `BREVO_API_KEY` và `BREVO_SENDER_EMAIL` trong môi trường Render; giữ `COOKIE_SECURE=1`, `REQUIRE_DATABASE_URL=1` và `AUTO_WATCHER=1`. Tạo **API key** trong Brevo, đăng ký/xác minh địa chỉ gửi ở **Senders**, rồi dùng chính địa chỉ đó cho `BREVO_SENDER_EMAIL`. API key của Brevo khác SMTP key. Với database cũ, phải dùng đúng `DATA_ENCRYPTION_KEY` để đọc tài khoản IUH đã lưu. Nếu tạo database mới, cặp `IUH_USERNAME`/`IUH_PASSWORD` được mã hóa và lưu lúc khởi động đầu tiên.

`DATABASE_URL` phải trỏ tới PostgreSQL bền vững. Render Free ngủ sau 15 phút không có request đến. Anh có thể dùng cron bên ngoài gọi `GET https://<ten-service>.onrender.com/health` mỗi 10 phút để giữ web thức; `/health` không tự quét IUH. Nếu cron ngừng hoặc Render bảo trì, worker cũng ngừng trong thời gian đó. Vercel phù hợp đặt giao diện tĩnh riêng, nhưng tiến trình worker và polling Telegram cần nơi chạy liên tục; cấu hình hiện tại chỉ triển khai app trên Render.

Worker quét IUH mặc định sau mỗi 60 giây kể từ khi lượt trước kết thúc. GET tới IUH chờ kết nối tối đa 12 giây, chờ dữ liệu tối đa 25 giây và thử tối đa 2 lần khi bị timeout. Có thể chỉnh `IUH_CONNECT_TIMEOUT` (5–30), `IUH_READ_TIMEOUT` (10–60), `IUH_GET_ATTEMPTS` (1–3) trong môi trường Render; đây là giới hạn cho từng request, không phải toàn bộ lượt quét. Nếu Render vẫn luôn `ConnectTimeout`, cần kiểm tra đường mạng từ Render tới IUH; tăng timeout không bảo đảm giải quyết được tuyến bị chặn.

`GET /api/status` với header `X-Cron-Secret` giống Render trả về heartbeat worker, lần quét cuối, lỗi và giai đoạn lỗi, số hoạt động đã lưu cùng số người nhận Email/Telegram đang bật. Endpoint không trả địa chỉ người nhận hoặc tài khoản IUH. `/health` chỉ xác nhận web trả lời. Sau lần quét IUH thành công đầu tiên, `events` và `seen` sẽ có mốc hoạt động; các bảng hàng gửi chỉ có dữ liệu khi xuất hiện hoạt động mới sau mốc.

## Thử một hoạt động mới và phát tin

Chạy `.\.venv-ci\Scripts\python.exe tools\simulate_activity.py` để mô phỏng trang IUH có thêm một hoạt động. Script dùng SQLite tạm, 2 Email và 2 Telegram giả, không truy cập web trường và không gửi tin ra ngoài; nó xác nhận mốc đầu, fanout cho 4 người và không gửi trùng.

Sau khi triển khai nhánh có endpoint mới trên Render, có thể phát **một tin thử thật** tới tất cả người đang bật nhận bằng `tools/send_test_broadcast.py`. File này đọc `CRON_SECRET` từ `.env` local; giá trị phải trùng Render. Lệnh đầu chỉ xem số người nhận và trạng thái, lệnh có `--send` mới gửi:

```powershell
.\.venv-ci\Scripts\python.exe tools\send_test_broadcast.py --url https://webnoticeiuh.onrender.com
.\.venv-ci\Scripts\python.exe tools\send_test_broadcast.py --url https://webnoticeiuh.onrender.com --send
```

Tin thử ghi rõ `[THỬ NGHIỆM]` và nói không có hoạt động IUH mới. Server xác thực `X-Cron-Secret`, chỉ cho tạo một đợt mỗi giờ, xếp hàng gửi cho từng `subscribers.enabled=1` và báo số đã gửi/chờ. Nó không tạo bài trên web trường, không ghi vào `events` hoặc `seen`. `GET /api/status` cho xem lại kết quả đợt thử; hàng gửi lỗi được worker thử lại ngay cả khi quét IUH thất bại. Kết quả `sent` nghĩa là nhà cung cấp đã nhận yêu cầu gửi, không chứng minh người dùng đã mở tin.

**Render Free gửi mail bằng Brevo HTTPS API:** mã gọi `POST https://api.brevo.com/v3/smtp/email` cho cả mã xác nhận và thông báo hoạt động. Gmail SMTP vẫn dành cho local hoặc Render trả phí, vì Render Free chặn các cổng SMTP 25/465/587. Với gói Brevo Free, giới hạn hiện tại là 300 email/ngày, tính cả mã xác nhận và từng người nhận thông báo. Nếu chưa có `BREVO_API_KEY`, app rơi về Gmail SMTP; trên Render Free đường này sẽ không gửi được.

## Dữ liệu và kỹ thuật

Local dùng `data/watch.sqlite3`, production dùng PostgreSQL qua `DATABASE_URL`. `settings` giữ cấu hình worker mã hóa, `seen`/`events` giữ mốc và hoạt động, `subscribers` giữ từng nơi nhận và cờ bật, `email_challenges` giữ mã băm và hạn dùng, `deliveries` giữ hàng gửi riêng cho mỗi người. Không commit `.env`, `data/`, token hoặc App Password.

Worker đăng nhập IUH bằng cookie cùng phiên, đọc CAPTCHA bằng các mô hình OCR ONNX cục bộ, rồi đọc ID hoạt động trong bảng Đăng ký tham gia. OCR có thể sai; worker giới hạn số lần thử và thử lại ở chu kỳ sau. Tin gửi lỗi được giữ để thử lại với khoảng chờ. Telegram/email không cung cấp giao dịch chung với database, nên nếu mạng mất sau khi dịch vụ đã nhận tin, có thể có một tin lặp.

## CI trên GitHub

Workflow `.github/workflows/ci.yml` chạy khi có PR vào `main`, push lên `main`, hoặc khi anh bấm **Run workflow**. Nó có đúng một job tên **`ci`**: cài dependency, kiểm tra tương thích và cú pháp, loại file riêng tư, nạp OCR, rồi kiểm tra trang đăng ký, CSRF và health bằng database tạm. CI không đăng nhập IUH hoặc gửi Telegram/Email thật; các thông tin đó không cần đặt trong GitHub Secrets cho workflow này.

Trong branch rules cho `main`, ở **Require status checks to pass**, chọn đúng check **`ci`** từ GitHub Actions. Xóa check tên cũ **`Check public subscriptions and OCR`** nếu đã thêm; nếu để cả hai, PR mới có thể bị chờ một check không còn được tạo. Sau khi push nhánh hoặc cập nhật PR, xem job `ci` trong tab **Checks** của PR. Không cần bật yêu cầu coverage, deploy hay các check khác để dùng workflow hiện tại.

Xem [Y_TUONG_CHINH.md](Y_TUONG_CHINH.md), [TASKS.md](TASKS.md) và [PROGRESS.md](PROGRESS.md) để tiếp tục công việc.
