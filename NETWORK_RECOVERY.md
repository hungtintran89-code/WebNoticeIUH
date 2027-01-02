# Khôi phục kết nối IUH và vận hành liên tục

`ConnectTimeout` ở `fetch_events` cho biết request chưa kết nối được tới máy chủ IUH. Chưa có bằng chứng trường chủ động chặn Render. Tăng retry, sửa OCR hoặc ping `/health` không xác định được nguyên nhân này.

## 1. Đo từ đúng máy đang chạy

Sau khi deploy code có `tools/diagnose_iuh_network.py`, chạy trên **runtime host**, không chạy ở Build Command vì máy build có thể có mạng khác.

Nếu có Shell:

```sh
python tools/diagnose_iuh_network.py --runs 3
```

Render Free không có Shell. Nếu dùng `gunicorn.conf.py` trong repo (Gunicorn mặc định tự nạp file này), có thể đặt `IUH_NETWORK_DIAGNOSTICS=1` trên Render rồi deploy. Mỗi worker khởi động sẽ chạy một probe trong thread riêng và ghi JSON có `component=iuh_network` vào runtime Logs, không chặn web khởi động. Bỏ biến hoặc đặt `0` để tắt ở lần deploy tiếp theo. Không cần đổi Start Command trong cách này.

Một cách khác là tạm đặt Start Command thành lệnh sau rồi deploy và đọc Logs:

```sh
python tools/diagnose_iuh_network.py && gunicorn -c gunicorn.conf.py --bind 0.0.0.0:$PORT app:app
```

Script không đăng nhập, không đọc `.env`, không in mật khẩu, không lưu bài hoặc gửi tin. Khi có lỗi kiểm tra, nó vẫn thoát 0 để web tiếp tục khởi động. Xem xong, trả Start Command về lệnh Gunicorn cũ. Có thể dùng `--strict` khi đánh giá một máy chủ khác: thoát khác 0 nếu bất kỳ lượt kiểm tra nào lỗi.

| Kết quả | Hướng xử lý |
| --- | --- |
| `dns.ok=false` | Kiểm tra lỗi phân giải tên miền với nhà cung cấp host. Không cố định IP trường trong source vì DNS có thể thay đổi. |
| DNS được, `tcp.ok=false` | Gửi thời gian UTC, tên miền/port 443, vùng triển khai và Outbound IP ranges cho hỗ trợ Render; nhờ quản trị IUH kiểm tra kết nối từ các IP đó nếu cần. |
| TCP được, `tls.ok=false` | Kiểm tra thời gian máy, CA/certificate và cấu hình TLS với quản trị viên. Giữ xác minh chứng chỉ bật. |
| HTTP trả 403/429 | Kiểm tra chính sách truy cập/rate limit với quản trị IUH. Dừng thử lặp dày khi gặp hạn chế. |
| Tất cả được nhưng worker còn lỗi | Đối chiếu thời gian lỗi mới nhất; chẩn đoán một lần thành công không chứng minh mạng ổn cả ngày. Kiểm tra tiếp endpoint hoạt động và log worker. |

Outbound IP ranges: Render → chọn service → Connect → Outbound. Tài liệu: https://render.com/docs/outbound-ip-addresses

## 2. Chọn cách chạy production

### Kết quả runtime và bộ quét Render Oregon

Ngày 03/01/2027 (+07), runtime Singapore phân giải `doantn.iuh.edu.vn` thành `171.242.12.14` nhưng TCP 443 timeout. Service kiểm tra ở Oregon truy cập cùng IP thành công 3/3 lượt, gồm TLS và HTTP 200 (1,42–1,62 giây). Đây là khác biệt đường mạng quan sát được, chưa chứng minh bên nào chủ động chặn.

Có thể giữ web/Supabase/Email/Telegram ở service hiện tại và chạy bộ quét trên Render Oregon:

