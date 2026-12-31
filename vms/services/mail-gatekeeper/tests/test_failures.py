"""When Gmail, the model, the database or the rules fail, messages wait and the metrics say why."""

import sqlite3

from simulators.hermes import Refused
from tests.harness import DAY, HOUR, RULES, GatekeeperTest


class NoAnswer(GatekeeperTest):
    def test_messages_wait_for_a_model_that_is_down(self):
        self.hermes.model_down = True
        message = self.gmail.deliver()
        self.pass_()
        self.assertEqual(self.causes(), set())  # The run has only just started.
        self.pass_(3)
        self.assertLabels(message)
        self.assertEqual(self.causes(), {"no_answer"})
        self.assertEqual(self.metric("mail_gatekeeper_pending_messages"), 1)
        self.hermes.model_down = False
        self.pass_()
        self.assertLabels(message, "Notifications")
        self.assertEqual(self.causes(), set())
        self.assertEqual(self.metric("mail_gatekeeper_pending_messages"), 0)

    def test_a_message_alone_without_an_answer_says_nothing_about_itself(self):
        message = self.sort(None)
        self.pass_(5)
        self.assertLabels(message)
        self.assertEqual(self.causes(), {"no_answer"})

    def test_it_is_left_to_the_owner_after_three_runs(self):
        bad = self.sort(None, subject="Bad")
        for _ in range(3):
            self.sort("none", False, "school")
            self.assertLabels(bad)
        self.sort("none", False, "school")
        self.assertLabels(bad, "À vérifier")
        self.assertEqual(self.causes(), set())
        self.assertEqual(self.metric("mail_gatekeeper_pending_messages"), 0)

    def test_several_bad_messages_do_not_block_the_others(self):
        self.hermes.answers["Bad"] = None
        bad = [self.gmail.deliver(subject=f"Bad {n}") for n in range(3)]
        self.pass_()
        for message in [self.sort("none", False, "school") for _ in range(14)]:
            self.assertLabels(message, "École")
        for message in bad:
            self.assertLabels(message, "À vérifier")

    def test_a_message_gmail_cannot_give_does_not_block_the_others(self):
        bad = self.gmail.deliver()
        self.gmail.broken.add(bad)
        good = self.gmail.deliver()
        self.pass_()
        self.assertLabels(good, "Notifications")
        self.assertEqual(self.causes(), set())
        self.gmail.broken.clear()
        self.pass_()
        self.assertLabels(bad, "Notifications")

    def test_a_sender_that_is_not_text_is_sorted_once(self):
        message = self.sort("personal", False, sender="=?raw-unicode-escape?Q?=5Cud800?= <a@example.com>")
        self.assertEqual(self.causes(), set())
        self.assertEqual(self.metric("mail_gatekeeper_pending_messages"), 0)
        self.assertLabels(message, "Personnel")


class UnusableAnswers(GatekeeperTest):
    NAME = "mail_gatekeeper_unusable_answers"

    def test_they_are_counted_in_a_row(self):
        for n in range(1, 4):
            self.sort("not JSON")
            self.assertEqual(self.metric(self.NAME), n)
        self.restart()
        self.assertEqual(self.metric(self.NAME), 3)
        self.sort("uncertain", False)
        self.assertEqual(self.metric(self.NAME), 0)


