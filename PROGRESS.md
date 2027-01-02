# Tiến độ — IUH Watch

## 03/01/2027: xác định khác biệt mạng giữa hai vùng Render

- Anh đã cho phép tiếp tục sửa/test/deploy tới khi Render đọc được dữ liệu; dùng `My Workspace` và service `WebNoticeIUH` (`srv-dcqskb59el5s73a2jq1g`). Đã đọc được service, deploy, biến môi trường theo tên và Logs qua plugin.
- Production ban đầu chạy `568779f`, vùng Singapore, Free. PR #12 đã qua CI commit `d1d71a5`, chuyển ready và merge thành `cd33059`; Render deploy `dep-dcsjoruc6qcc73bf8r5g` đã live lúc `2027-01-02T18:06:44Z`.
- Probe runtime Singapore lúc `18:06:40Z`: DNS đúng `171.242.12.14`, nhưng TCP 443 timeout sau 10,06 giây; chưa tới TLS hay đăng nhập. Đây là bằng chứng lỗi đường mạng, không phải OCR. Chưa kết luận có chặn truy cập chủ động.
- Tạo service chẩn đoán Free không secret `iuh-network-probe-oregon` (`srv-dcsjpsivcj2c73adtbm0`), tắt auto-deploy. Oregon đạt DNS/TCP/TLS/HTTP 200 cả 3 lượt lúc `18:08:18Z`, `18:08:25Z`, `18:08:31Z` (1,62; 1,42; 1,47 giây), cùng IP IUH. Cần suspend service này sau kiểm tra để tiết kiệm giờ Free.
- Nhánh tiếp nối `fix/render-oregon-collector`: thêm service runner chỉ nhận tài khoản IUH + khóa ingestion, giữ Session riêng, ngân sách/backoff/cooldown, health và status có khóa; backend có health thread riêng cho collector. Web, dữ liệu Supabase, khóa gửi Email/Telegram vẫn ở service hiện tại; không phụ thuộc máy local.
- Kiểm thử local: hosted collector 7/7; mạng xấu 13/13; smoke, collector và simulate đều đạt, chỉ dùng HTTP loopback/bộ gửi giả. Chưa khẳng định đã đăng nhập/lưu dữ liệu thật từ Oregon cho tới khi deploy runner và đối chiếu trạng thái.

## 03/01/2027 01:55–02:00 (+07): kết nối Render và kiểm tra lại timeout

- Plugin Render đã truy cập được: `list_workspaces` trả về một workspace `My Workspace`. Đã gửi câu hỏi xác nhận workspace theo hướng dẫn tham số của công cụ Render; đang chờ trả lời trước khi đọc danh sách service/log. Chưa thay đổi cấu hình hoặc deploy.
- Đọc trực tiếp `https://webnoticeiuh.onrender.com/health` và `/api/status` thành công, HTTP 200. Heartbeat mới 5 giây, nhưng `last_success=null`, `events=0`, `seen=0`, `last_error=ConnectTimeout`, `last_error_phase=fetch_events`, `last_check=2027-01-02T17:57:24+00:00`; 7 Email và 1 Telegram đang bật. `deliveries.sent=6` thuộc đợt thử đã ghi nhận, không chứng minh đã gửi bài IUH mới.
- Response production chưa có `consecutive_fetch_failures`/`next_check` của bản sửa mới; cần đối chiếu commit deploy trên Render để xác nhận. GitHub API trả PR #12 vẫn `open`, `draft=true`, `merged=false`, head `a5b35ff`; truy vấn main sau đó nhận HTTP 429 nên đã dừng, chưa suy đoán SHA main.
- Probe local lúc `2027-01-02T17:59:17+00:00`: DNS/TCP/TLS đều thành công, `/login.html` HTTP 200, tổng 0,55 giây. Đây chỉ là kết quả từ local, chưa xác định nguyên nhân đường mạng Render → IUH.
- Chạy lại `tools/check_iuh_resilience.py`: 13/13 đạt ngoài sandbox. Lần trong sandbox có 1 lỗi quyền truy cập SQLite/thư mục tạm; chạy lại không đổi code thì đạt. Không đăng nhập IUH hoặc gửi tin thật trong đợt kiểm tra này.
- Tiếp theo: xác nhận `My Workspace`, đọc service/commit/log runtime qua plugin Render; nếu cần chạy probe trên runtime, chuẩn bị và duyệt thay đổi deploy cụ thể. Chưa kết luận timeout production đã được khắc phục.

## 03/01/2027: kiểm thử mạng xấu và khả năng phục hồi

