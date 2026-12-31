"""An invented Google, with any number of calendars, in small pages."""

import json
import sys
import threading
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import agenda  # noqa: E402
import server  # noqa: E402


class Fake(BaseHTTPRequestHandler):
    calendars, events, broken, page = [], {}, set(), 100

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        result = {}
        if body["method"] == "tools/call":
            a = body["params"]["arguments"]
            if body["params"]["name"] == "google-calendar_list_calendars":
                key, items = "calendars", self.calendars
            else:
                key, items = "events", self.events.get(a["calendarId"], [])
            at = int(a.get("pageToken", 0))
            content = {key: items[at:at + self.page]}
            if at + self.page < len(items):
                content["nextPageToken"] = str(at + self.page)
            result = {"isError": True} if a.get("calendarId") in self.broken else {"structuredContent": content}
        out = json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}).encode()
        self.send_response(200)
        self.send_header("Mcp-Session-Id", "s")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *_):
        pass


def at(day, hour, title, **more):
    return {"summary": title, "start": {"dateTime": f"{day}T{hour}:00-05:00"},
            "end": {"dateTime": f"{day}T{hour}:30-05:00"}, **more}


class Agenda(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        agenda.GATEWAY = f"http://127.0.0.1:{self.server.server_port}/mcp"
        Fake.calendars, Fake.events, Fake.broken, Fake.page = [], {}, set(), 100
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def fill(self, n):
        Fake.calendars = [{"id": f"c{i}", "summary": f"Cal {i}"} for i in range(n)]
        Fake.events = {f"c{i}": [at("2027-01-02", "09", f"Event {i}")] for i in range(n)}

    def ask(self, **more):
        return agenda.agenda("2027-01-01", "2027-01-07", **more)

    def test_any_number_of_calendars(self):
        for n in (0, 1, 5, 37, 260):
            with self.subTest(n), unittest.mock.patch.object(agenda, "SHOWN", 1000):
                self.fill(n)
                text = self.ask()
                self.assertIn(f"{n} events, {n} of {n} calendars read", text)
                self.assertEqual(text.count("- 09:"), n)

    def test_pages_of_events(self):
        self.fill(2)
        Fake.page = 3
        Fake.events["c1"] = [at("2027-01-03", f"{h:02}", f"E{h}") for h in range(10)]
        self.assertIn("11 events", self.ask())

    def test_unread_calendar_is_named(self):
        self.fill(3)
        Fake.broken = {"c1"}
        text = self.ask()
        self.assertIn("2 of 3 calendars", text)
        self.assertIn("NOT READ, tell the owner: Cal 1", text)

    def test_same_event_twice_whole_days_and_order(self):
        self.fill(2)
        same = at("2027-01-05", "14", "Shared")
        trip = {"summary": "Trip", "start": {"date": "2027-01-04"}, "end": {"date": "2027-01-07"}}
        Fake.events = {"c0": [same, trip], "c1": [same, at("2027-01-06", "10", "Off", status="cancelled")]}
        text = self.ask()
        self.assertIn("2 events", text)
        self.assertIn("[Cal 0, Cal 1]", text)
        self.assertNotIn("Off", text)
        self.assertIn("all day until Wednesday 2027-01-06", text)
        self.assertLess(text.index("Trip"), text.index("Shared"))

    def test_too_many_events_and_no_answer(self):
        self.fill(200)
        self.assertIn("50 later events not shown", self.ask())
        agenda.GATEWAY = "http://127.0.0.1:9/mcp"
        for period in (("2027-01-01", "2027-01-02"), ("2027-01-02", "2027-01-01"), ("tomorrow", "2027-01-01")):
            with self.assertRaisesRegex(server.Refused, "^Failed"):
                agenda.agenda(*period)


if __name__ == "__main__":
    unittest.main()
