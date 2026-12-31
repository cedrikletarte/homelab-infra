"""The owner's agenda: the events of all their calendars, in one call and a short text.

The list of calendars is asked from Google each time: one added or removed needs nothing here. Reads
through the gateway, which holds the access to Google.
"""

import json
import os
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from server import Refused, tool

NEEDS = ("GATEWAY_URL", "GATEWAY_KEY")
GATEWAY = os.environ.get("GATEWAY_URL", "")
KEY = os.environ.get("GATEWAY_KEY", "")
ZONE = os.environ.get("TZ", "America/Toronto")
KINDS = ["DEFAULT", "OUT_OF_OFFICE", "FOCUS_TIME", "FROM_GMAIL", "BIRTHDAY"]
AT_ONCE = 8  # calendars read at the same time
SHOWN = 150  # events, so that a long period does not fill the model's memory
PAGES = 40  # of 250: a safety net against an endless answer


class Gateway:
    def __init__(self):
        self.session = None
        self.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                 "clientInfo": {"name": "agenda", "version": "1"}})
        self.send("notifications/initialized", {})

    def send(self, method, params):
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": "2025-06-18", "Authorization": f"Bearer {KEY}"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if not method.startswith("notifications/"):
            body["id"] = 1
        request = urllib.request.Request(GATEWAY, json.dumps(body).encode(), headers)
        with urllib.request.urlopen(request, timeout=20) as response:
            self.session = self.session or response.headers.get("Mcp-Session-Id")
            text = response.read().decode()
        data = [line[5:].strip() for line in text.splitlines() if line.startswith("data:") and line[5:].strip()]
        return json.loads(data[-1] if data else text or "{}")

    def pages(self, name, key, arguments):
        """Every item, whatever the number of pages."""
        items, token = [], None
        for _ in range(PAGES):
            answer = self.send("tools/call", {"name": f"google-calendar_{name}", "arguments": {
                **arguments, "pageSize": 250, **({"pageToken": token} if token else {})}})
            result = answer.get("result")
            if not result or result.get("isError"):
                raise RuntimeError(f"{name} refused")
            content = result.get("structuredContent") or json.loads(result["content"][0]["text"])
            items += content.get(key, [])
            token = content.get("nextPageToken")
            if not token:
                return items
        raise RuntimeError(f"{name}: too many pages")


def moment(value):
    """(day, time or None for a whole day), in the owner's time zone."""
    if value.get("date"):
        return date.fromisoformat(value["date"][:10]), None
    when = datetime.fromisoformat(value["dateTime"])
    if when.tzinfo:
        when = when.astimezone(ZoneInfo(ZONE))
    return when.date(), when.strftime("%H:%M")


def line(event):
    start, begins = moment(event["start"])
    end, ends = moment(event.get("end") or event["start"])
    if begins is None:
        last = max(start, end - timedelta(days=1))  # Google gives the day after.
        when = "all day" + (f" until {last:%A %Y-%m-%d}" if last > start else "")
    else:
        when = f"{begins}-{ends}" + (f" on {end:%A %Y-%m-%d}" if end > start else "")
    place = " ".join((event.get("location") or "").split())[:100]
    return (start, begins or ""), when, " ".join((event.get("summary") or "(no title)").split())[:150], place


def agenda(first_day, last_day, search=""):
    try:
        first, last = date.fromisoformat(first_day), date.fromisoformat(last_day)
    except ValueError:
        raise Refused("Failed: the days are written YYYY-MM-DD.") from None
    if last < first:
        raise Refused("Failed: last_day is before first_day.")
    try:
        gateway = Gateway()
        calendars = gateway.pages("list_calendars", "calendars", {})
    except Exception:
        raise Refused("Failed: the calendars cannot be read right now. Say so, do not guess.") from None
    asked = {"startTime": f"{first}T00:00:00", "endTime": f"{last + timedelta(days=1)}T00:00:00",
             "timeZone": ZONE, "eventType": KINDS, **({"fullText": search} if search else {})}

    def read(calendar):
        try:
            return [line(event) for event in gateway.pages("list_events", "events", {**asked, "calendarId": calendar["id"]})
                    if event.get("status") != "cancelled"]
        except Exception:
            return None

    with ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(read, calendars))
    merged = {}  # The same event in two calendars is shown once.
    for calendar, events in zip(calendars, results):
        for event in events or []:
            merged.setdefault(event, []).append(calendar.get("summary") or "?")
    unread = [calendar.get("summary") or "?" for calendar, events in zip(calendars, results) if events is None]
    text, day = [f"{len(merged)} events, {len(calendars) - len(unread)} of {len(calendars)} calendars read."], None
    for event in sorted(merged)[:SHOWN]:
        (start, _), when, title, place = event
        if start != day:
            day = start
            text.append(f"{day:%A %Y-%m-%d}")
        text.append(f"- {when} {title}" + (f" @ {place}" if place else "") + f" [{', '.join(merged[event])}]")
    if len(merged) > SHOWN:
        text.append(f"{len(merged) - SHOWN} later events not shown: say so, and ask for a shorter period.")
    if unread:
        text.append("NOT READ, tell the owner: " + ", ".join(unread))
    return "\n".join(text)


DAY = {"type": "string", "description": "YYYY-MM-DD"}
TOOLS = [tool(
    agenda,
    "Read the user's agenda, from first_day to last_day included. One call covers every calendar. A week goes "
    "from Monday to Sunday. If a calendar was not read, tell the user which one.",
    {"first_day": DAY, "last_day": DAY,
     "search": {"type": "string", "description": "Only the events with these words"}},
    ["first_day", "last_day"])]
