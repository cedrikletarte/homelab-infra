"""The command that reorganizes the whole mailbox once, seen from the mailbox."""

import json
import os
import subprocess
import sys

from tests.harness import ROOT, GatekeeperTest


class Relabel(GatekeeperTest):
    started = False

    def relabel(self, action, plan=None):
        """(exit status, the JSON lines printed, the error)."""
        done = subprocess.run(
            [sys.executable, "-m", "mail_gatekeeper", "relabel", action], cwd=ROOT, capture_output=True, text=True,
            input=plan if isinstance(plan, str) else json.dumps(plan), timeout=30, env={
                "PATH": os.environ["PATH"], "PYTHONWARNINGS": "error",
                "MAIL_GATEKEEPER_GMAIL_API_URL": self.gmail.url, "MAIL_GATEKEEPER_GMAIL_TOKEN_URL": f"{self.gmail.url}/token",
                "MAIL_GATEKEEPER_GMAIL_CLIENT_ID": self.gmail.client_id,
                "MAIL_GATEKEEPER_GMAIL_CLIENT_SECRET": self.gmail.client_secret,
                "MAIL_GATEKEEPER_GMAIL_REFRESH_TOKEN": self.gmail.refresh_token,
                "MAIL_GATEKEEPER_LABELS_FILE": str(self.folder / "rules" / "mail-labels.json"),
            })
        return done.returncode, [json.loads(line) for line in done.stdout.splitlines()], done.stderr

    def change(self, plan):
        status, steps, error = self.relabel("change", plan)
        self.assertEqual(status, 0, error)
        return steps

    def test_state_lists_every_label_and_its_messages(self):
        self.gmail.page_size = 2
        messages = [self.gmail.deliver(labels=["INBOX"]) for _ in range(5)]
        for message in messages:
            self.gmail.label(message, "Travail")
        self.gmail.label(messages[0], "École")
        status, [state], _ = self.relabel("state")
        self.assertEqual(status, 0)
        self.assertEqual(set(state), {"Travail", "École"})
        self.assertEqual(set(state["Travail"]["ids"]), set(messages))
        self.assertEqual(state["École"], {"color": None, "ids": [messages[0]]})
        self.assertEqual(self.gmail.writes(), [])

    def test_changes_labels_and_nothing_else(self):
        first, second = self.gmail.deliver(), self.gmail.deliver(labels=["STARRED"])
        self.gmail.label(first, "Travail", "Jarvis/Factures")
        self.change({
            "rename": {"Jarvis/Factures": "Factures"},
            "color": {"Factures": "blue", "Club": "red"},
            "messages": [{"add": ["Club", "École"], "ids": [first, second]}],
        })
        self.assertEqual(self.gmail.labels_of(first),
                         {"INBOX", "UNREAD", "Travail", "Factures", "Club", "École"})
        self.assertEqual(self.gmail.labels_of(second), {"STARRED", "Club", "École"})
        self.assertEqual(self.gmail.color_of("Factures"), "#4a86e8")
        self.assertEqual(self.gmail.color_of("Club"), "#fb4c2f")

    def test_the_same_plan_can_run_again(self):
        message = self.gmail.deliver()
        self.gmail.label(message, "Jarvis/Factures")
        plan = {"rename": {"Jarvis/Factures": "Factures"}, "color": {"Factures": "blue"},
                "messages": [{"add": ["Club"], "ids": [message]}]}
        self.change(plan)
        before = self.gmail.labels_of(message)
        self.change(plan)
        self.assertEqual(self.gmail.labels_of(message), before)

    def test_the_reverse_plan_goes_back(self):
        message = self.gmail.deliver()
        self.gmail.label(message, "Travail", "Jarvis/Factures")
        before = self.gmail.labels_of(message)
        self.change({"rename": {"Jarvis/Factures": "Factures"},
                     "messages": [{"add": ["Club"], "ids": [message]}]})
        self.change({"rename": {"Factures": "Jarvis/Factures"},
                     "messages": [{"remove": ["Club"], "ids": [message]}]})
        self.assertEqual(self.gmail.labels_of(message), before)

    def test_many_messages_go_by_thousands(self):
        messages = [self.gmail.deliver() for _ in range(2500)]
        steps = self.change({"messages": [{"add": ["Club"], "ids": messages}]})
        self.assertEqual([s["count"] for s in steps if s["done"] == "messages"], [1000, 1000, 500])
        self.assertTrue(all(self.gmail.our_labels(m) == {"Club"} for m in messages))

    def test_a_refused_plan_changes_nothing(self):
        message = self.gmail.deliver()
        self.gmail.label(message, "Travail", "Jarvis/A", "Jarvis/B")
        good = {"add": ["Club"], "ids": [message]}
        for plan in (
            [], {"delete": [message]}, {"rename": {"Travail": "Club"}}, {"rename": {"Jarvis/A": "Inconnu"}},
            {"rename": {"Jarvis/A": "Travail"}}, {"rename": {"Jarvis/A": "Jarvis/"}}, {"rename": {"Jarvis/A": 3}},
            {"rename": {"Jarvis/A": "Jarvis/B"}}, {"rename": {"Jarvis/A": "Club", "Jarvis/B": "Club"}},
            {"color": {"Travail": "blue"}}, {"color": {"Jarvis/A": "#123456"}},
            {"messages": [good, {"add": ["TRASH"], "ids": [message]}]},
            {"messages": [good, {"remove": ["INBOX"], "ids": [message]}]},
            {"messages": [good, {"remove": ["Travail"], "ids": [message]}]},
            {"messages": [good, {"ids": [message]}]}, {"messages": [{"add": ["Club"]}]},
        ):
            with self.subTest(plan=plan):
                status, steps, error = self.relabel("change", plan)
                self.assertNotEqual(status, 0)
                self.assertIn("Refused", error)
                self.assertEqual(steps, [])
        self.assertEqual(self.gmail.writes(), [])

    def test_stops_cleanly_when_gmail_does_not_answer(self):
        self.gmail.failing = 503
        status, _, error = self.relabel("change", {"messages": [{"add": ["Club"], "ids": ["m0001"]}]})
        self.assertNotEqual(status, 0)
        self.assertIn("Stopped: GmailUnreachable", error)
