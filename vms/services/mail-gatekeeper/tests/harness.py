"""Runs the real Mail Gatekeeper between a fake Gmail and a fake Hermes.

Tests see only what Gmail, Hermes, Prometheus and the PC see, plus the logs and the bytes of the
data folder, to check what must never be written there.
"""

import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from simulators.gmail import FakeGmail
from simulators.hermes import FakeHermes

ROOT = Path(__file__).resolve().parent.parent
MINUTE, HOUR, DAY = 60, 3600, 86400
RULES = "- Messages from school.example and its subdomains are `school`, except security and invoices.\n"
API_TOKEN = "api-token"
# As in the owner's private file: invented groups, and other names.
LABELS = {
    "base": {"security": {"color": "blue"}, "action": {"color": "red"}},
    "groups": {
        "school": {"name": "École", "definition": "About the school.", "color": "purple"},
        "club": {"name": "Club", "definition": "About the chess club."},
    },
}

# Every label Jarvis may use with that file; "Travail" is the owner's.
OURS = {"Sécurité", "Factures", "Rendez-vous", "Commandes", "Administratif", "Personnel", "Infolettres",
          "Promotions", "Notifications", "À traiter", "À vérifier", "École", "Club"}


def wait_for(condition, what, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if result := condition():
            return result
        time.sleep(0.01)
    raise AssertionError(f"Timed out waiting for {what}")


def reserve_port():
    """(port, reservation to close). Other tests run at the same time: a name in the kernel, freed
    with this process, keeps them from taking the port before the server opens it.
    """
    while True:
        # Below the ports the system hands out by itself.
        port = random.randrange(10000, 32000)
        reservation = socket.socket(socket.AF_UNIX)
        try:
            reservation.bind(f"\0mail-gatekeeper-test-port-{port}")
            with socket.socket() as probe:
                probe.bind(("", port))
            return port, reservation
        except OSError:
            reservation.close()


class GatekeeperTest(unittest.TestCase):
    """A mailbox, a Hermes and a running gatekeeper that has been asked once what waits."""

    ours = OURS
    started = True

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="mail-gatekeeper-test-"))
        self.addCleanup(shutil.rmtree, self.folder)
        for name in ("rules", "data", "run"):
            (self.folder / name).mkdir()
        self.offset = 0
        self.processes = {}
        self.write_rules(RULES)
        self.write_labels(LABELS)
        self._write_clock()
        self.gmail = FakeGmail(now=self.now)
        self.addCleanup(self.gmail.stop)
        self.mcp_port, self.metrics_port, self.api_port = (self._port() for _ in range(3))
        self.hermes = FakeHermes(f"http://127.0.0.1:{self.mcp_port}")
        self.addCleanup(self.stop)
        if self.started:
            self.start()

    def _port(self):
        port, reservation = reserve_port()
        self.addCleanup(reservation.close)
        return port

    def tearDown(self):
        """Whatever the scenario, the program only read, and changed its own labels."""
        names = dict(self.gmail.labels)
        for method, path, body in self.gmail.writes():
            if path.endswith("/batchModify"):
                self.assertEqual(set(body), {"ids", "addLabelIds", "removeLabelIds"})
                for label in body["addLabelIds"] + body["removeLabelIds"]:
                    self.assertTrue(self.is_ours(names[label]), names[label])
            elif method == "PATCH":
                self.assertTrue(self.is_ours(names[path.rpartition("/")[2]]), path)
                self.assertTrue(self.is_ours(body.get("name", "Club")), body)
            elif path.endswith("/labels"):
                self.assertEqual(method, "POST")
                self.assertTrue(self.is_ours(body["name"]), body)
            else:
                self.assertRegex(path, r"/messages/[^/]+/modify$")
                self.assertEqual(set(body), {"addLabelIds"})
                for label in body["addLabelIds"]:
                    self.assertTrue(self.is_ours(names[label]), names[label])

    def is_ours(self, name):
        """The labels under Jarvis/ are those of the first versions: `relabel` moves them."""
        return name in self.ours or name.startswith("Jarvis/")

    # Time.

    def now(self):
        return time.time() + self.offset

    def advance(self, seconds):
        self.offset += seconds
        self._write_clock()

    def _write_clock(self):
        temporary = self.folder / "clock.new"
        temporary.write_text(str(self.offset))
        temporary.replace(self.folder / "clock")

    # The processes.

    def start(self, first_run=True, **settings):
        self._spawn("serve", {
            "MAIL_GATEKEEPER_GMAIL_API_URL": self.gmail.url,
            "MAIL_GATEKEEPER_GMAIL_TOKEN_URL": f"{self.gmail.url}/token",
            "MAIL_GATEKEEPER_GMAIL_CLIENT_ID": self.gmail.client_id,
            "MAIL_GATEKEEPER_GMAIL_CLIENT_SECRET": self.gmail.client_secret,
            "MAIL_GATEKEEPER_GMAIL_REFRESH_TOKEN": self.gmail.refresh_token,
            "MAIL_GATEKEEPER_RULES_FILE": self.folder / "rules" / "mail-rules.md",
            "MAIL_GATEKEEPER_LABELS_FILE": self.folder / "rules" / "mail-labels.json",
            "MAIL_GATEKEEPER_DATA_DIR": self.folder / "data",
            "MAIL_GATEKEEPER_SUMMARY_FILE": self.folder / "run" / "summary.json",
            "MAIL_GATEKEEPER_MCP_PORT": self.mcp_port,
            "MAIL_GATEKEEPER_METRICS_PORT": self.metrics_port,
            "MAIL_GATEKEEPER_API_PORT": self.api_port,
            "MAIL_GATEKEEPER_API_TOKEN": API_TOKEN,
            "MAIL_GATEKEEPER_SORTING_TOKEN": self.hermes.tokens["sorting"],
            "MAIL_GATEKEEPER_SUMMARY_TOKEN": self.hermes.tokens["summary"],
            "MAIL_GATEKEEPER_CHATS_TOKEN": self.hermes.tokens["chats"],
            **settings,
        })
        wait_for(lambda: self._status(self.mcp_port, "/healthz") == 200, "the gatekeeper")
        if first_run:
            self.hermes.run("sorting")

    def _spawn(self, name, settings):
        environment = {
            "PATH": os.environ["PATH"],
            "PYTHONWARNINGS": "error",
            "MAIL_GATEKEEPER_CLOCK_OFFSET_FILE": str(self.folder / "clock"),
            "MAIL_GATEKEEPER_TICK": "0.01",
            **{key: str(value) for key, value in settings.items()},
        }
        with open(self.folder / f"{name}.log", "ab") as log:
            self.processes[name] = subprocess.Popen(
                [sys.executable, "-m", "mail_gatekeeper", name], cwd=ROOT, env=environment, stdout=log, stderr=log)

    def stop(self, *names, kill=False):
        for name in names or list(self.processes):
            process = self.processes.pop(name, None)
            if process:
                process.kill() if kill else process.terminate()
                process.wait(10)

    def restart(self, **settings):
        self.stop()
        self.start(**settings)

    def logs(self):
        return "".join(p.read_text() for p in self.folder.glob("*.log"))

    def write_rules(self, content):
        target = self.folder / "rules" / "mail-rules.md"
        if content is None:
            target.unlink()
        else:
            target.write_bytes(content if isinstance(content, bytes) else content.encode())

    def write_labels(self, content):
        text = content if isinstance(content, str) else json.dumps(content)
        (self.folder / "rules" / "mail-labels.json").write_text(text)

    # What happens in a mailbox.

    def pass_(self, times=1):
        """Five minutes later, Hermes runs its two jobs."""
        for _ in range(times):
            self.advance(5 * MINUTE)
            self.hermes.run("sorting")
            self.hermes.run("summary")

    def sort(self, *answer, **message):
        """Delivers a message that Hermes answers so, runs its jobs, returns the message."""
        subject = message.setdefault("subject", f"Subject {len(self.gmail.messages)}")
        self.hermes.answers[subject] = answer if len(answer) > 1 else answer[0]
        identifier = self.gmail.deliver(**message)
        self.pass_()
        return identifier

    def assertLabels(self, message, *names):
        self.assertEqual(self.gmail.our_labels(message), set(names))

    # Metrics and API.

    def metrics(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.metrics_port}/metrics", timeout=5) as answer:
            return answer.read().decode()

    def metric(self, name):
        """The value of a metric, its labels included in the name."""
        found = re.search(rf"^{re.escape(name)} (\S+)$", self.metrics(), re.MULTILINE)
        self.assertIsNotNone(found, f"No metric {name}")
        return float(found[1])

    def causes(self):
        found = re.findall(r'^mail_gatekeeper_sorting_stopped\{cause="(\w+)"\} 1$', self.metrics(), re.M)
        return set(found)

    def api(self, method, path, body=None, token=API_TOKEN):
        """(status, JSON) from the API of the Absence Summary."""
        return self.request(self.api_port, method, path, body,
                            {"Authorization": f"Bearer {token}"} if token else {})

    def request(self, port, method, path, body=None, headers=None):
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}", method=method, headers=headers or {},
            data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(request, timeout=5) as answer:
                return answer.status, json.loads(answer.read() or b"null")
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read() or b"null")

    def _status(self, port, path):
        for process in self.processes.values():
            if process.poll() is not None:
                raise AssertionError(f"A process stopped:\n{self.logs()}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as answer:
                return answer.status
        except OSError:
            return None
