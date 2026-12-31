"""The films and series, with invented answers of Seerr, Sonarr and Radarr."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import media  # noqa: E402
from server import Refused  # noqa: E402


class Media(unittest.TestCase):
    def setUp(self):
        self.answers, self.sent = {}, []
        patch = mock.patch.object(media, "ask", self.ask)
        patch.start()
        self.addCleanup(patch.stop)

    def ask(self, service, path, body=None, **query):
        if body is not None:
            self.sent.append((path, body))
            return {"status": 2}
        return self.answers.get(path, [])

    def test_search_says_what_is_there(self):
        self.answers["/api/v1/search"] = {"results": [
            {"mediaType": "person", "name": "Someone", "id": 1},
            {"mediaType": "movie", "title": "Matrix", "originalTitle": "The Matrix", "releaseDate": "1999-03-31",
             "id": 603, "mediaInfo": {"status": 5}},
            {"mediaType": "tv", "name": "Show", "originalName": "Show", "firstAirDate": "", "id": 7,
             "mediaInfo": {"status": 3, "downloadStatus": [{"size": 100, "sizeLeft": 25}]}},
            {"mediaType": "movie", "title": "New", "id": 8}]}
        text = media.media_search("x")
        self.assertIn("Matrix (The Matrix), 1999, film, id movie-603: available in Plex", text)
        self.assertIn("Show, no date, series, id tv-7: requested, not there yet, downloading: 75%", text)
        self.assertIn("id movie-8: not requested", text)
        self.assertNotIn("Someone", text)

    def test_film(self):
        self.answers["/api/v1/movie/603"] = {"title": "Matrix"}
        self.assertRegex(media.media_request("movie-603"), "^Requested: Matrix. .*not known yet")
        self.assertEqual(self.sent, [("/api/v1/request", {"mediaType": "movie", "mediaId": 603})])

    def test_nothing_twice(self):
        for status in (2, 3, 4, 5):
            self.answers["/api/v1/movie/603"] = {"title": "Matrix", "mediaInfo": {"status": status}}
            self.assertIn("Nothing done", media.media_request("movie-603"))
        self.assertEqual(self.sent, [])

    def test_series_needs_its_seasons(self):
        self.answers["/api/v1/tv/7"] = {
            "name": "Show", "seasons": [{"seasonNumber": n} for n in range(5)],
            "mediaInfo": {"seasons": [{"seasonNumber": 1, "status": 5}],
                          "requests": [{"status": 1, "seasons": [{"seasonNumber": 2}]},
                                       {"status": 3, "seasons": [{"seasonNumber": 3}]}]}}
        with self.assertRaisesRegex(Refused, r"which seasons of Show. Possible: \[3, 4\]"):
            media.media_request("tv-7")
        self.assertIn("Nothing done", media.media_request("tv-7", [1, 2, 9]))
        self.assertEqual(self.sent, [])
        self.assertRegex(media.media_request("tv-7", [2, 3]), "^Requested: Show, season 3. ")
        self.assertEqual(self.sent[0][1]["seasons"], [3])

    def test_id_must_come_from_the_search(self):
        for wrong in ("603", "movie-", "movie-../1", "person-3", ""):
            with self.assertRaises(Refused):
                media.media_request(wrong)

    def test_calendar_in_the_local_day(self):
        show = {"title": "Show"}
        self.answers["/api/v3/calendar"] = [
            {"airDateUtc": "2027-01-02T02:00:00Z", "series": show, "seasonNumber": 1, "episodeNumber": 2, "hasFile": True},
            {"airDateUtc": "2027-01-03T02:00:00Z", "series": show, "seasonNumber": 1, "episodeNumber": 3}]
        text = media.media_calendar("2027-01-01", "2027-01-01", series="sho")
        self.assertIn("Friday 2027-01-01\n- Show S01E02, aired at 21:00: in Plex", text)
        self.assertNotIn("S01E03", text)
        self.assertIn("0 episodes", media.media_calendar("2027-01-01", "2027-01-01", series="other"))
        for wrong in (("2027-01-02", "2027-01-01"), ("2027-01-01", "2028-01-01"), ("x", "y")):
            with self.assertRaises(Refused):
                media.media_calendar(*wrong)


if __name__ == "__main__":
    unittest.main()