- Sửa GET: thử lại có giới hạn khi ngắt kết nối hoặc HTTP 502/503/504, dừng ngay khi lỗi TLS hoặc HTTP hạn chế truy cập; không tự phát lại POST đăng nhập.
- Thêm ngân sách giữa các thao tác một lượt quét (`IUH_CYCLE_BUDGET`, mặc định 120 giây), giới hạn timeout thao tác còn lại. Đây không phải hard deadline cho DNS/luồng dữ liệu chảy chậm; timeout của Requests là timeout không nhận dữ liệu.
- `tools/check_iuh_resilience.py`: 13/13 kiểm thử đạt, kết nối thật chỉ tới server loopback. Phủ mất mạng rồi phục hồi, mất mạng dai dẳng dừng đúng giới hạn, ngắt kết nối, HTTP 503, TLS lỗi, HTTP 403/429 dừng ngay, hết ngân sách, POST timeout không phát lại, server phản hồi chậm thật, heartbeat/Telegram tiếp tục khi scan chậm, dữ liệu và hàng gửi không mất qua gián đoạn.
- Worker quét IUH trong thread riêng; giãn lịch thất bại từ 120 giây tới khoảng 15 phút và trở lại chu kỳ thường sau khi thành công. `/api/status` thêm số lỗi liên tiếp và lịch quét tiếp theo. Chưa tách lease gửi tin khỏi lease quét.
- Smoke/collector/simulate hiện có đều đạt. Đọc IUH thật bằng tài khoản worker 3/3 lượt thành công (2,1; 2,4; 1,1 giây), thấy 2 bài. Không gửi tin thật.
- Đọc trạng thái Render thật vẫn `ConnectTimeout`, `fetch_events`, `events=0`, `seen=0`, 7 Email + 1 Telegram đang bật. Bản sửa chưa deploy tại thời điểm kiểm tra. Đã đề nghị kết nối Render để đọc log/triển khai, chưa có quyền quản trị Render hoặc xác nhận kết nối plugin; chưa khẳng định lỗi mạng production hết.
- Phát hiện PR #11 đã merge commit `099c3c9` vào main trước các commit chẩn đoán/retry mới, nên các commit sau không có CI PR. Đã tạo nhánh `fix/iuh-network-recovery` từ main mới và chuyển đủ các commit tiếp nối sang; cần dùng PR mới cho phần sửa mạng xấu, không dựa vào CI cũ của #11.
- Đã tạo draft PR [#12](https://github.com/hungtintran89-code/WebNoticeIUH/pull/12). Job `ci` của commit `97597b4` đạt trên GitHub, bao gồm 13 kiểm thử mạng xấu mới: https://github.com/hungtintran89-code/WebNoticeIUH/actions/runs/53334684473 . Anh trả lời chưa kết nối được Render và cần hướng dẫn; đã hướng dẫn luồng Connect → đăng nhập Render → Authorize. Đang chờ quyền truy cập runtime để tiếp tục chẩn đoán, không coi CI xanh là đã khắc phục đường mạng production.

## 03/01/2027: hướng xử lý lâu dài lỗi mạng

- Theo yêu cầu không phụ thuộc máy local, thêm `NETWORK_RECOVERY.md`: kiểm tra DNS/TCP/TLS/HTTP ngay trên runtime Render, nhờ hỗ trợ xử lý đường mạng nếu lỗi, rồi chọn backend luôn bật. Nâng compute tránh ngủ nhưng không bảo đảm chữa lỗi kết nối tới IUH.
- `tools/diagnose_iuh_network.py` không đăng nhập, không dùng secret, không gửi tin. Chạy local 3/3 lượt đạt, HTTP 200; tổng mỗi lượt khoảng 0,49–1,17 giây. Chưa chạy được script này trên runtime Render vì bản code mới chưa deploy và gói Free không có Shell. Hướng dẫn có Start Command tạm để ghi kết quả vào Logs khi deploy.
- Chưa thay đổi host, mua compute, cấu hình production hoặc triển khai. Hướng ưu tiên là mạng Render hoạt động + compute luôn bật; nếu không khắc phục được, chuyển backend sang máy chủ đã kiểm tra mạng và quyền truy cập. Collector local trong PR vẫn chỉ là phương án dự phòng.

## 03/01/2027: điều tra bài mới không được gửi

- Trên Render, `/api/status` cho thấy worker còn heartbeat, 7 Email và 1 Telegram đang bật, nhưng `last_success` trống, `events=0`, `seen=0`, lỗi `ConnectTimeout` tại `fetch_events`. Gọi `/api/tick` thật trả HTTP 503 `ConnectTimeout`; không có hàng gửi nào được tạo từ hoạt động IUH.
- Máy local dùng tài khoản worker đã được cấp đăng nhập IUH thành công, đọc 2 hoạt động và thấy bài mới `#myModal_4509`. Vậy lỗi nằm ở kết nối từ Render tới IUH, trước CAPTCHA/OCR. `/health` và cron ping chỉ chứng minh web sống.
- Phát hiện thêm: lần quét thành công đầu tiên tạo mốc và không gửi các bài có sẵn; nếu chỉ sửa mạng mà không chọn bài bù, hoạt động mới đã xuất hiện trong thời gian gián đoạn sẽ bị bỏ lỡ.
- Nhánh `fix/remote-iuh-collector`: thêm API snapshot có `X-Cron-Secret`, công cụ `tools/collect_iuh.py` chạy trên máy truy cập được IUH, và bù một key đã thấy trên trang đúng một lần. Worker Render có `IUH_SCAN_MODE=collector` để vẫn xử lý Telegram/gửi tin nhưng bỏ quét IUH trực tiếp. Không đổi sơ đồ người đăng ký Supabase.
- Kiểm thử offline `tools/check_collector.py` đạt: chặn thiếu khóa/link ngoài, tạo mốc, gửi bù một lần cho Email + Telegram giả, gửi bài mới kế tiếp và lưu `events`/`seen`/`deliveries`. `tools/smoke_check.py` và `tools/simulate_activity.py` đạt. Công cụ mới đọc IUH thật ở chế độ xem trước, thấy đúng 2 bài; chưa đẩy snapshot hay gửi tin thật vì Render chưa triển khai API mới.
- Bộ `tools/run_tests.py` cũ hiện có 7 failures, 23 errors do nhiều kiểm thử còn dựa vào giao diện/admin và cách lưu cũ; không phải cổng CI hiện tại. Cần dọn sau, không dùng kết quả đó để khẳng định luồng mới lỗi.
- Đã push 6 commit lên nhánh `fix/remote-iuh-collector` và tạo draft PR [#11](https://github.com/hungtintran89-code/WebNoticeIUH/pull/11). GitHub job `ci` của commit `aa677bf` đã hoàn tất thành công; kiểm thử local `check_repository.py`, compile, `check_collector.py`, `smoke_check.py`, `simulate_activity.py` cũng đạt.
- Việc còn lại: triển khai PR vào Render, đặt `IUH_SCAN_MODE=collector`, chạy lệnh bù key một lần và chạy collector định kỳ trên máy truy cập được IUH; sau đó đối chiếu `/api/status` và tin nhận thực tế. Chưa gửi thông báo bài IUH mới cho người dùng production tại thời điểm này.

## 01/01/2027: viết lại README cho người dùng và người triển khai

- Đọc lại Flask routes, worker, Telegram/Email, database, `render.yaml`, `vercel/vercel.json` và CI; tham khảo bố cục README của Uptime Kuma và changedetection.io rồi viết nội dung riêng cho IUH Watch.
- README mới đưa liên kết [web công khai](https://iuh-watch.vercel.app/) lên đầu, hướng dẫn đăng ký Telegram/Email, sơ đồ luồng, chạy local, triển khai Render + Vercel, chẩn đoán `events=0` và test an toàn. Sửa mô tả Vercel theo cấu hình thực tế: chuyển tiếp mọi yêu cầu tới Render.
- Link web trả HTTP 200; các liên kết file trong README tồn tại; `tools/check_repository.py` đạt. Đây là thay đổi tài liệu, không thay logic worker hoặc OCR.
- Mốc cũ ghi `/api/status` 404 chỉ đúng tại thời điểm chưa deploy PR #9. Sau khi PR #9 được triển khai, đã gửi một tin `[THỬ NGHIỆM]` tới 6/6 người đang bật; luồng quét IUH trên Render vẫn từng báo `ConnectTimeout` và cần xác minh riêng.

## 31/12: mô phỏng hoạt động mới và thêm broadcast thử có nhãn

- Thêm `tools/simulate_activity.py`: trang IUH giả hoàn toàn trên máy, SQLite tạm, 2 Email + 2 Telegram giả, bộ gửi giả. Chạy đạt: mốc đầu 1 hoạt động/0 tin, thêm hoạt động thành 2 `events`/2 `seen` và 4 tin, quét lại 0 tin; không truy cập trường hay gửi ra ngoài.
- Theo lựa chọn của anh, thêm `POST /api/test-broadcast` có `X-Cron-Secret` và JSON xác nhận cố định; xếp một tin `[THỬ NGHIỆM]` cho mọi người đang bật trong Supabase, giới hạn một đợt/giờ. Tin thử chỉ vào `deliveries`, không vào `events`/`seen` hay web IUH. `tools/send_test_broadcast.py` xem trước số người nhận; cần `--send` để gửi thật.
- Tách gửi hàng đợi thành `deliver_due` và cho worker thử lại mỗi 15 giây độc lập với kết quả quét IUH. `/api/status` có kết quả đợt thử gần nhất. Smoke check offline đạt với 4 người giả, chặn đợt lặp và gửi hàng đợi khi không gọi IUH. Anh đã cho phép gửi tin thử thật tới mọi người đang bật. Kiểm tra Render sau khi push: `/api/status` trả HTTP 404, nên bản chạy chưa có endpoint của nhánh này và chưa có tin thật nào được gửi. Cần merge/deploy nhánh rồi mới chạy lệnh `--send`.

## 31/12: chạy thử luồng Email mới trên localhost

- Local `.env` hiện không có cấu hình Brevo/Gmail. Tạo `tools/local_email_trial.py` để chạy app thật trên `127.0.0.1:5051` với SQLite tạm, worker tắt và mail giả; mã 6 số xem tại `/__local_test_code`. Bản thử không dùng IUH, Supabase, Telegram hoặc gửi thư thật.
- Server local đã chạy; `GET /` trả HTTP 200. Kiểm tra HTTP trọn luồng đạt: xin mã, nhập mã thấy `Đã đăng ký nhận tin`, bấm hủy rồi trở về form đăng ký. Cổng 5051 đang dùng cho anh thử thủ công.

## 31/12: xác minh Email là đăng ký nhận tin ngay

- Theo yêu cầu mới, nhập đúng mã 6 số lập tức upsert `subscribers` Email với `enabled=1`; không còn nút đăng ký riêng. Trang hiển thị `Đã đăng ký nhận tin` và nút `Hủy đăng ký nhận tin`.
- Nút hủy dùng phiên Email đã xác minh, chuyển `enabled=0`, hủy các lượt gửi đang chờ và xóa trạng thái xác minh khỏi cookie; người dùng trở về form đăng ký. Không xin mã hủy lần hai. Mã xác minh trong email ghi rõ thao tác này bật nhận thông báo.
- Smoke check offline đã đạt: mã đúng tự bật nhận, giao diện hiện trạng thái, hủy tắt nhận và loại Email khỏi hàng gửi. Chưa gửi mail thật hoặc triển khai production trong bước này.

## 31/12: nâng cấp quan sát và độ bền worker

- Sửa Telegram polling: trước đây update cũ/nhóm bị bỏ qua trước khi lưu offset, có thể khiến bot kẹt ở 100 update cũ và không tới `/start` mới. Nay luôn tiến offset sau update đã xử lý hoặc bỏ qua; vẫn giữ lại update nếu gửi xác nhận thất bại để thử tiếp.
- GET IUH nay thử lại khi `ConnectTimeout` hoặc `ReadTimeout`; timeout và số lần thử có thể chỉnh bằng `IUH_CONNECT_TIMEOUT`, `IUH_READ_TIMEOUT`, `IUH_GET_ATTEMPTS` với giới hạn rõ ràng. Mặc định 12 giây kết nối, 25 giây đọc, 2 lần thử. Đây chưa phải bằng chứng Render đã nối được IUH.
- Thêm `GET /api/status` bảo vệ bằng `X-Cron-Secret`, trả heartbeat, lần quét/lỗi/giai đoạn lỗi, số `events`/`seen`, số người nhận đang bật và trạng thái hàng gửi; không xuất tài khoản, địa chỉ hay token.
- Smoke check offline đạt cho retry timeout, Telegram `/start` sau 100 update bị bỏ qua, lưu Email, fanout 1 Email + 2 Telegram, endpoint trạng thái và request Brevo giả. Cần triển khai nhánh mới rồi kiểm tra `last_success`, `events`, `seen` trên Render/Supabase.

## 31/12: xác nhận worker production chưa lưu được sự kiện

- Supabase SQL do anh chạy cho thấy heartbeat và `last_check` có thời gian mới, nhưng `last_success = NULL`, `last_error = ConnectTimeout`, `events = 0`, `seen = 0`. Worker có chạy, nhưng chưa có ảnh chụp IUH nào lưu thành công trong Supabase. Render `/api/tick` cũng hai lần trả HTTP 503 `ConnectTimeout`; máy local đã đọc được 1 hoạt động ở 10/10 lượt trước đó.
- Tăng connect timeout IUH từ 5 lên 10 giây, thử lại tối đa một lần cho GET khi `ConnectTimeout`; không đặt cooldown đăng nhập 10 phút cho lỗi mạng. Ghi `last_error_phase` để phân biệt kẹt khi tải trang hoạt động, đăng nhập hay lưu sự kiện. Chưa thể khẳng định thay đổi này khắc phục được nếu tuyến mạng hoặc IP Render bị IUH chặn.
- Smoke check offline đã đạt: hoạt động đầu tiên tạo baseline, hoạt động mới vào hàng đợi cho 1 Email và 2 Telegram `enabled=1`; người tắt nhận không được xếp hàng, quét lại không tạo thông báo trùng. Đây chưa phải bằng chứng gửi thật từ Render vì production chưa quét IUH thành công.

## 31/12: kiểm tra production vì `events` chưa có dữ liệu

- Đối chiếu code: `/start` Telegram được worker đọc qua `getUpdates` và ghi `subscribers`; bảng `events` chỉ được ghi sau khi quét IUH thành công. Vì vậy có người nhận trong DB không chứng minh hoạt động IUH đã được lưu.
- Render `/health` trả HTTP 200. Gọi `/api/tick` bằng khóa hiện có: một lần `busy`, hai lần tiếp theo HTTP 503 với `status=ConnectTimeout`. Tài khoản worker trên Render có cấu hình (không trả `not_configured`), nhưng các lần quét trực tiếp này không hoàn thành. Trước đó cùng tài khoản đăng nhập IUH 10/10 lượt từ máy local.
- Chưa xác định lỗi kết nối Render → IUH là tạm thời hay kéo dài, cũng chưa đọc được `last_success`/heartbeat của Supabase vì phiên computer-use không khởi động được. Đã yêu cầu anh chạy truy vấn read-only các trạng thái và cho biết Start Command của Render; không kết luận worker đang gửi thông báo thành công.

## 31/12: làm rõ và lưu bước xác minh Email vào Supabase

- Ảnh Supabase có bốn người nhận `enabled=1`. Trường hợp Email mới của anh chỉ nhập mã 6 số, chưa bấm `Đăng ký nhận qua Email`; luồng cũ giữ email đã xác minh trong cookie phiên nhưng không tạo dòng `subscribers`, nên không thể nhận thông báo.
- Sau khi mã đúng, `subscribers` nay lưu email với `enabled=0` nếu chưa có; nút đăng ký chuyển sang `enabled=1`. Email đã bật sẵn vẫn giữ nguyên. Giao diện và thông báo xác minh nói rõ còn phải bấm nút đăng ký.
- Smoke check offline đã đạt: xin mã giả, nhập mã, kiểm tra dòng `enabled=0`, bấm đăng ký và kiểm tra `enabled=1`. Không gửi Email thật, không kết nối Supabase production. Render `/health` trả HTTP 200, nhưng endpoint này không chứng minh DB hoặc worker hoạt động.
- Đối với lần xác minh trước khi sửa, nếu trình duyệt vẫn còn trạng thái đã xác minh thì anh chỉ cần bấm `Đăng ký nhận qua Email`; nếu không còn, xin mã mới rồi hoàn tất cả hai bước.

## 31/12: kiểm tra 10 lượt đăng nhập web IUH thật

- Thêm `tools/live_iuh_check.py`: mỗi lượt mở phiên web riêng, dùng OCR và hàm đăng nhập của worker, đọc mục Đăng ký tham gia, không thay đổi mốc bài đã xem hay gửi thông báo.
- Chạy 10 lượt tuần tự với tài khoản worker hiện có: 10/10 lượt đăng nhập và đọc bảng thành công; mỗi lượt có 1 hoạt động, cùng một ID. Hoạt động hiện tại đã đủ số lượng. Lần kiểm tra này không chứng minh phát tin cho người đăng ký vì không có hoạt động mới và không gửi tin thử.
- Cách chạy lại: `.\.venv-ci\Scripts\python.exe tools\live_iuh_check.py --runs 10 --pause 3`. Dữ liệu đăng nhập chỉ đọc từ môi trường hoặc database hiện có; đầu ra không chứa mật khẩu.

## 31/12: giải thích và sửa lượt CI bị hủy trên PR #4

- Lượt CI của commit `3d68cd7` hiện `Cancelled`, không phải kiểm tra ứng dụng thất bại. GitHub ghi `Canceling since a higher priority waiting request for ci-refs/pull/4/merge exists`; lượt `9d8a433` mới hơn đã qua toàn bộ check.
- Workflow dùng `cancel-in-progress: true`, nên commit liên tiếp trên cùng PR hủy lượt đang chạy. Đã bỏ khối `concurrency` để mỗi lượt CI hoàn thành và tránh dấu đỏ do hủy tự động. Check bắt buộc vẫn là job `ci`; không đổi các bước kiểm tra.
- Lịch sử cũ vẫn có thể hiển thị lượt bị hủy; xem kết quả check tại commit mới nhất khi quyết định merge. Chờ lượt CI mới sau push để xác nhận cấu hình mới.

## 31/12: chuyển mail sang Brevo HTTPS cho Render Free

- `email_api.py` ưu tiên Brevo Transactional Email API khi có `BREVO_API_KEY`, dùng `BREVO_SENDER_EMAIL` đã xác minh; nếu không có API key thì giữ đường Gmail SMTP cũ cho local. Cả mã xác nhận lẫn thông báo hoạt động dùng chung hàm gửi mail.
- Đã thêm hai biến Brevo vào `.env.example`, `create_env.py`, `render.yaml` và bộ kiểm tra không lộ key; cập nhật README/TASKS. Anh sẽ tự dùng cron ngoài gọi `/health` mỗi 10 phút; cron chưa được cấu hình trong repo.
- Smoke check cục bộ đã đạt: OCR, trang công khai, CSRF, health và request Brevo giả; kiểm tra file riêng tư cũng đạt. Không gửi mail thật. PR #3 đã merge trước lúc push phần Brevo, nên đã mở [draft PR #4](https://github.com/hungtintran89-code/WebNoticeIUH/pull/4) chỉ chứa thay đổi mail mới để CI chạy. Còn cần thử gửi thật sau khi anh đặt key cùng sender đã xác minh trên Render. Không đưa API key vào Git.

## 31/12: cấu hình Gmail để gửi cho người nhận

- Đã xác nhận mã gửi mail đọc `SMTP_USER` và `SMTP_APP_PASSWORD`, gửi bằng `smtp.gmail.com:465`. `.env` hiện có nhưng hai biến mail chưa được đặt; không ghi giá trị bí mật vào Git.
- Render blueprint hiện chọn `plan: free`. Theo tài liệu Render, web service Free chặn cổng SMTP 25/465/587, nên Gmail App Password chỉ đủ để chạy trên máy hoặc Render web service trả phí. README đã ghi hai đường triển khai rõ ràng; không tự đổi plan phát sinh chi phí.

## 31/12: chạy lại CI trên PR #3

- Ảnh GitHub cho thấy PR #3 vẫn **Draft** và ghi “Draft pull requests cannot be merged”. Dòng “Merging can be performed automatically” chỉ xác nhận nhánh không còn xung đột với `main`, không phải đã tự merge.
- Push checkpoint này lên `feat/public-subscriptions-rebased` để GitHub tạo lượt check `ci` mới. Không thay đổi mã ứng dụng hoặc worker.

## 31/12: đồng bộ CI với branch rules

- Branch rules của anh yêu cầu check `ci`, trong khi workflow cũ tạo check `Check public subscriptions and OCR`. Đã đổi ID và tên job thành `ci`, giữ đúng một job với kiểm tra dependency, cú pháp, file riêng tư, OCR và trang đăng ký công khai. Đã ghi hướng dẫn chọn required check trong README.
- Kiểm tra cấu hình repo cục bộ đạt: 1 job, tài nguyên đầy đủ, không theo dõi file riêng tư; `git diff --check` đạt. Check `ci` thật trên PR #3 đã [chạy thành công](https://github.com/hungtintran89-code/WebNoticeIUH/actions/runs/52884307352); GitHub báo `mergeable=true`, `mergeable_state=clean`.

## 31/12: chạy thử bản mới trên máy

- Đã chạy `app.py` bằng `.venv-ci` ở `http://127.0.0.1:5000/`. Trang chủ trả HTTP 200, có thẻ Telegram và Email, không có trường mật khẩu IUH; `/health` trả `ok=true`.
- Worker nền báo `status=checked`, tức đã hoàn thành một lượt đọc IUH trong phiên chạy thử. Tiến trình web cần tiếp tục chạy để nhận thông báo; nếu máy tắt hoặc phiên tiến trình kết thúc, mở lại bằng lệnh trong README.

## 31/12: giải quyết xung đột với main mới

- GitHub báo PR #2 không tự merge vì `main` đã nhận PR #1 sau khi nhánh tính năng được tách. Đã fetch `origin/main`, tạo nhánh mới `feat/public-subscriptions-rebased`, merge toàn bộ tính năng công khai và giải quyết các xung đột trong app, giao diện, database, tài liệu và smoke check. Nhánh cũ vẫn được giữ làm bản lưu.
- Đã commit mốc merge `fdcd7be`. Kiểm tra nhẹ: cú pháp Python đạt; kiểm tra file repo, tài nguyên và loại file riêng tư đạt; smoke check OCR/trang công khai/CSRF/health đạt. Lần smoke đầu trên Windows bị sandbox chặn ghi database tạm; đã chuyển database tạm vào `data/`, commit `44581fc` và chạy lại với quyền ghi, kết quả đạt.
- Đã push nhánh mới và mở [draft PR #3](https://github.com/hungtintran89-code/WebNoticeIUH/pull/3) thay cho PR #2. GitHub trả `mergeable=true`; CI đang chạy tại thời điểm ghi. Không chạy bộ test cũ của giao diện tài khoản IUH từng người.

## 31/12: đo 100 lượt đăng nhập IUH

- Anh yêu cầu chạy 100 phiên đăng nhập thật, thống kê thành công/thất bại và sửa OCR nếu gặp lỗi. `benchmark_login.py` dùng cookie mới cho mỗi phiên, tối đa một lần gửi form/phiên, tối thiểu 5 giây giữa hai phiên; dừng ngay khi gặp lỗi để phân tích. Ảnh CAPTCHA và báo cáo nằm trong `data/benchmark-100-20261231/`, không đưa lên Git.
- Đã nâng giới hạn từ 50 lên 100. Chạy xong **100/100 phiên**, **98 đăng nhập thành công, 2 thất bại** (98%). Có 99 lần gửi form và 412 ảnh CAPTCHA; lượt 68 không gửi form vì bộ lọc từ chối 20 ảnh. Không chạy test giao diện hoặc bộ test khác theo yêu cầu.
- Lượt 1–6 đăng nhập thành công; lượt 7 IUH báo mã xác nhận sai. Ảnh đã gửi cho thấy mô hình OCR cũ đổi ký tự đầu từ `7` sang `2` khi phóng to. Đã sửa bộ lọc để chỉ gửi mã khi mô hình cũ đồng ý trên cả ảnh gốc và ảnh phóng to, sau đó tiếp tục đợt đo.
- Lượt 8–67 đều thành công. Lượt 68 hết 20 ảnh mà không chọn ảnh nào; phân tích ảnh số 2/3 cho thấy cả hai mô hình đồng ý trên ảnh gốc/phóng to, 3/4 biến thể hình học đồng ý, riêng ảnh nhị phân đổi `0` thành `O` hoặc đổi chữ hoa. Điều chỉnh cho phép tối đa một biến thể bất đồng, vẫn đòi hai mô hình đồng ý trên ảnh gốc và phóng to.
- Lượt 69–100 với bản OCR cuối: **32/32 đăng nhập thành công**. Báo cáo chi tiết ở `data/benchmark-100-20261231/report.md` và `summary.json` (không đưa lên Git). Đợt đo thay đổi thuật toán ở giữa nên 98% là tỷ lệ của cả quá trình thích nghi, không phải tỷ lệ cố định của bản cuối hoặc cam kết cho mọi CAPTCHA.

## 31/12: một nguồn IUH, nhiều người nhận — trạng thái hiện tại

- Nhánh `feat/minimal-email-telegram` bắt đầu từ `main`; worker tiếp tục dùng một tài khoản IUH riêng được mã hóa trong database. Giao diện công khai không nhận MSSV hay mật khẩu.
- Trang chia hai thẻ Telegram và Email. Telegram nhận qua `/start`, hủy qua `/stop`. Email gửi mã qua Gmail, xác nhận xong tra DB rồi hiện nút Đăng ký nhận hoặc Hủy nhận; hủy cần mã lần nữa.
- Đã thêm bảng `subscribers`, `email_challenges`, `deliveries`, hàng gửi theo từng người nhận, SMTP và cấu hình Render. Đã thay CI cũ bằng smoke cơ bản cho giao diện công khai và OCR.
- Đã commit từng phần và push nhánh. Draft PR [#2](https://github.com/hungtintran89-code/WebNoticeIUH/pull/2) đã mở để GitHub chạy CI. Theo yêu cầu anh **không chạy test cục bộ**; chưa xác minh luồng Gmail hay Telegram thật ở phiên bản mới. Anh cần tự điền `SMTP_USER` và `SMTP_APP_PASSWORD` vào `.env` hoặc Render; không gửi App Password qua chat.

### Ghi chú về phần bên dưới

Các mốc dưới đây thuộc bản cũ có form MSSV công khai và liên kết một chat Telegram. Chúng được giữ làm lịch sử, không mô tả giao diện hiện tại.

> Cập nhật: **22:37 30/12/2026, giờ Việt Nam**.
> Trạng thái: **luồng chức năng đã hoàn tất và đang theo dõi thật**. Telegram đã liên kết/gửi kiểm thử thành công; lượt chạy tự động đã xác nhận.
> Sau mất điện: đọc file này và [Y_TUONG_CHINH.md](Y_TUONG_CHINH.md), rồi kiểm tra mã và tiến trình thực tế. Không giả định server còn chạy.

## Yêu cầu đã chốt

- Web tối giản: mở localhost thấy ngay MSSV, mật khẩu IUH, Nhận thông báo / Dừng nhận.
- Đọc mục Đăng ký tham gia, lưu database; có bài mới sau khi bật thì gửi Telegram đã liên kết.
- Ưu tiên tool đọc captcha, đăng nhập và lấy thông báo. CI vừa đủ, một job, không ép format/coverage.
- Repo: https://github.com/hungtintran89-code/WebNoticeIUH.git. Commit/push theo từng mốc.
- Cập nhật file này sau mỗi mốc quan trọng. Không ghi mật khẩu, token, cookie hoặc mã Start vào tài liệu.

## Đã làm

- OCR cục bộ với hai mô hình ONNX, đối chiếu biến thể ảnh; CSRF/captcha/cookie cùng phiên. Không bảo đảm đúng mọi captcha; giới hạn thử và có thời gian chờ khi lỗi.
- Đọc đúng bảng đăng ký, dùng ID popup ổn định; đổi số người đăng ký không tạo bài mới.
- SQLite/PostgreSQL: settings, seen, events, notification_outbox. Lưu snapshot và xếp hàng cùng giao dịch.
- Bật lần đầu lấy mốc; bài mới xếp hàng; quét lại không gửi trùng. Dừng hủy hàng chờ; bật lại không gửi dồn.
- Giữ tin lỗi để thử lại có khoảng chờ; khóa database và phiên bản cấu hình tránh công việc cũ ghi đè khi đổi tài khoản/dừng.
- Telegram: token trên web hoặc .env; liên kết Start hết hạn, chỉ nhận đúng chat cá nhân. Không xóa webhook có sẵn.
- Một lệnh app.py chạy web + worker nền. Localhost mở trực tiếp form; public host vẫn yêu cầu mật khẩu quản trị.
- Giao diện một trang đã kiểm tra desktop/mobile, không tràn ngang; tài nguyên font/icon đóng gói sẵn.
- README.md, .env.example, create_env.py đã cập nhật theo luồng tối giản.
- CI một job: dependency, cú pháp, loại file riêng tư, test offline, smoke mô hình OCR thật và HTTP local. Không bắt format, coverage, audit hoặc test trình duyệt.
- Workflow tick chỉ chạy thủ công; chưa bật lịch GitHub khi chưa cấu hình deployment/secrets. Worker local vẫn hoạt động.

## Bằng chứng gần nhất

### Thực tế

- **22:13 ngày 30/12/2026**: xóa cookie lưu để bắt buộc đăng nhập lại; dùng web local yêu cầu worker đăng nhập IUH và đọc bảng thành công.
- Kết quả: **1 hoạt động**, nhận tin **tắt**, **0 gửi**, **0 chờ**. Localhost mở thẳng hai ô IUH.
- Bằng chứng riêng trên máy: data/ui-verification/live-check.json (không đưa lên Git).
- Đợt 21:32 cùng ngày cũng đọc được 1 hoạt động.
- Đây là các lượt xác minh chức năng, không phải phép đo độ chính xác OCR hiện tại trên 50 mẫu độc lập.
- **22:29 ngày 30/12/2026**: dùng Chromium với profile riêng, bấm nút chính trên web đã sửa, bắt buộc đăng nhập captcha lại bằng cách bỏ cookie lưu. Thành công: 1 hoạt động, 0 gửi, 0 chờ; nút Kiểm tra IUH tự dùng lại được. Ảnh đã che MSSV: data/ui-verification/live-browser.png. Đã xem ảnh và xác nhận danh sách hiển thị.
- **22:34**: anh bấm Start; tool xác nhận đúng chat cá nhân và Telegram xác nhận gửi tin liên kết. Bằng chứng riêng: data/ui-verification/telegram-live-check.json.
- **22:35**: kiểm tra luồng bài mới bằng database tạm và dữ liệu IUH ghi rõ KIỂM THỬ, nhưng gửi tới Telegram thật đã liên kết: mốc gửi **0**, bài mới gửi **1**, quét lại gửi **0**, đúng một lần gọi gửi API. Không thay đổi dữ liệu IUH thật. Bằng chứng: data/ui-verification/telegram-pipeline-check.json.
- **22:36**: theo lựa chọn rõ ràng của anh đã bật Nhận thông báo. Web báo Đang theo dõi hoạt động mới, 1 hoạt động đã lưu, hàng đợi thật 0 gửi/0 chờ; tin liên kết/kiểm thử không tính là bài IUH mới trong hàng đợi thật. Bằng chứng: data/ui-verification/monitoring-active.json.
- Telegram Bot API đã xác nhận gửi, không có API xác nhận anh đã đọc tin. Chưa có bằng chứng một bài IUH mới thực sự xuất hiện trong khoảng kiểm tra này; phần tạo bài mới được giả lập có nhãn rõ ràng.
- **22:37**: kiểm tra tự động tiếp theo thành công mà không bấm kiểm tra thủ công. Vẫn Đang theo dõi hoạt động mới, 1 hoạt động, 0 tin bài mới gửi/0 chờ. Bằng chứng: data/ui-verification/automatic-followup.json.

### Tự động / giả lập

- **58/58 test Python đạt** sau mốc sửa mới. Bản trước có coverage tham khảo 87%; chưa đo lại và không đặt ngưỡng coverage trong CI.
- Smoke test: nạp cả hai mô hình thật, loại ảnh trắng, chạy HTTP local và kiểm tra CSRF đạt.
- **10/10 test trình duyệt đạt** (5 luồng trên desktop và mobile): form trực tiếp, bài mới/gửi một lần/dừng-bật lại, liên kết Start, đọc IUH khi chưa có bot và đồng bộ nút ở nhiều tab. IUH/Telegram giả lập, database tạm, không gửi tin thật.
- Test tiến trình mới đã xác nhận: đọc lại tài khoản mã hóa, giữ mốc, lấy lại lease đã hết hạn, gửi tiếp hàng đợi một lần và lần quét sau không gửi trùng. Test dùng database tạm, không tác động dữ liệu thật.
- Đã xem ảnh chụp mobile, xác nhận form tối giản hiển thị đúng. Ảnh trong test-results/ (không đưa lên Git).
- pip check đạt trong .venv-ci. Lint, Bandit và audit đã chạy tham khảo; không phải cổng chặn CI.
- Phạm vi test: mốc, bài mới, trùng, bảng rỗng, retry Telegram, dừng khi fetch, đổi tài khoản, lease database, liên kết sai/hết hạn, bảo vệ public host, không lộ token qua lỗi.

## Git và việc còn lại

- Anh yêu cầu tiếp tục các nhiệm vụ trước, không dừng ở CI. Anh đã lưu token qua web, mở bot bấm Start và chọn **bật nhận thông báo ngay**. Các bước này đã thực hiện thành công.
- Đã sửa và kiểm tra: bấm Nhận thông báo khi chưa có Telegram vẫn yêu cầu đọc IUH để hiện danh sách; trạng thái nút kiểm tra/nhận/dừng cập nhật theo tiến trình, không cần tải lại thủ công.
- Đã xác minh khôi phục database/hàng đợi bằng tiến trình mới và tạo [TASKS.md](TASKS.md) để không bỏ sót việc. Đã push `da08644`; [CI 52781342949 thành công](https://github.com/hungtintran89-code/WebNoticeIUH/actions/runs/52781342949), gồm 58 test và smoke OCR/HTTP trên Ubuntu.

- Đã khởi tạo nhánh main, remote origin đúng repo. .env, data/, database, môi trường ảo và log bị Git bỏ qua.
- Đã commit và push bản đầu tiên: `90282ff` — `feat: add minimal IUH notice watcher and core CI`.
- GitHub Actions đã chạy thật trên Ubuntu/Python 3.13: **một job thành công, tất cả bước đạt**, gồm test nghiệp vụ và nạp hai mô hình OCR. [Run 52779144716](https://github.com/hungtintran89-code/WebNoticeIUH/actions/runs/52779144716).
- GitHub cảnh báo mô hình common.onnx lớn hơn mức khuyến nghị 50 MB; push vẫn thành công. Không đổi cách tải mô hình trong mốc này.
- **Telegram thật đã xác minh**: chat được liên kết bằng Start; Telegram xác nhận tin liên kết và thông báo kiểm thử. Token, chat ID và mã Start không ghi vào Git.
- Vòng theo dõi thật đang bật mỗi 60 giây; đã quan sát thêm lượt tự động thành công. Checklist TASKS.md đã hoàn tất, không còn thiếu cấu hình. Hoạt động liên tục phụ thuộc tiến trình app.py và máy/mạng còn chạy; khi mất điện làm theo hướng dẫn chạy lại bên dưới.

## File chính

| File | Vai trò |
|---|---|
| app.py, templates/, static/ | Web tối giản, cấu hình, trạng thái trực tiếp |
| watcher.py, captcha_ocr.py | Đăng nhập/OCR, đọc bảng, gửi hàng đợi |
| worker.py | Vòng nền, kiểm tra thủ công, heartbeat |
| store.py, configuration.py, crypto.py | Database, khóa, cấu hình mã hóa |
| telegram_api.py, telegram_link.py | Bot API, liên kết Start |
| tools/, tests/ | Kiểm tra chức năng và smoke; trình duyệt tùy chọn |
| .github/workflows/ci.yml | CI một job |
| data/watch.sqlite3 | Database thật, không xóa để làm sạch |

## Chạy lại sau mất điện

```powershell
cd C:\TaiLieuHoc\Project\ToolReadCaptcha
.\.venv-ci\Scripts\python.exe app.py
```

- Bản đã kiểm tra gần nhất dùng .venv-ci; .venv cũ chưa được đồng bộ dependency. Cài mới theo README.md vào .venv cũng được.
- Mở http://127.0.0.1:5000/. App tự chạy worker; không cần chạy thêm worker.py.
- Trước khi mở thêm server, kiểm tra /health và xác minh tiến trình đang giữ cổng. Không tắt tiến trình không rõ nguồn gốc.
- Bản server thật hiện tại đã khởi động lại sau khi sửa giao diện/local-access. Không bật auto-reload.
- Giữ nguyên DATA_ENCRYPTION_KEY; sao lưu riêng database và khóa. Không đưa .env lên Git.
- Sau khi tiến trình chết đột ngột, lease cũ có thể cần khoảng 5 phút hết hạn; không xóa khóa khi có worker khác còn chạy.

## Nhật ký mốc

| Thời điểm (VN) | Mốc |
|---|---|
| 30/12/2026, 21:32 | Đọc IUH thật, lưu 1 hoạt động |
| 30/12/2026, 21:45 | Tạo tài liệu ý tưởng/tiến độ; thu gọn web theo yêu cầu |
| 30/12/2026, sau 22:08 | 57 test, smoke OCR/HTTP đạt; giảm CI theo phản hồi mới |
| 30/12/2026, 22:13 | Đăng nhập mới IUH thành công; 6 test trình duyệt đạt |
| 30/12/2026, 22:20 | Push 90282ff thành công; CI một job xanh trên GitHub; kiểm tra lại cấu hình Telegram vẫn trống |
| 30/12/2026, 22:29 | Luồng lưu/đọc IUH trước khi có Telegram chạy thật thành công qua Chromium; 58 test Python + 10 test trình duyệt đạt |
| 30/12/2026, 22:32 | da08644 đã push, CI xanh. Đã hướng dẫn nhập token trên web; anh chọn liên kết bằng Start, đang chờ token để thực hiện bước này |
| 30/12/2026, 22:34–22:36 | Start liên kết thành công; gửi thật 1 thông báo KIỂM THỬ, quét lại không trùng; anh chọn bật nhận và web đã theo dõi thật |
| 30/12/2026, 22:37 | Quan sát thêm lượt tự động thành công; hoàn tất checklist chức năng và lưu checkpoint cuối |