class GmailDown(GatekeeperTest):
    def test_a_refused_access_and_an_unreachable_gmail_are_two_causes(self):
        self.gmail.denied = True
        message = self.gmail.deliver()
        self.pass_()
        self.assertEqual(self.causes(), {"gmail_denied"})
        self.gmail.denied = False
        self.gmail.failing = 503
        self.pass_()
        self.assertEqual(self.causes(), {"gmail_unreachable"})
        self.gmail.failing = None
        self.gmail.stop()
        self.pass_()
        self.assertEqual(self.causes(), {"gmail_unreachable"})
        self.assertEqual(self.hermes.woken["sorting"], 0)
        self.gmail.start()
        self.pass_()
        self.assertEqual(self.causes(), set())
        self.assertLabels(message, "Notifications")

    def test_a_wrong_secret_is_a_refused_access(self):
        self.restart(MAIL_GATEKEEPER_GMAIL_CLIENT_SECRET="invented")
        self.assertEqual(self.causes(), {"gmail_denied"})

    def test_renews_an_expired_token(self):
        self.gmail.expired_tokens = 1
        self.assertLabels(self.sort("order", False), "Commandes")

    def test_lost_in_the_middle_of_a_pass(self):
        first, second = self.gmail.deliver(), self.gmail.deliver()

        def fail(_):
            if self.gmail.our_labels(first):
                self.gmail.failing = 503
        self.hermes.before_answer = fail
        self.pass_()
        self.assertEqual(self.causes(), {"gmail_unreachable"})
        self.hermes.before_answer = self.gmail.failing = None
        self.pass_()
        self.assertLabels(first, "Notifications")
        self.assertLabels(second, "Notifications")
        self.assertEqual(self.causes(), set())


class Interrupted(GatekeeperTest):
    def interrupt(self, kill):
        messages = [self.gmail.deliver(subject=f"Part {n}") for n in range(3)]

        def stop(told):
            if told["email"]["subject"] == "Part 1":
                self.stop(kill=kill)
                self.start(first_run=False)
        self.hermes.before_answer = stop
        self.pass_()
        self.hermes.before_answer = None
        self.assertLabels(messages[0], "Notifications")
        self.assertLabels(messages[1])
        self.pass_()
        for message in messages:
            self.assertLabels(message, "Notifications")
        added = [path for _, path, _ in self.gmail.writes() if path.endswith("/modify")]
        self.assertEqual(len(added), 3)

    def test_a_kill_loses_and_repeats_nothing(self):
        self.interrupt(kill=True)

    def test_a_stop_loses_and_repeats_nothing(self):
        self.interrupt(kill=False)


class Recovery(GatekeeperTest):
    def lose_database(self):
        self.stop()
        for path in (self.folder / "data").glob("jarvis.db*"):
            path.unlink()

    def test_a_lost_database_reads_the_last_7_days_again(self):
        sorted_ = self.sort("none", False, "school")
        self.lose_database()
        self.gmail.deliver(subject="Too old", received=self.now() - 8 * DAY)
        old = self.gmail.messages and max(self.gmail.messages)
        recent = self.gmail.deliver(subject="Recent", received=self.now() - 6 * DAY)
        calls = len(self.hermes.sorts)
        self.start()
        self.pass_()
        self.assertLabels(sorted_, "École")
        self.assertLabels(old)
        self.assertLabels(recent, "Notifications")
        self.assertEqual(len(self.hermes.sorts), calls + 1)

    def test_a_damaged_database_is_a_lost_one(self):
        self.sort("none", False, "school")
        self.stop()
        (self.folder / "data" / "jarvis.db").write_bytes(b"garbage" * 1000)
        recent = self.gmail.deliver()
        self.start()
        self.pass_()
        self.assertLabels(recent, "Notifications")

    def test_a_locked_database_is_an_internal_error(self):
        lock = sqlite3.connect(self.folder / "data" / "jarvis.db", isolation_level=None)
        self.addCleanup(lock.close)
        lock.execute("BEGIN EXCLUSIVE")
        self.gmail.deliver()
        self.pass_()
        self.assertEqual(self.causes(), {"internal_error"})
        lock.execute("ROLLBACK")
        self.pass_()
        self.assertEqual(self.causes(), set())

    def test_a_forgotten_history_reads_the_last_7_days_again(self):
        self.gmail.deliver(subject="Too old", received=self.now() - 8 * DAY, history=False)
        missed = self.gmail.deliver(received=self.now() - DAY, history=False)
        self.gmail.forget_history()
        self.pass_()
        self.assertLabels(missed, "Notifications")
        self.assertEqual(len(self.hermes.sorts), 1)
        self.assertLabels(self.sort("none", False, "school"), "École")

    def test_a_restart_keeps_the_place(self):
        self.stop()
        message = self.gmail.deliver()
        self.start()
        self.assertLabels(message, "Notifications")


