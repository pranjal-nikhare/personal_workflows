"""Unit and ASGI HTTP tests for the attendance workflow (no PostgreSQL connection)."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import anyio

from backend.core.config import Settings
from backend.main import create_app
from workflows.attendance.config import AttendanceSettings


class MutableClock:
    """Deterministic timezone-aware clock for testing."""

    def __init__(self, initial: datetime) -> None:
        self.current = initial

    def __call__(self) -> datetime:
        return self.current

    def advance(self, **kwargs) -> datetime:
        self.current = self.current + timedelta(**kwargs)
        return self.current


def asgi_request(
    app,
    method: str,
    url: str,
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict | list | str]:
    """Execute an HTTP request directly against the FastAPI ASGI app."""

    async def _run() -> tuple[int, dict | list | str]:
        parsed = urlsplit(url)
        raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
        req_headers: list[tuple[bytes, bytes]] = []
        if body is not None:
            req_headers.append((b"content-type", b"application/json"))
            req_headers.append((b"content-length", str(len(raw_body)).encode("ascii")))
        if headers:
            for k, v in headers.items():
                req_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": parsed.path,
            "raw_path": parsed.path.encode("ascii"),
            "query_string": parsed.query.encode("ascii"),
            "headers": req_headers,
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }

        sent_body = False
        status_code = 500
        chunks: list[bytes] = []

        async def receive():
            nonlocal sent_body
            if not sent_body:
                sent_body = True
                return {"type": "http.request", "body": raw_body, "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        await app(scope, receive, send)
        raw_resp = b"".join(chunks).decode("utf-8")
        try:
            return status_code, json.loads(raw_resp)
        except json.JSONDecodeError:
            return status_code, raw_resp

    return anyio.run(_run)


class AttendanceWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tz = ZoneInfo("Asia/Kolkata")
        self.clock = MutableClock(datetime(2026, 10, 9, 9, 30, tzinfo=self.tz))

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _make_app(
        self,
        *,
        api_key: str = "",
        wfo_min_minutes: int = 0,
        wfo_target_percent: float = 60.0,
    ):
        settings = Settings(
            db_enabled=False,
            database_url="postgresql+psycopg://dev_user:postgres@127.0.0.1:5433/app_db",
            local_data_dir=Path(self.tmp_dir.name),
            timezone="Asia/Kolkata",
            api_key=api_key,
        )
        attendance_settings = AttendanceSettings(
            db_name="mi_attendance",
            wfo_min_minutes=wfo_min_minutes,
            wfo_target_percent=wfo_target_percent,
            auto_close_max_hours=9,
        )
        app = create_app(settings=settings)
        app.state.attendance_settings = attendance_settings
        app.state.attendance_clock = self.clock
        return app

    def test_health_reports_json_mode_and_no_db_connection(self) -> None:
        app = self._make_app()
        status_code, payload = asgi_request(app, "GET", "/health")
        self.assertEqual(status_code, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["storage_mode"], "json")
        self.assertFalse(payload["db_connected"])
        self.assertEqual(payload["workflows"][0]["name"], "attendance")
        self.assertEqual(
            app.state.attendance_settings.resolved_db_url(app.state.settings.database_url),
            "postgresql+psycopg://dev_user:postgres@127.0.0.1:5433/mi_attendance",
        )

    def test_holidays_exclude_weekdays_only_and_are_separate_from_leave(self) -> None:
        app = self._make_app()
        base = "/api/v1/attendance"
        _, before = asgi_request(app, "GET", f"{base}/quarter")
        for day in ("08", "10", "12"):  # past Thursday, Saturday, future Monday
            code, result = asgi_request(
                app, "PUT", f"{base}/days/2026-10-{day}", {"status": "holiday"}
            )
            self.assertEqual(code, 200)
            self.assertEqual(result["day"]["effective_status"], "holiday")

        _, after = asgi_request(app, "GET", f"{base}/quarter")
        summary = after["summary"]
        self.assertEqual(summary["holiday_days_qtd"], 1)
        self.assertEqual(summary["holiday_days_full"], 2)
        self.assertEqual(summary["leave_days_full"], 0)
        self.assertEqual(summary["remaining_weekdays"], before["summary"]["remaining_weekdays"] - 1)
        self.assertEqual(summary["days_needed_for_target"], 39)
        self.assertEqual(after["months"][0]["holiday_days"], 2)
        for period, excluded in (("qtd", 1), ("full", 2)):
            key = f"working_days_{period}"
            self.assertEqual(summary[key], before["summary"][key] - excluded)
            self.assertEqual(after["months"][0][key], before["months"][0][key] - excluded)
        _, cleared = asgi_request(app, "DELETE", f"{base}/days/2026-10-08/override")
        self.assertEqual(cleared["quarter_summary"]["holiday_days_qtd"], 0)

    def test_delete_one_session_preserves_other_entries_and_updates_totals(self) -> None:
        app = self._make_app()
        base = "/api/v1/attendance"
        day = f"{base}/days/2026-10-09"
        asgi_request(app, "POST", f"{base}/check-in")
        self.clock.advance(minutes=45)
        asgi_request(app, "POST", f"{base}/check-out")
        asgi_request(app, "POST", f"{base}/check-in")
        self.clock.advance(minutes=10)
        _, status = asgi_request(app, "GET", f"{base}/status")
        first, active = status["today_sessions"]
        asgi_request(app, "PUT", day, {"status": "leave", "note": "Vacation"})

        path = f"{day}/sessions/{first['id']}"
        self.assertEqual(asgi_request(app, "DELETE", path.replace("10-09", "10-08"))[0], 404)
        code, result = asgi_request(app, "DELETE", path)
        self.assertEqual(code, 200)
        self.assertEqual(result["day"]["sessions"], [active])
        self.assertEqual(result["day"]["total_office_minutes"], 10)
        self.assertEqual(result["day"]["effective_status"], "leave")
        self.assertEqual(result["day"]["note"], "Vacation")
        self.assertEqual(asgi_request(app, "DELETE", path)[0], 404)

        _, result = asgi_request(app, "DELETE", f"{day}/override")
        self.assertEqual(result["day"]["effective_status"], "office")
        self.assertIsNone(result["day"]["note"])
        self.assertEqual(result["quarter_summary"]["wfo_days_qtd"], 1)
        code, result = asgi_request(app, "DELETE", f"{day}/sessions/{active['id']}")
        self.assertEqual(code, 200)
        self.assertEqual(result["day"]["effective_status"], "wfh")
        self.assertEqual(result["quarter_summary"]["wfo_days_qtd"], 0)
        _, status = asgi_request(app, "GET", f"{base}/status")
        self.assertFalse(status["is_in_office"])
        self.assertEqual(status["today_sessions"], [])
        self.assertEqual(status["today_total_seconds"], 0)

    def test_checkin_idempotent_checkout_and_multi_session(self) -> None:
        app = self._make_app()

        # Check-in at 09:30
        code, r1 = asgi_request(app, "POST", "/api/v1/attendance/check-in")
        self.assertEqual(code, 200)
        self.assertEqual(r1["action"], "checked_in")
        self.assertTrue(r1["is_in_office"])
        self.assertEqual(r1["day_status"], "office")

        # Duplicate check-in 15 min later is idempotent
        self.clock.advance(minutes=15)
        code, r2 = asgi_request(app, "POST", "/api/v1/attendance/check-in")
        self.assertEqual(code, 200)
        self.assertEqual(r2["action"], "already_checked_in")
        self.assertEqual(r2["session_minutes"], 15)

        # Status shows active session
        code, st = asgi_request(app, "GET", "/api/v1/attendance/status")
        self.assertEqual(code, 200)
        self.assertTrue(st["is_in_office"])
        self.assertEqual(st["active_session"]["elapsed_seconds"], 900)

        # Check-out 45 min later (total 60 min)
        self.clock.advance(minutes=45)
        code, r3 = asgi_request(app, "POST", "/api/v1/attendance/check-out")
        self.assertEqual(code, 200)
        self.assertEqual(r3["action"], "checked_out")
        self.assertFalse(r3["is_in_office"])
        self.assertEqual(r3["session_minutes"], 60)
        self.assertEqual(r3["today_minutes"], 60)

        # Check-out with no active session
        code, r4 = asgi_request(app, "POST", "/api/v1/attendance/check-out")
        self.assertEqual(code, 200)
        self.assertEqual(r4["action"], "no_active_session")

        # Second session same day via toggle (30 min)
        self.clock.advance(minutes=30)
        code, t1 = asgi_request(app, "POST", "/api/v1/attendance/toggle")
        self.assertEqual(code, 200)
        self.assertEqual(t1["action"], "checked_in")

        self.clock.advance(minutes=30)
        code, t2 = asgi_request(app, "POST", "/api/v1/attendance/toggle")
        self.assertEqual(code, 200)
        self.assertEqual(t2["action"], "checked_out")
        self.assertEqual(t2["session_minutes"], 30)
        self.assertEqual(t2["today_minutes"], 90)

    def test_cross_day_open_session_auto_closes(self) -> None:
        self.clock.current = datetime(2026, 10, 5, 10, 0, tzinfo=self.tz)
        app = self._make_app()

        code, _ = asgi_request(app, "POST", "/api/v1/attendance/check-in")
        self.assertEqual(code, 200)

        # Next day arrives without previous check-out
        self.clock.current = datetime(2026, 10, 6, 9, 15, tzinfo=self.tz)
        code, r2 = asgi_request(app, "POST", "/api/v1/attendance/check-in")
        self.assertEqual(code, 200)
        self.assertEqual(r2["action"], "checked_in")
        self.assertEqual(r2["date"], "2026-10-06")

        code, cal = asgi_request(app, "GET", "/api/v1/attendance/calendar?year=2026&month=10")
        self.assertEqual(code, 200)
        oct5 = next(d for d in cal["days"] if d["date"] == "2026-10-05")
        self.assertEqual(oct5["total_office_minutes"], 9 * 60)
        self.assertTrue(oct5["sessions"][0]["auto_closed"])

    def test_wfo_min_minutes_threshold(self) -> None:
        app = self._make_app(wfo_min_minutes=240)
        asgi_request(app, "POST", "/api/v1/attendance/check-in")
        self.clock.advance(minutes=60)
        asgi_request(app, "POST", "/api/v1/attendance/check-out")

        code, cal = asgi_request(app, "GET", "/api/v1/attendance/calendar?year=2026&month=10")
        self.assertEqual(code, 200)
        oct9 = next(d for d in cal["days"] if d["date"] == "2026-10-09")
        self.assertIsNone(oct9["auto_status"])
        self.assertEqual(oct9["effective_status"], "wfh")

        # Add another 180 min -> total 240 min meets threshold
        asgi_request(app, "POST", "/api/v1/attendance/check-in")
        self.clock.advance(minutes=180)
        asgi_request(app, "POST", "/api/v1/attendance/check-out")

        code, cal2 = asgi_request(app, "GET", "/api/v1/attendance/calendar?year=2026&month=10")
        oct9_after = next(d for d in cal2["days"] if d["date"] == "2026-10-09")
        self.assertEqual(oct9_after["auto_status"], "office")
        self.assertEqual(oct9_after["effective_status"], "office")

    def test_manual_overrides_and_quarterly_percentage_math(self) -> None:
        # Clock is Fri 2026-10-09 (Q4 2026: Oct 1..9 has 7 weekdays; full Q4 has 66 weekdays)
        app = self._make_app(wfo_target_percent=60.0)

        # Check-in today (Oct 9) -> 1 automatic Office day
        asgi_request(app, "POST", "/api/v1/attendance/check-in")

        # Mark Oct 5 as Office, Oct 6 as Office Work / Corrected, Oct 7 as Leave
        for day_str, st_val, note in [
            ("2026-10-05", "office", "Forgot shortcut"),
            ("2026-10-06", "office_work", "Client site visit"),
            ("2026-10-07", "leave", "Annual leave"),
        ]:
            code, mut = asgi_request(
                app,
                "PUT",
                f"/api/v1/attendance/days/{day_str}",
                body={"status": st_val, "note": note},
            )
            self.assertEqual(code, 200)
            self.assertTrue(mut["day"]["is_overridden"])

        code, qtr = asgi_request(app, "GET", "/api/v1/attendance/quarter?year=2026&quarter=4")
        self.assertEqual(code, 200)
        s = qtr["summary"]

        # QTD: 7 weekdays - 1 leave = 6 working days; WFO = 2 office + 1 office_work = 3 -> 50.0%
        self.assertEqual(s["total_weekdays_qtd"], 7)
        self.assertEqual(s["leave_days_qtd"], 1)
        self.assertEqual(s["working_days_qtd"], 6)
        self.assertEqual(s["wfo_days_qtd"], 3)
        self.assertEqual(s["qtd_percentage"], 50.0)

        # Full quarter: 66 weekdays - 1 leave = 65 working days; WFO = 3 -> 4.6%
        self.assertEqual(s["total_weekdays_full"], 66)
        self.assertEqual(s["leave_days_full"], 1)
        self.assertEqual(s["working_days_full"], 65)
        self.assertEqual(s["wfo_days_full"], 3)
        self.assertEqual(s["full_quarter_percentage"], 4.6)
        # ceil(0.6 * 65) = 39; 39 - 3 = 36 days needed
        self.assertEqual(s["days_needed_for_target"], 36)

        # Clear Oct 6 override -> reverts to WFH, WFO drops to 2 / 6 = 33.3%
        code, cleared = asgi_request(
            app, "DELETE", "/api/v1/attendance/days/2026-10-06/override"
        )
        self.assertEqual(code, 200)
        self.assertFalse(cleared["day"]["is_overridden"])
        self.assertEqual(cleared["day"]["effective_status"], "wfh")
        self.assertEqual(cleared["quarter_summary"]["wfo_days_qtd"], 2)
        self.assertEqual(cleared["quarter_summary"]["qtd_percentage"], 33.3)

    def test_dashboard_matches_status_and_selected_calendar(self) -> None:
        app = self._make_app(api_key="dashboard-test")
        base = "/api/v1/attendance"
        headers = {"X-API-Key": "dashboard-test"}
        self.assertEqual(asgi_request(app, "GET", base + "/dashboard")[0], 401)
        asgi_request(app, "POST", base + "/check-in", headers=headers)
        self.clock.advance(minutes=21)
        for query in ("", "?year=2025&month=12"):
            code, data = asgi_request(app, "GET", base + "/dashboard" + query, headers=headers)
            self.assertEqual(code, 200)
            self.assertEqual(data["status"]["today_total_seconds"], 1260)
            for field, suffix in (("status", ""), ("calendar", query)):
                _, expected = asgi_request(app, "GET", f"{base}/{field}{suffix}", headers=headers)
                self.assertEqual(data[field], expected)
        self.assertEqual(data["calendar"]["month"], 12)
        self.assertEqual(data["calendar"]["year"], 2025)

    def test_checkout_across_midnight_uses_previous_day(self) -> None:
        app = self._make_app()
        base = "/api/v1/attendance"
        self.clock.current = self.clock.current.replace(hour=23, minute=50)
        asgi_request(app, "POST", base + "/check-in")
        self.clock.advance(minutes=30)
        code, result = asgi_request(app, "POST", base + "/check-out")
        self.assertEqual(code, 200)
        self.assertEqual(result["date"], "2026-10-09")
        self.assertEqual(result["today_minutes"], 30)
        _, data = asgi_request(app, "GET", base + "/dashboard")
        self.assertIsNone(data["status"]["active_session"])
        self.assertEqual(data["status"]["today_sessions"], [])
        self.assertEqual(data["calendar"]["days"][8]["total_office_minutes"], 30)

    def test_optional_api_key_auth(self) -> None:
        app = self._make_app(api_key="my-secret-key")

        code_unauth, _ = asgi_request(app, "POST", "/api/v1/attendance/check-in")
        self.assertEqual(code_unauth, 401)

        code_header, _ = asgi_request(
            app,
            "POST",
            "/api/v1/attendance/check-in",
            headers={"X-API-Key": "my-secret-key"},
        )
        self.assertEqual(code_header, 200)

        code_query, _ = asgi_request(
            app,
            "GET",
            "/api/v1/attendance/status?api_key=my-secret-key",
        )
        self.assertEqual(code_query, 200)


if __name__ == "__main__":
    unittest.main()
