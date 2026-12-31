"""The owner's command that gives access to the mailbox."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from simulators.gmail import FakeGmail
from tests.harness import ROOT


class Authorize(unittest.TestCase):
    def setUp(self):
        self.gmail = FakeGmail()
        self.addCleanup(self.gmail.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        client = Path(folder.name) / "client.json"
        client.write_text(json.dumps({"installed": {
            "client_id": self.gmail.client_id, "client_secret": self.gmail.client_secret}}))
        self.process = subprocess.Popen(
            [sys.executable, "-m", "mail_gatekeeper", "authorize", str(client)], cwd=ROOT, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env={"PATH": os.environ["PATH"], "BROWSER": "true",
                 "MAIL_GATEKEEPER_GMAIL_TOKEN_URL": f"{self.gmail.url}/token"})
        self.addCleanup(self.process.communicate)
        self.addCleanup(self.process.kill)
        address = next(line for line in self.process.stderr if line.startswith("https://"))
        self.query = {key: values[0] for key, values in parse_qs(urlsplit(address).query).items()}

    def come_back(self, query):
        with urllib.request.urlopen(f"{self.query['redirect_uri']}/?{query}", timeout=5):
            pass

    def test_prints_the_refresh_token(self):
        self.assertEqual(self.query["scope"], "https://www.googleapis.com/auth/gmail.modify")
        with self.assertRaises(urllib.error.HTTPError) as refused:
            self.come_back("code=stolen&state=other")
        refused.exception.close()
        self.come_back(f"code=a-code&state={self.query['state']}")
        output, _ = self.process.communicate(timeout=10)
        self.assertEqual((self.process.returncode, output), (0, "refresh-token\n"))

    def test_a_refusal_is_said(self):
        self.come_back(f"error=access_denied&state={self.query['state']}")
        _, errors = self.process.communicate(timeout=10)
        self.assertEqual(self.process.returncode, 1)
        self.assertIn("refused", errors)