- Build Command: `pip install -r requirements.txt`.
- Dùng `.python-version` trong repo để chọn Python 3.13, đồng bộ CI và wheel của NumPy/ONNX; không để service mới tự chọn Python mặc định khác.
- Start Command: `python -u tools/collector_service.py`.
- Health Check Path: `/health`. Endpoint này chỉ kiểm tra luồng còn sống; `/api/status` có `X-Cron-Secret` mới cho biết lần đọc/đẩy dữ liệu thành công.
- Service quét chỉ nhận `IUH_USERNAME`, `IUH_PASSWORD`, `CRON_SECRET` trùng backend, `WATCH_URL=https://webnoticeiuh.onrender.com`, `POLL_SECONDS=60`. Không cần khóa mã hóa, URL Supabase, Brevo hoặc Telegram.
- Backend đặt `IUH_SCAN_MODE=collector`, `IUH_COLLECTOR_URL` là HTTPS origin của service quét. Worker kiểm tra health bộ quét mỗi 5 phút trong thread riêng; bộ quét đẩy snapshot mỗi phút. API ingestion hiện có lưu dữ liệu và gửi thông báo, giữ quy tắc lần đầu chỉ tạo mốc.
- `POST /api/tick` có khóa trên backend chuyển yêu cầu sang collector và trả HTTP 202 `requested`; theo dõi `last_success` để biết lượt đọc đã hoàn tất. Không chạy lại đường mạng Singapore khi đang ở chế độ collector.
- Bộ quét giữ cookie IUH trong bộ nhớ, có ngân sách mỗi lượt, backoff khi lỗi và cooldown đăng nhập. Dùng Session riêng cho IUH và backend, không gửi khóa ingestion theo redirect. Không tự gửi bù bài cũ.
- Nếu backend trả `409 busy` vì lease gửi tin, bộ quét thử đẩy lại cùng snapshot tối đa 5 lần trong ngân sách lượt hiện tại (chờ 2, 4, 8, 10, 10 giây). Không đọc lại trang hay đăng nhập IUH; `superseded` và các lỗi 409 khác không được thử lại theo cách này.
- Worker bỏ qua việc giữ khóa/lease gửi tin khi hàng gửi chưa có mục đến hạn. Nó dùng lại đối tượng Store của vòng worker; lượt gửi có dữ liệu vẫn kiểm tra lease như trước.

Hai web service Free dùng chung hạn mức giờ của workspace. Ping/health không tạo SLA và không bỏ được giới hạn giờ miễn phí. Cần dự trù compute trả phí hoặc chuyển toàn bộ backend sang Oregon với cấu hình production đầy đủ để tránh chạy hai instance; không mua gói khi chưa được người dùng đồng ý.

Kiểm thử offline: `python tools/check_collector_service.py` (không truy cập IUH hay gửi tin thật).

**Ưu tiên sửa được kết nối trên Render trước.** Sau khi kiểm tra runtime thành công, dùng dịch vụ compute trả phí để tránh ngủ, đặt `IUH_SCAN_MODE=direct`, `AUTO_WATCHER=1`, `POLL_SECONDS=60`. Không cần máy local hay collector trong cách này. Nâng gói không bảo đảm khắc phục được đường mạng tới IUH; cần xác minh kết nối trước.

Nếu sự cố mạng không thể giải quyết tại Render, chuyển toàn bộ Flask + worker sang một VPS luôn bật **đã kiểm tra truy cập IUH được và được phép truy cập**, giữ Supabase và Brevo. Có thể kiểm tra bằng máy thử trước khi chuyển dịch vụ; không thể bảo đảm cứ VPS ở Việt Nam là kết nối được.

Trên VPS, chạy đúng một Gunicorn process với `gunicorn.conf.py` hiện có, qua systemd hoặc container có chính sách tự khởi động lại. Cấu hình HTTPS qua reverse proxy, đặt `COOKIE_SECURE=1`, `REQUIRE_DATABASE_URL=1`, `IUH_SCAN_MODE=direct`, `AUTO_WATCHER=1`. Chuyển đầy đủ secret hiện có bằng kênh riêng; giữ nguyên `DATA_ENCRYPTION_KEY`, `DATABASE_URL` và khóa phiên. Cập nhật URL backend trong `vercel/vercel.json` sau khi backend mới đạt kiểm tra. Tắt worker cũ trước khi bật worker mới để tránh hai tiến trình cùng poll Telegram.

