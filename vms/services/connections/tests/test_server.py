"""The tool server: every file of tools/ is found, and a failure says nothing of what was read."""

import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import server  # noqa: E402


class Server(unittest.TestCase):
    def load(self, **variables):
        with mock.patch.dict(os.environ, variables), contextlib.redirect_stdout(io.StringIO()) as out:
            return server.load(TOOLS), out.getvalue()

    def test_every_file_is_a_connection(self):
        names = [n for p in TOOLS.glob("*.py") if p.stem != "server" for n in __import__(p.stem).NEEDS]
        tools, _ = self.load(**dict.fromkeys(names, "x"))
        self.assertLessEqual({"agenda", "media_search", "media_request", "media_calendar"}, set(tools))
        for name, item in tools.items():
            schema = item["described"]["inputSchema"]
            self.assertLessEqual(set(schema["required"]), set(schema["properties"]), name)
        self.assertFalse(tools["media_request"]["described"]["annotations"]["readOnlyHint"])

    def test_left_out_without_its_access(self):
        tools, said = self.load()
        self.assertEqual(tools, {})
        self.assertIn("agenda: left out", said)

    def test_calls(self):
        def works(a):
            return a

        def breaks():
            raise ValueError("private text")

        tools = {t["described"]["name"]: t for t in (
            server.tool(works, "", {"a": {"type": "string"}}, ["a"]), server.tool(breaks, ""))}
        with contextlib.redirect_stderr(io.StringIO()) as log:
            results = [server.call(tools, *c) for c in (
                ("works", {"a": "ok"}), ("works", {}), ("works", {"a": "ok", "b": 1}), ("breaks", {}), ("other", {}))]
        self.assertEqual([r["isError"] for r in results], [False, True, True, True, True])
        self.assertNotIn("private", log.getvalue() + str(results))


if __name__ == "__main__":
    unittest.main()
