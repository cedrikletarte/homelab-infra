"""Films and series: what is there, what is coming, and requests.

Search and requests go through Seerr, which knows what Plex has and what is downloading. The episodes
come from Sonarr, and the release dates of films from Radarr. Nothing here deletes or changes a quality.
"""

import json
import os
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from server import Refused, tool

NEEDS = ("SEERR_URL", "SEERR_KEY", "SONARR_URL", "SONARR_KEY", "RADARR_URL", "RADARR_KEY")
ZONE = ZoneInfo(os.environ.get("TZ", "America/Toronto"))
FOUND = 6
SHOWN = 60
AVAILABLE, REQUESTED = (4, 5), (2, 3)
STATES = {2: "requested, waiting for approval", 3: "requested, not there yet", 4: "partly available in Plex",
          5: "available in Plex", 6: "blocked", 7: "deleted, can be requested again"}


def ask(service, path, body=None, **query):
    # quote, not quote_plus: Seerr refuses a + in a search.
    address = os.environ[f"{service}_URL"] + path + ("?" + urlencode(query, quote_via=quote) if query else "")
    request = urllib.request.Request(address, json.dumps(body).encode() if body is not None else None, {
        "X-Api-Key": os.environ[f"{service}_KEY"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise Refused(f"Failed: {service.capitalize()} refused ({error.code}). Say so, do not guess.") from None
    except (OSError, ValueError):
        raise Refused(f"Failed: {service.capitalize()} does not answer. Say so, do not guess.") from None


def state(info):
    info = info or {}
    text = STATES.get(info.get("status"), "not requested")
    total = sum(d.get("size") or 0 for d in info.get("downloadStatus") or [])
    left = sum(d.get("sizeLeft") or 0 for d in info.get("downloadStatus") or [])
    return text + (f", downloading: {100 * (total - left) // total}%" if total else "")


def media_search(title):
    found = [item for item in ask("SEERR", "/api/v1/search", query=title, language="fr").get("results", [])
             if item.get("mediaType") in ("movie", "tv")][:FOUND]
    if not found:
        return "Nothing found with this title."
    lines = []
    for item in found:
        film = item["mediaType"] == "movie"
        name, original = item.get("title" if film else "name"), item.get("originalTitle" if film else "originalName")
        year = (item.get("releaseDate" if film else "firstAirDate") or "")[:4] or "no date"
        lines.append(f"- {name}" + (f" ({original})" if original and original != name else "")
                     + f", {year}, {'film' if film else 'series'}, id {item['mediaType']}-{item['id']}: "
                     + state(item.get("mediaInfo")))
    return "\n".join(lines)


def reference(value):
    kind, _, number = str(value).partition("-")
    if kind not in ("movie", "tv") or not number.isdigit():
        raise Refused("Failed: give the id of media_search, such as movie-603.")
    return kind, int(number)


def media_request(id, seasons=None):
    kind, number = reference(id)
    details = ask("SEERR", f"/api/v1/{kind}/{number}", language="fr")
    info = details.get("mediaInfo") or {}
    if kind == "movie":
        name, asked = details.get("title"), {}
        if info.get("status") in AVAILABLE + REQUESTED:
            return f"Nothing done, {name} is already {state(info)}."
    else:
        name = details.get("name")
        exist = sorted(s["seasonNumber"] for s in details.get("seasons", []) if s.get("seasonNumber"))
        known = {s["seasonNumber"] for s in info.get("seasons") or [] if s.get("status") in AVAILABLE + REQUESTED}
        known |= {s["seasonNumber"] for r in info.get("requests") or [] if r.get("status") in (1, 2)
                  for s in r.get("seasons") or []}
        left = [s for s in exist if s not in known]
        if not left:
            return f"Nothing done, every season of {name} is already there or requested."
        if not seasons:
            raise Refused(f"Nothing done yet: ask the user which seasons of {name}. Possible: {left}.")
        wanted = sorted(set(seasons) & set(left))
        if not wanted:
            return f"Nothing done, these seasons are already there or do not exist. Possible: {left}."
        name, asked = f"{name}, season {', '.join(map(str, wanted))}", {"seasons": wanted}
    made = ask("SEERR", "/api/v1/request", {"mediaType": kind, "mediaId": number, **asked})
    return f"Requested: {name}. " + ("It waits for approval in Seerr." if made.get("status") == 1
                                     else "Whether a download was found is not known yet.")


def days(first_day, last_day):
    try:
        first, last = date.fromisoformat(first_day), date.fromisoformat(last_day)
    except ValueError:
        raise Refused("Failed: the days are written YYYY-MM-DD.") from None
    if not 0 <= (last - first).days <= 92:
        raise Refused("Failed: give a period of three months at most, the first day first.")
    return first, last


def local(moment):
    return datetime.fromisoformat(moment).astimezone(ZONE)


def media_calendar(first_day, last_day, series=""):
    first, last = days(first_day, last_day)
    # One day more on each side: their days are in UTC, the user's are not.
    period = {"start": f"{first - timedelta(days=1)}", "end": f"{last + timedelta(days=2)}"}
    found = []
    for episode in ask("SONARR", "/api/v3/calendar", includeSeries="true", **period):
        when, name = local(episode["airDateUtc"]), episode["series"]["title"]
        if first <= when.date() <= last and series.casefold() in name.casefold():
            there = "in Plex" if episode.get("hasFile") else "not there yet"
            found.append((when.date(), when.strftime("%H:%M"), f"{name} S{episode['seasonNumber']:02}E"
                          f"{episode['episodeNumber']:02}, aired at {when:%H:%M}: {there}"))
    for film in [] if series else ask("RADARR", "/api/v3/calendar", **period):
        for key, name in (("inCinemas", "in cinemas"), ("digitalRelease", "digital release"),
                          ("physicalRelease", "on disc")):
            if film.get(key) and first <= local(film[key]).date() <= last:
                there = ", in Plex" if film.get("hasFile") else ""
                found.append((local(film[key]).date(), "", f"{film['title']}, film, {name}{there}"))
    lines, day = [f"{len(found)} episodes and films, now {datetime.now(ZONE):%A %Y-%m-%d %H:%M}."], None
    for when, _, text in sorted(found)[:SHOWN]:
        if when != day:
            day = when
            lines.append(f"{day:%A %Y-%m-%d}")
        lines.append(f"- {text}")
    if len(found) > SHOWN:
        lines.append(f"{len(found) - SHOWN} more not shown: say so, and ask for a shorter period.")
    return "\n".join(lines)


DAY = {"type": "string", "description": "YYYY-MM-DD"}
TOOLS = [
    tool(media_search, "Find a film or a series by its title: whether it is in Plex, requested or downloading. "
         "Gives the id for media_request.", {"title": {"type": "string"}}, ["title"]),
    tool(media_request, "Request a film, or seasons of a series, to be downloaded. Only when the user asks for it "
         "in this conversation. Call media_search first; if several titles fit, ask the user which one.",
         {"id": {"type": "string", "description": "From media_search, such as movie-603"},
          "seasons": {"type": "array", "items": {"type": "integer"}, "description": "For a series"}},
         ["id"], read_only=False),
    tool(media_calendar, "Episodes and films that came out or will, from first_day to last_day included, and "
         "whether each episode is already in Plex.",
         {"first_day": DAY, "last_day": DAY,
          "series": {"type": "string", "description": "Only this series, part of its original title"}},
         ["first_day", "last_day"]),
]
