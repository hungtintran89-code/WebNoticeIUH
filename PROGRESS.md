# Tiến độ — IUH Watch

## Điều chỉnh tiếp: một nút đúng trạng thái, lưu cờ theo MSSV

- **Đã hoàn tất và nạp trên localhost**: 62 test Python, 12 test trình duyệt, smoke OCR/HTTP đạt; đã kiểm tra đăng nhập IUH thật bằng profile mới. Cờ nhận cũ giữ nguyên. PR #1 được cập nhật theo từng commit, chưa merge.

- Đang sửa: khách chưa xác nhận chỉ có hai ô và Xác nhận; xác nhận thành công ẩn nút này, hiện Nhận hoặc Hủy theo cờ DB.
- Thêm bảng accounts: username, credentials mã hóa, notifications_enabled. Giữ cờ khi đăng nhập lại; chỉ thao tác nhận/hủy mới đổi cờ. Không tự biến ứng dụng thành dịch vụ nhiều người dùng đồng thời; worker hiện vẫn theo dõi cấu hình đang chọn.
- Phiên trình duyệt mới không được tự coi là đã xác nhận chỉ vì máy chủ có tài khoản đã lưu.
- Đã thêm bảng accounts và đồng bộ cờ nhận/hủy theo MSSV, kèm migration từ cấu hình cũ. Thêm xác nhận gắn với phiên trình duyệt; đang nối giao diện và kiểm thử.
- Đã nối ẩn/hiện: phiên mới hai ô trống + Xác nhận; thành công ẩn Xác nhận, hiện Nhận/Hủy. Thông tin Telegram/danh sách chỉ hiện sau xác nhận. Đang kiểm thử hồi quy.
- 62 test Python đã đạt, gồm lưu mật khẩu mã hóa/cờ độc lập theo MSSV, đăng nhập lại khôi phục lựa chọn và phiên mới không được dùng xác nhận có sẵn. Đang chạy 12 test trình duyệt.
- Smoke OCR/HTTP đạt. Lần trình duyệt đầu 10/12 đạt; hai assertion cũ đòi hiện trạng thái tài khoản khi người dùng đang sửa MSSV đã được đổi cho đúng yêu cầu mới (lúc sửa chỉ hiện Xác nhận). Đang chạy lại.
- Kết quả chạy lại: **12/12 test trình duyệt đạt**, 62 test Python đạt, smoke OCR/HTTP đạt. Đã sao lưu DB riêng trước migration và nạp server mới sau khi lượt quét cũ hoàn thành, không để lease mồ côi. Đang kiểm tra profile mới với tài khoản IUH thật.
- Kiểm tra IUH thật đạt: profile mới ban đầu hai ô trống + Xác nhận; đăng nhập xong ẩn Xác nhận, chỉ hiện Hủy vì cờ nhận đã bật. Giữ nguyên lựa chọn. Bằng chứng riêng data/ui-verification/account-state-live.json và hai ảnh đã che dữ liệu. Đã sửa thêm ẩn lỗi/trạng thái nền của phiên chưa xác nhận và bỏ banner đang xác nhận khi hoàn tất; cập nhật assertion cũ theo việc ẩn trạng thái này.

## Mốc mới: xác nhận tài khoản trước khi nhận tin

- Hoàn tất luồng mới, PR #1 đang chờ review. Đã dùng form Xác nhận trên server mới để đăng nhập IUH thật lại: verified=true, đang nhận tin vẫn giữ nguyên, 1 hoạt động, không lỗi. 60 test Python và 10 test trình duyệt đạt. Đã xem ảnh mobile, phần Telegram đã liên kết chỉ còn nút gửi thử.
- Sau lần restart giữa lượt quét, đã xác minh chỉ còn server mới và giải phóng đúng lease của server cũ đã dừng; kiểm tra thật sau đó thành công. Không xóa database hoặc cấu hình tài khoản.

- Đang thực hiện trên nhánh feat/verify-account-first. Màn hình có nút Xác nhận tài khoản, thử đăng nhập thật trước khi cho nhận/hủy nhận.
- Chỉ kết luận sai tài khoản/mật khẩu khi IUH báo rõ; lỗi captcha/mạng phải hiện đúng loại, có thử lại giới hạn.
- Thu gọn phần Telegram, giữ Gửi tin thử; tăng độ đậm giao diện. Commit nhỏ liên tục, cuối mốc mở PR.
- Checkpoint này mới ghi yêu cầu, chưa triển khai hoặc kiểm thử thay đổi mới.
- Mốc backend: đã thêm dấu xác nhận gắn với đúng MSSV/mật khẩu, chặn bật nhận nếu chưa xác nhận, phân loại phản hồi sai thông tin và lỗi captcha riêng. Đang kiểm thử và nối giao diện; chưa coi bản mới hoàn tất.
- Mốc giao diện: tách Xác nhận / Nhận / Hủy; ẩn phần Telegram đã liên kết và giữ nút gửi thử, màu xanh đậm hơn. Đang cập nhật test theo luồng mới.
- Đã chạy 59 test Python đạt, có ca chặn nhận khi chưa xác nhận và xác nhận thành công không tự bật nhận. Đang chạy kiểm tra trình duyệt; thêm ca sai tài khoản rõ ràng rồi chạy lại nhóm liên quan.
- Kết quả tiếp theo: 60/60 test Python và 10/10 test desktop/mobile đạt. Đã mở PR https://github.com/hungtintran89-code/WebNoticeIUH/pull/1 . Web local đã nạp giao diện mới; lượt nền IUH thật thành công. Bổ sung xóa cookie khi bấm Xác nhận để buộc kiểm tra lại thông tin đăng nhập, thay vì chỉ tái dùng phiên.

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