Một cách khác là worker riêng luôn bật và web riêng, dùng chung PostgreSQL. Đó là kiến trúc hợp lệ nhưng cần tổ chức riêng việc nhận lệnh Telegram/gửi tin. Với quy mô hiện tại, một backend luôn bật có mạng ổn định dễ vận hành hơn.

Giới hạn Render Free: https://render.com/docs/free — dịch vụ có thể ngủ sau 15 phút không có truy cập, bị restart và bị giới hạn giờ miễn phí. Cron ping không tạo cam kết chạy liên tục.

## 3. Cấu hình request và điều kiện xác nhận đã khôi phục

Giữ `IUH_CONNECT_TIMEOUT=12`, `IUH_READ_TIMEOUT=25`, `IUH_GET_ATTEMPTS=2` khi chẩn đoán. Đây là giới hạn từng lần gọi, không phải giới hạn tổng một lượt quét. Có thể tối ưu tái sử dụng Session và tách vòng nhận Telegram/gửi tin sau; các thay đổi đó không khắc phục đường mạng không kết nối được.

Bản sửa mới có `IUH_CYCLE_BUDGET=120`: kiểm tra ngân sách giữa các thao tác HTTP/OCR, giảm timeout socket theo thời gian còn lại. Đây không phải hard deadline cho DNS hoặc response liên tục chảy từng ít dữ liệu. GET tự thử lại tối đa theo cấu hình khi timeout, ngắt kết nối, HTTP 502/503/504; POST đăng nhập không tự phát lại. HTTP 403/429 và lỗi TLS dừng lượt đó. Các lượt thất bại liên tiếp được giãn lịch tối đa khoảng 15 phút, rồi trở về chu kỳ thường sau khi thành công.

Worker đã tách lượt quét sang một thread để heartbeat và nhận lệnh Telegram tiếp tục hoạt động khi IUH chậm. Hàng gửi vẫn được bảo vệ bằng lease; một lượt quét đang giữ lease có thể làm lượt gửi phải chờ. API `/api/status` bổ sung `consecutive_fetch_failures` và `next_check` để quan sát lịch thử lại.

Kiểm thử điều kiện xấu hoàn toàn offline (kết nối thật chỉ tới máy chủ loopback):

```powershell
.\.venv\Scripts\python.exe tools\check_iuh_resilience.py
```

Bao gồm mất mạng dai dẳng và phục hồi, ngắt kết nối, HTTP 503, 403/429, TLS lỗi, ngân sách hết, POST timeout không phát lại, server local phản hồi chậm, heartbeat/Telegram vẫn chạy và dữ liệu/hàng gửi tồn tại qua gián đoạn. Các kiểm thử này chứng minh cách code xử lý lỗi, không chứng minh đường mạng Render đã được sửa.

Trước khi chuyển người dùng sang backend mới, xác nhận:

- Quét IUH thật nhiều chu kỳ liên tiếp, `last_success` cập nhật và lỗi không lặp; theo dõi thêm trong các khung giờ từng bị gián đoạn.
- `events`/`seen` có đúng các bài trên trang; khởi động lại vẫn giữ dữ liệu.
- Gửi một tin thử có nhãn tới người nhận đã đồng ý; kiểm tra kết quả từng người trong `deliveries`. Provider chấp nhận request chưa chứng minh thư vào Inbox.
- Bài đã bỏ lỡ được chọn để gửi bù một lần; lần quét đầu mặc định chỉ tạo mốc.
- Có cảnh báo khi `last_success` quá cũ (ví dụ 5–10 phút), tách biệt với kiểm tra `/health`. Web trả 200 vẫn có thể đang không thu thập được dữ liệu.

Không có host nào bảo đảm tuyệt đối; cơ chế giám sát phải phát hiện ngừng lấy tin để quản trị viên xử lý sớm.
