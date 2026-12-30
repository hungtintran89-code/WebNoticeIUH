"""Read-only presentation data for the private dashboard."""

from datetime import datetime, timedelta, timezone, UTC
import json
from pathlib import Path
import re
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parent
LOCAL_TIMEZONE = timezone(timedelta(hours=7))


def read_json(path):
    try:
        value = Path(path).read_text(encoding="utf-8-sig")
        return json.loads(value)
    except (OSError, ValueError, TypeError):
        return None


def display_time(value):
    if not value or value == "—":
        return "Chưa có dữ liệu"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(LOCAL_TIMEZONE).strftime("%H:%M · %d/%m/%Y")
    except (ValueError, TypeError, AttributeError):
        return "Chưa có dữ liệu"


def safe_url(value):
    return value if isinstance(value, str) and urlparse(value).scheme in {"https", "http"} else ""


def activity_view(item):
    title = str(item.get("title", "Hoạt động IUH"))
    capacity = re.search(r"\((\d+)\s*/\s*(\d+)\)\s*$", title)
    if capacity:
        title = title[: capacity.start()].strip()
    if sum(char.isupper() for char in title) > len(title) / 2:
        title = title.capitalize()
    status = str(item.get("status", "Chưa rõ trạng thái"))
    normalized = status.lower()
    closed = any(word in normalized for word in ("đủ", "hết", "kết thúc", "đóng", "đã đăng ký"))
    is_open = not closed and any(word in normalized for word in ("còn chỗ", "đăng ký", "đang mở"))
    return {
        **item,
        "title": title,
        "status": status,
        "is_open": is_open,
        "status_kind": "open" if is_open else "closed" if closed else "unknown",
        "capacity": f"{capacity[1]} / {capacity[2]}" if capacity else "",
        "capacity_percent": min(100, round(int(capacity[1]) / max(1, int(capacity[2])) * 100))
        if capacity
        else 0,
        "link": safe_url(item.get("link")),
        "detail_links": [url for value in item.get("detail_links", []) if (url := safe_url(value))],
        "details": str(item.get("details", "")),
        "deadline": str(item.get("deadline", "Chưa công bố")).replace("-", "/"),
    }


def load_benchmark():
    candidates = sorted(
        (ROOT / "data").glob("benchmark-*/summary.json"), key=lambda path: path.stat().st_mtime, reverse=True
    )
    for path in candidates:
        summary = read_json(path)
        if not isinstance(summary, dict):
            continue
        total, successes = summary.get("completed"), summary.get("successes")
        if (
            not isinstance(total, int)
            or not isinstance(successes, int)
            or not 0 <= successes <= total
            or total < 1
        ):
            continue
        verification = read_json(path.with_name("verification.json")) or {}
        return {
            "total": total,
            "successes": successes,
            "failures": total - successes,
            "rate": round(successes / total * 100),
            "images": summary.get("captcha_images", 0),
            "submissions": summary.get("login_submissions", total),
            "checked_at": verification.get("finished_at"),
            "report": path.with_name("report.md") if path.with_name("report.md").is_file() else None,
        }
    return None


ERROR_MESSAGES = {
    "IUH_INVALID_CREDENTIALS": "Sai tài khoản hoặc mật khẩu IUH. Anh kiểm tra và xác nhận lại nhé.",
    "IUH_LOGIN_FORM_CHANGED": "Trang đăng nhập IUH đã thay đổi. Kết nối cần được kiểm tra lại.",
    "IUH_CAPTCHA_UNREADABLE": "Chưa đọc được mã xác nhận đủ chắc chắn. Anh có thể thử lại sau.",
    "IUH_LOGIN_FAILED": "Chưa đăng nhập được IUH. Kiểm tra mật khẩu hoặc thử lại sau.",
    "IUH_EVENT_TABLE_EMPTY_OR_CHANGED": "Chưa đọc được bảng hoạt động từ IUH. Dữ liệu cũ vẫn được giữ lại.",
    "login_cooldown": "Đang chờ trước lần đăng nhập tiếp theo. Anh thử lại sau vài phút nhé.",
    "not_configured": "Anh cần lưu tài khoản và nơi nhận Telegram trước khi kiểm tra.",
    "telegram_not_linked": "Anh cần liên kết Telegram trước khi nhận thông báo.",
    "TELEGRAM_SEND_FAILED": "Chưa gửi được Telegram. Tin mới vẫn được giữ trong hàng đợi để thử lại.",
}


def error_message(code):
    return (
        ERROR_MESSAGES.get(code, "Kết nối chưa hoàn tất. Anh kiểm tra mạng và thử lại sau.") if code else ""
    )
