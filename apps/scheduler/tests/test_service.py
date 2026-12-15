import json
import os
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from analyzer import analyze, week_overlap
from server import BoundedHTTPServer, Handler, MAX_HTTP_CONNECTIONS, ProgressReporter, SOLVE_SLOT
from solver import generate


SCENARIO = (Path(os.environ["SCHEDULER_TEST_SCENARIO"]) if "SCHEDULER_TEST_SCENARIO" in os.environ else
            Path(__file__).resolve().parents[3] / "docs/architecture/scheduler-synthetic-scenario-2026-09-29.json")


class SchedulerServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = json.loads(SCENARIO.read_text(encoding="utf-8"))
        cls.http_server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.worker = threading.Thread(target=cls.http_server.serve_forever, daemon=True)
        cls.worker.start()
        cls.base_url = f"http://127.0.0.1:{cls.http_server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.http_server.shutdown()
        cls.http_server.server_close()
        cls.worker.join()

    def request(self, path, body=None, headers=None):
        request = Request(self.base_url + path, data=body, headers=headers or {})
        try:
            response = urlopen(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response)

    def post(self, path, snapshot, headers=None):
        return self.request(path, json.dumps(snapshot).encode(), headers)

    def test_health_and_unknown_route(self):
        self.assertEqual(self.request("/health"), (200, {
            "status": "ok", "engine": "ortools-cp-sat", "schema_version": 1,
        }))
        self.assertEqual(self.request("/unknown"), (404, {"error": "NOT_FOUND"}))

    def test_server_limits_idle_connections_and_recovers(self):
        server = BoundedHTTPServer(("127.0.0.1", 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        connections = []
        try:
            for _ in range(MAX_HTTP_CONNECTIONS):
                connections.append(socket.create_connection(server.server_address, timeout=2))
            deadline = time.monotonic() + 3
            while server._connection_slots._value and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(server._connection_slots._value, 0)
            excess = socket.create_connection(server.server_address, timeout=2)
            excess.settimeout(2)
            self.assertEqual(excess.recv(1), b"")
            excess.close()
            connections.pop().close()
            while not server._connection_slots._value and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertGreater(server._connection_slots._value, 0)
        finally:
            for connection in connections:
                connection.close()
            server.shutdown()
            server.server_close()
            worker.join()

    def test_analyze_reports_expected_conflicts(self):
        status, result = self.post("/v1/analyze", self.snapshot)
        self.assertEqual(status, 200)
        actual = {(finding["code"], finding["severity"]) for finding in result["findings"]}
        for expected in self.snapshot["expected_findings"]:
            self.assertIn((expected["code"], expected["severity"]), actual)

    def test_compile_preserves_supported_and_review_only_wishes(self):
        status, result = self.post("/v1/compile-preferences", self.snapshot)
        self.assertEqual(status, 200)
        self.assertTrue(result["proposals"])
        codes = {finding["code"] for finding in result["findings"]}
        self.assertIn("PROFILE_TEXT_CONTRADICTION", codes)
        self.assertIn("UNSUPPORTED_ROOM_CAPABILITY", codes)

    def test_unsupported_calendar_scopes_and_missing_period_are_not_broadened(self):
        for text in (
            "Могу в первый понедельник месяца на первой паре.",
            "Могу по понедельникам через неделю на первой паре.",
            "Могу в среду на девятой паре.",
        ):
            with self.subTest(text=text):
                snapshot = dict(self.snapshot)
                snapshot["teacher_wishes"] = [{"key": "test", "teacher": "t1", "text": text}]
                status, result = self.post("/v1/compile-preferences", snapshot)
                self.assertEqual(status, 200)
                self.assertEqual(result["proposals"], [])
                self.assertIn("UNSUPPORTED_PREFERENCE", {finding["code"] for finding in result["findings"]})

    def test_week_parity_overlap(self):
        self.assertTrue(week_overlap("both", "even"))
        self.assertTrue(week_overlap("odd", "both"))
        self.assertTrue(week_overlap("even", "even"))
        self.assertFalse(week_overlap("even", "odd"))

    def test_solve_returns_a_valid_complete_proposal(self):
        status, result = self.post("/v1/solve", self.snapshot, {"X-Solve-Seconds": "20"})
        self.assertEqual(status, 200)
        self.assertIn(result["status"], ("optimal", "feasible"))
        self.assertEqual(len(result["placements"]), 4)
        self.assertFalse([finding for finding in analyze(self.snapshot, result["placements"])
                          if finding["severity"] == "error"])

    def test_invalid_requests_are_rejected(self):
        self.assertEqual(self.request("/v1/analyze", b"{"), (422, {"error": "INVALID_SNAPSHOT"}))
        self.assertEqual(self.post("/v1/analyze", {"schema_version": 2}),
                         (422, {"error": "UNSUPPORTED_SNAPSHOT_SCHEMA"}))
        self.assertEqual(self.post("/v1/solve", self.snapshot, {"X-Solve-Seconds": "0"}),
                         (422, {"error": "INVALID_SNAPSHOT"}))
        self.assertEqual(self.request("/v1/analyze", b""), (413, {"error": "INVALID_BODY_SIZE"}))

    def test_busy_solver_rejects_parallel_request(self):
        self.assertTrue(SOLVE_SLOT.acquire(blocking=False))
        try:
            self.assertEqual(self.post("/v1/solve", self.snapshot), (429, {"error": "SOLVER_BUSY"}))
        finally:
            SOLVE_SLOT.release()

    def test_cancelled_lease_stops_generation(self):
        cancel_event = threading.Event()
        cancel_event.set()
        result = generate(self.snapshot, cancel_event=cancel_event)
        self.assertEqual(result["reason"], "GENERATION_LEASE_LOST")
        self.assertEqual(result["placements"], [])

    def test_missing_progress_lease_signals_cancellation(self):
        received = []

        class CallbackHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append((self.path, self.headers.get("X-Schedule-Generation-Progress-Token")))
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(404)
                self.end_headers()

            def log_message(self, _format, *_args):
                return

        callback = ThreadingHTTPServer(("127.0.0.1", 0), CallbackHandler)
        worker = threading.Thread(target=callback.serve_forever, daemon=True)
        worker.start()
        cancel_event = threading.Event()
        reporter = ProgressReporter(f"http://127.0.0.1:{callback.server_port}", "run-id", "test-token", cancel_event)
        try:
            self.assertTrue(cancel_event.wait(3))
            self.assertEqual(received, [("/run-id/progress", "test-token")])
        finally:
            reporter.close()
            callback.shutdown()
            callback.server_close()
            worker.join()


if __name__ == "__main__":
    unittest.main()
