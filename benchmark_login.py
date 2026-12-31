"""Measure independent OCR logins. No credentials or cookies are persisted."""

import argparse
from collections import Counter
from datetime import datetime, UTC
import hashlib
import json
from pathlib import Path
import re
import sys
import time

from bs4 import BeautifulSoup
from dotenv import dotenv_values
import requests

import watcher

ROOT = Path(__file__).resolve().parent


def revision():
    digest = hashlib.sha256()
    for filename in ("watcher.py", "captcha_ocr.py"):
        path = ROOT / filename
        if path.exists():
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def write_summary(directory, rows, total):
    successes = sum(row["success"] for row in rows)
    groups = {}
    for row in rows:
        groups.setdefault(row["revision"], []).append(row)
    summary = {
        "completed": len(rows),
        "target": total,
        "successes": successes,
        "failures": len(rows) - successes,
        "success_rate": successes / len(rows) if rows else 0,
        "login_submissions": sum(row["submissions"] for row in rows),
        "captcha_images": sum(row["captcha_images"] for row in rows),
        "refreshed_sessions": sum(row["captcha_images"] > 1 for row in rows),
        "discarded_images": sum(row["captcha_images"] - row["submissions"] for row in rows),
        "failure_reasons": dict(Counter(row["reason"] for row in rows if not row["success"])),
        "by_revision": [
            {
                "revision": key,
                "trials": len(group),
                "first_trial": group[0]["trial"],
                "last_trial": group[-1]["trial"],
                "successes": sum(row["success"] for row in group),
                "captcha_images": sum(row["captcha_images"] for row in group),
                "success_rate": sum(row["success"] for row in group) / len(group),
            }
            for key, group in groups.items()
        ],
    }
    (directory / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    lines = [
        "# Kết quả kiểm tra đăng nhập OCR",
        "",
        f"Đã thực hiện: {len(rows)}/{total} phiên đăng nhập mới.",
        f"Thành công: {successes}; thất bại: {len(rows) - successes}.",
        f"Tỷ lệ thành công: {summary['success_rate']:.1%}.",
        f"Số lần gửi form: {summary['login_submissions']}; ảnh captcha: {summary['captcha_images']}.",
        "",
        f"Phiên cần đổi ảnh: {summary['refreshed_sessions']}; ảnh bị loại trước khi gửi: {summary['discarded_images']}.",
        "",
        "Mỗi phiên dùng cookie mới, tối đa một lần gửi form. Không sửa đáp án bằng mắt.",
        "Các phiên bản được thay đổi khi gặp lỗi. Đây là đợt đo thích nghi, không phải so sánh trên cùng một bộ ảnh cố định.",
        "Kết quả đăng nhập không phải độ chính xác OCR trên mọi ảnh; ảnh bị loại chưa có đáp án được máy chủ xác nhận.",
        "",
        "| Phiên bản | Lần thử | Số phiên | Thành công | Tỷ lệ | Ảnh |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for group in summary["by_revision"]:
        lines.append(
            f"| {group['revision']} | {group['first_trial']}–{group['last_trial']} | {group['trials']} | {group['successes']} | {group['success_rate']:.1%} | {group['captcha_images']} |"
        )
    lines += ["", "| Lần | Phiên bản | Kết quả | Lý do | Ảnh | Giây |", "|---:|---|---|---|---:|---:|"]
    for row in rows:
        lines.append(
            f"| {row['trial']} | {row['revision']} | {'Đạt' if row['success'] else 'Lỗi'} | {row['reason']} | {row['captcha_images']} | {row['seconds']} |"
        )
    (directory / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


class MeasuredSession(requests.Session):
    def __init__(self, directory, number):
        super().__init__()
        self.directory = directory
        self.number = number
        self.images = 0
        self.submissions = 0
        self.codes = []
        self.feedback = []
        self.blocked = False
        self.headers.update({"User-Agent": "Mozilla/5.0 IUH-activity-watcher/1.0"})

    def request(self, method, url, **kwargs):
        response = super().request(method, url, **kwargs)
        if response.status_code in (403, 429):
            self.blocked = True
        return response

    def get(self, url, **kwargs):
        response = super().get(url, **kwargs)
        if url == watcher.CAPTCHA and response.ok:
            self.images += 1
            (self.directory / f"trial-{self.number:02d}-captcha-{self.images}.png").write_bytes(
                response.content
            )
        return response

    def post(self, url, **kwargs):
        if self.submissions:
            raise RuntimeError("BENCHMARK_SUBMISSION_LIMIT")
        self.submissions += 1
        self.codes.append(kwargs["data"].get("security_code"))
        response = super().post(url, **kwargs)
        page = BeautifulSoup(response.text, "html.parser")
        messages = [
            node.get_text(" ", strip=True) for node in page.select(".alert, .error, #error, .text-danger")
        ]
        messages += re.findall(r"alert\s*\(\s*['\"]([^'\"]+)['\"]\s*\)", response.text)
        for text in messages:
            for secret in (kwargs["data"].get("password"), kwargs["data"].get("mssv")):
                if secret:
                    text = text.replace(secret, "[redacted]")
            if text:
                self.feedback.append(text[:240])
        all_text = page.get_text(" ", strip=True).lower()
        if any(
            marker in all_text
            for marker in ("tài khoản đã bị khóa", "tài khoản bị khóa", "quá nhiều lần", "too many requests")
        ):
            self.blocked = True
        return response


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--total", type=int, default=50)
    parser.add_argument("--interval", type=float, default=5)
    args = parser.parse_args()
    if not 1 <= args.total <= 100 or args.interval < 5:
        parser.error("Use at most 100 trials and an interval of at least 5 seconds")
    directory = (ROOT / args.run_dir).resolve()
    if not directory.is_relative_to(ROOT / "data"):
        parser.error("run-dir must be inside data")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "trials.jsonl"
    rows = (
        [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    )
    if any(row.get("blocked") for row in rows):
        print(json.dumps({"result": "stopped_server_restriction"}), flush=True)
        return 3
    values = dotenv_values(ROOT / ".env")
    username = (values.get("IUH_USERNAME") or "").strip()
    password = values.get("IUH_PASSWORD") or ""
    if not username or not password:
        print(json.dumps({"result": "missing_credentials"}), flush=True)
        return 2
    code_revision = revision()
    for number in range(len(rows) + 1, args.total + 1):
        if rows:
            elapsed = time.time() - rows[-1]["finished_epoch"]
            time.sleep(max(0, args.interval - elapsed))
        started = time.monotonic()
        row = {
            "trial": number,
            "revision": code_revision,
            "started_at": datetime.now(UTC).isoformat(),
            "success": False,
            "reason": "",
            "blocked": False,
        }
        with MeasuredSession(directory, number) as session:
            try:
                response = watcher.login(session, username, password, max_attempts=1)
                row["success"] = watcher.logged_in(response)
                row["reason"] = "authenticated" if row["success"] else "not_authenticated"
            except Exception as exc:
                code = str(exc)
                allowed = {
                    "IUH_LOGIN_FORM_CHANGED",
                    "IUH_CAPTCHA_UNREADABLE",
                    "IUH_LOGIN_FAILED",
                    "BENCHMARK_SUBMISSION_LIMIT",
                }
                row["reason"] = code if code in allowed else type(exc).__name__
            row.update(
                {
                    "submissions": session.submissions,
                    "captcha_images": session.images,
                    "codes": session.codes,
                    "server_feedback": session.feedback,
                    "blocked": session.blocked,
                    "seconds": round(time.monotonic() - started, 3),
                    "finished_epoch": time.time(),
                }
            )
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        rows.append(row)
        summary = write_summary(directory, rows, args.total)
        print(
            json.dumps(
                {
                    "trial": number,
                    "success": row["success"],
                    "reason": row["reason"],
                    "revision": code_revision,
                    "codes": row["codes"],
                    "server_feedback": row["server_feedback"],
                    "completed": summary["completed"],
                    "successes": summary["successes"],
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        if not row["success"]:
            print(
                json.dumps(
                    {
                        "result": "stopped_server_restriction"
                        if row["blocked"]
                        else "paused_for_failure_analysis"
                    }
                ),
                flush=True,
            )
            return 3 if row["blocked"] else 4
    print(
        json.dumps({"result": "complete", "summary": write_summary(directory, rows, args.total)}), flush=True
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
