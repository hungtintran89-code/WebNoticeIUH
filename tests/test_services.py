from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from dashboard import activity_view, display_time, load_benchmark
from telegram_api import call, send_message, TelegramError
import worker


class TelegramAdapterTests(unittest.TestCase):
    def test_missing_token_never_makes_a_request(self):
        with patch("telegram_api.requests.post") as post:
            with self.assertRaises(TelegramError) as caught:
                call("", "getMe")
        self.assertEqual(caught.exception.code, "not_configured")
        post.assert_not_called()

    def test_success_and_rate_limit_use_safe_result_types(self):
        response = Mock(status_code=200)
        response.json.return_value = {"ok": True, "result": {"id": 17}}
        with patch("telegram_api.requests.post", return_value=response) as post:
            self.assertEqual(call("123:test-token", "getMe"), {"id": 17})
        self.assertEqual(post.call_args.kwargs["timeout"], (5, 20))
        response.status_code = 429
        response.json.return_value = {"ok": False, "error_code": 429, "parameters": {"retry_after": 60}}
        with patch("telegram_api.requests.post", return_value=response):
            with self.assertRaises(TelegramError) as caught:
                call("123:test-token", "sendMessage")
        self.assertEqual(caught.exception.code, "rate_limited")
        self.assertEqual(caught.exception.retry_after, 60)

    def test_invalid_json_is_reported_without_response_body(self):
        response = Mock()
        response.json.side_effect = ValueError("private upstream response")
        with patch("telegram_api.requests.post", return_value=response):
            with self.assertRaises(TelegramError) as caught:
                call("123:test-token", "getMe")
        self.assertEqual(str(caught.exception), "network")

    def test_message_is_plain_text_and_stays_within_limit(self):
        with patch("telegram_api.call", return_value={"message_id": 1}) as api:
            send_message("123:test-token", "456", "a" * 5000)
        data = api.call_args.args[2]
        self.assertEqual(len(data["text"]), 4000)
        self.assertNotIn("parse_mode", data)
        self.assertEqual(data["disable_web_page_preview"], "true")


class PresenterTests(unittest.TestCase):
    def test_dates_are_displayed_in_vietnam_time(self):
        self.assertEqual(display_time("2026-12-30T14:00:00Z"), "21:00 · 30/12/2026")
        self.assertEqual(display_time("2026-12-30T14:00:00"), "21:00 · 30/12/2026")
        for bad in (None, "", "—", "invalid"):
            self.assertEqual(display_time(bad), "Chưa có dữ liệu")

    def test_event_capacity_and_links_do_not_create_false_open_status(self):
        view = activity_view(
            {
                "title": "HOẠT ĐỘNG (100/100)",
                "status": "Đã đủ số lượng",
                "link": "javascript:alert(1)",
                "deadline": "07-01-2027",
                "detail_links": ["javascript:void(0)", "https://example.com/event"],
            }
        )
        self.assertFalse(view["is_open"])
        self.assertEqual(view["capacity_percent"], 100)
        self.assertEqual(view["link"], "")
        self.assertEqual(view["detail_links"], ["https://example.com/event"])
        self.assertEqual(view["deadline"], "07/01/2027")
        self.assertTrue(activity_view({"status": "Còn chỗ"})["is_open"])
        self.assertEqual(activity_view({})["status_kind"], "unknown")

    def test_benchmark_rate_is_derived_from_counts_not_untrusted_summary_rate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "data/benchmark-test"
            path.mkdir(parents=True)
            summary = path / "summary.json"
            with patch("dashboard.ROOT", root):
                summary.write_text("not json", encoding="utf-8")
                self.assertIsNone(load_benchmark())
                summary.write_text(json.dumps({"completed": 3, "successes": 4}), encoding="utf-8")
                self.assertIsNone(load_benchmark())
                summary.write_text(
                    json.dumps({"completed": 2, "successes": 1, "success_rate": 1}), encoding="utf-8"
                )
                self.assertEqual(load_benchmark()["rate"], 50)
                (path / "report.md").write_text("test report", encoding="utf-8")
                self.assertEqual(load_benchmark()["report"], path / "report.md")


class WorkerTests(unittest.TestCase):
    def run_cycles(self, states, times, tick_result=None):
        stop, wake, store = Mock(), Mock(), Mock()
        stop.is_set.side_effect = [False] * len(states) + [True]
        store.get_many.side_effect = states
        output = io.StringIO()
        with (
            patch("worker._stop", stop),
            patch("worker._wake", wake),
            patch("store.Store", return_value=store),
            patch("watcher.tick", return_value=tick_result or {"ok": True, "status": "checked"}) as tick,
            patch("worker.time.time", side_effect=times),
            patch.dict(os.environ, {"POLL_SECONDS": "60"}),
            redirect_stdout(output),
        ):
            worker.run_loop()
        return store, tick, output.getvalue()

    def test_schedule_does_not_check_again_before_interval(self):
        enabled = {"notifications_enabled": "1", "manual_check_requested": "0"}
        store, tick, _ = self.run_cycles([enabled, enabled, enabled], [1000, 1000, 1002, 1061, 1061])
        self.assertEqual(tick.call_count, 2)
        store.put.assert_any_call("worker_heartbeat", "1000")

    def test_manual_check_runs_while_notifications_are_off(self):
        store, tick, _ = self.run_cycles(
            [
                {"notifications_enabled": "0", "manual_check_requested": "1"},
                {"notifications_enabled": "0", "manual_check_requested": "0"},
            ],
            [1000, 1000, 1002],
        )
        tick.assert_called_once_with(manual=True)
        store.put.assert_any_call("manual_check_requested", "0")

    def test_loop_recovers_without_logging_sensitive_exception_text(self):
        _, tick, output = self.run_cycles(
            [RuntimeError("private-token-in-error"), {"notifications_enabled": "0"}], [1000, 1002]
        )
        tick.assert_not_called()
        self.assertIn("RuntimeError", output)
        self.assertNotIn("private-token-in-error", output)

    def test_start_is_singleton_and_can_be_disabled(self):
        with patch.dict(os.environ, {"AUTO_WATCHER": "0"}):
            self.assertIsNone(worker.start_background())
        thread = Mock()
        thread.is_alive.return_value = True
        with (
            patch.dict(os.environ, {"AUTO_WATCHER": "1"}),
            patch("worker._thread", None),
            patch("worker._stop") as stop,
            patch("worker.threading.Thread", return_value=thread) as constructor,
        ):
            self.assertIs(worker.start_background(), thread)
            self.assertIs(worker.start_background(), thread)
            constructor.assert_called_once()
            thread.start.assert_called_once()
            stop.clear.assert_called_once()
        with patch("worker._stop") as stop, patch("worker._wake") as wake:
            worker.stop_background()
            stop.set.assert_called_once()
            wake.set.assert_called_once()

    def test_interval_is_validated(self):
        for value, expected in (("bad", 60), ("1", 30), ("9999", 3600)):
            with self.subTest(value=value), patch.dict(os.environ, {"POLL_SECONDS": value}):
                self.assertEqual(worker.poll_seconds(), expected)