class Rules(GatekeeperTest):
    def prompt(self):
        return self.hermes.sorts[-1]["owner_rules"]

    def test_the_last_valid_version_serves(self):
        self.sort("none", False, "school")
        self.assertEqual(self.metric("mail_gatekeeper_rules_readable"), 1)
        for bad in ("", " \n\n", b"\xff\xfe\x00", "x" * 100_000, "$ANSIBLE_VAULT;1.1;AES256\n6162"):
            with self.subTest(bad=bad[:20]):
                self.write_rules(bad)
                self.assertLabels(self.sort("none", False, "school"), "École")
                self.assertIn(RULES.strip(), self.prompt())
                self.assertEqual(self.metric("mail_gatekeeper_rules_readable"), 0)
                self.assertEqual(self.causes(), set())
        self.write_rules(None)
        self.restart()
        self.sort("none", False, "school")
        self.assertIn(RULES.strip(), self.prompt())
        self.assertEqual(self.metric("mail_gatekeeper_rules_readable"), 0)
        self.write_rules("- Nouvelle règle.")
        self.sort("none", False, "school")
        self.assertIn("Nouvelle règle.", self.prompt())
        self.assertEqual(self.metric("mail_gatekeeper_rules_readable"), 1)


class NoRules(GatekeeperTest):
    started = False

    def test_nothing_is_sorted_before_a_first_valid_version(self):
        self.write_rules("")
        self.start()
        message = self.gmail.deliver()
        self.pass_()
        self.assertLabels(message)
        self.assertEqual(self.hermes.woken["sorting"], 0)
        self.assertEqual(self.causes(), {"no_rules"})
        self.write_rules(RULES)
        self.pass_()
        self.assertLabels(message, "Notifications")


class Metrics(GatekeeperTest):
    PROGRESS = "mail_gatekeeper_last_progress_timestamp_seconds"
    CALL = "mail_gatekeeper_last_call_timestamp_seconds"

    def assertAt(self, name, when):
        self.assertAlmostEqual(self.metric(name), when, delta=10)

    def test_an_empty_mailbox_is_progress(self):
        self.advance(HOUR)
        self.pass_()
        self.assertAt(self.PROGRESS, self.now())
        self.assertAt(self.CALL, self.now())

    def test_the_times_survive_a_restart(self):
        self.gmail.failing = 503
        done = self.now()
        self.advance(2 * HOUR)
        self.hermes.run("sorting")
        called = self.now()
        self.advance(HOUR)
        self.restart(first_run=False)
        self.assertAt(self.PROGRESS, done)
        self.assertAt(self.CALL, called)

    def test_a_refused_token_is_not_a_call(self):
        called = self.now()
        self.advance(HOUR)
        self.assertRaises(Refused, self.hermes.waiting, "sorting", "wrong")
        self.assertAt(self.CALL, called)

    def test_a_long_backlog_that_empties_is_progress(self):
        for _ in range(12):
            self.gmail.deliver()
        self.pass_()
        self.assertEqual(self.metric("mail_gatekeeper_pending_messages"), 7)
        self.assertAt(self.PROGRESS, self.now())

    def test_nothing_else_is_served_there(self):
        self.assertEqual(self.request(self.metrics_port, "GET", "/summary")[0], 404)


class NeverStarted(GatekeeperTest):
    started = False

    def test_before_the_first_call_the_start_counts(self):
        started = self.now()
        self.start(first_run=False)
        self.advance(HOUR)
        self.restart(first_run=False)
        for name in (Metrics.PROGRESS, Metrics.CALL):
            self.assertAlmostEqual(self.metric(name), started, delta=10)
