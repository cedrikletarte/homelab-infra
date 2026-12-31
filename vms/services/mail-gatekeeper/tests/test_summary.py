"""The Absence Summary, as the owner's computer gets it."""

import json

from tests.harness import DAY, HOUR, MINUTE, GatekeeperTest, wait_for

NOTHING = {"en": "Nothing requires your attention, sir.", "fr": "Rien ne requiert votre attention, monsieur."}
STOPPED = {"en": "Sir, the sorting of your email has stopped, so I may not know everything.",
           "fr": "Monsieur, le tri de vos courriels est arrêté, et je ne sais peut-être pas tout."}


class SummaryTest(GatekeeperTest):
    def summary(self):
        status, answer = self.api("GET", "/summary")
        self.assertEqual(status, 200)
        return answer

    def text(self):
        answer = self.summary()
        self.assertFalse(answer["nothing"])
        return {"en": answer["en"], "fr": answer["fr"]}

    def assertNothing(self):
        answer = self.summary()
        self.assertTrue(answer["nothing"])
        self.assertIsNone(answer["version"])
        self.assertEqual({"en": answer["en"], "fr": answer["fr"]}, NOTHING)

    def read(self, version=None):
        return self.api("POST", "/summary/read", {"version": version or self.summary()["version"]})[0]

    def told(self):
        """The emails given to Hermes for the last summary."""
        return json.dumps(self.hermes.summaries[-1], ensure_ascii=False)


class Content(SummaryTest):
    def test_the_important_messages_in_order(self):
        for subject, *answer in [
            ("S-APPOINTMENT", "appointment", False), ("S-PERSONAL", "personal", False),
            ("S-INVOICE", "invoice", False), ("S-SECURITY", "security", False),
            ("S-ACTION", "admin", True), ("S-PROMO", "promotion", False), ("S-ORDER", "order", False),
        ]:
            self.hermes.answers[subject] = tuple(answer)
            self.gmail.deliver(subject=subject, text=f"Text of {subject}")
        self.pass_(2)
        told = self.told()
        places = [told.index(s) for s in ("S-ACTION", "S-SECURITY", "S-PERSONAL", "S-APPOINTMENT")]
        self.assertEqual(places, sorted(places))
        for silent in ("S-INVOICE", "S-PROMO", "S-ORDER"):
            self.assertNotIn(silent, told)
        self.assertIn("Text of S-ACTION", told)
        self.assertEqual(self.text(), self.hermes.summary)
        self.assertEqual(len(self.hermes.summaries), 1)

    def test_messages_to_check_are_only_counted(self):
        self.sort("personal", False)
        self.sort("uncertain", False, subject="S-DOUBT")
        self.assertNotIn("S-DOUBT", self.told())
        self.assertEqual(self.text(), {
            "en": "You have mail, sir. 1 message remains to be checked.",
            "fr": "Vous avez du courrier, monsieur. 1 message reste à vérifier.",
        })
        self.sort("uncertain", False)
        self.assertIn("2 messages remain to be checked.", self.text()["en"])
        self.assertIn("2 messages restent à vérifier.", self.text()["fr"])

    def test_the_labels_in_the_mailbox_decide(self):
        wrong = self.sort("personal", False, subject="S-WRONG")
        promoted = self.sort("promotion", False, subject="S-PROMOTED")
        self.gmail.unlabel(wrong, "Personnel")
        self.gmail.unlabel(promoted, "Promotions")
        self.gmail.label(promoted, "Personnel")
        self.sort("security", False, subject="S-NEW")
        self.assertNotIn("S-WRONG", self.told())
        self.assertIn("S-PROMOTED", self.told())
        self.assertIn("S-NEW", self.told())

    def test_a_deleted_message_is_not_mentioned(self):
        for subject in ("S-TRASHED", "S-GONE"):
            message = self.sort("personal", False, subject=subject)
            self.gmail.messages[message]["labelIds"].append("TRASH")
        del self.gmail.messages[message]
        self.sort("personal", False, subject="S-NEW")
        self.assertNotIn("S-TRASHED", self.told())
        self.assertNotIn("S-GONE", self.told())

    def test_nothing_to_say(self):
        self.assertNothing()
        self.sort("promotion", False)
        self.assertNothing()
        self.assertEqual(self.hermes.summaries, [])

    def test_seven_days_at_most(self):
        self.sort("personal", False, subject="S-OLD")
        self.advance(6 * DAY)
        self.sort("personal", False, subject="S-MIDDLE")
        self.advance(2 * DAY)
        self.sort("personal", False, subject="S-NEW")
        self.assertNotIn("S-OLD", self.told())
        self.assertIn("S-MIDDLE", self.told())

    def many(self, count, **message):
        for n in range(count):
            self.hermes.answers[f"Many {n}"] = ("personal", False)
            self.gmail.deliver(subject=f"Many {n} " + "é" * 400, **message)
        self.pass_(count // 5 + 1)

    def test_many_emails_fit_in_one_result(self):
        self.many(40, text="à" * 9000)
        self.assertEqual(len(self.hermes.summaries[-1]), 40)
        self.assertLess(len(self.told()), 40000)
        self.assertGreater(len(self.told().encode()), 35000)

    def test_too_many_emails_are_all_counted(self):
        self.many(90)
        self.assertEqual(self.text()["en"], "Sir, you have received 90 personal messages.")


class Writing(SummaryTest):
    def test_only_when_something_is_missing(self):
        self.sort("personal", False)
        self.pass_()
        self.sort("promotion", False)
        self.assertEqual(len(self.hermes.summaries), 1)
        self.sort("personal", False)
        self.assertEqual(len(self.hermes.summaries), 2)

    def test_a_forbidden_or_failed_answer_gives_the_counts(self):
        for n, action in enumerate([True, False, False]):
            self.hermes.answers[f"First {n}"] = ("personal", action)
            self.gmail.deliver(subject=f"First {n}")
        self.hermes.answers["Doubt"] = ("uncertain", False)
        self.gmail.deliver(subject="Doubt")
        expected = {
            "en": "Sir, you have received 1 message that requires an action and 2 personal messages. "
                  "1 message remains to be checked.",
            "fr": "Monsieur, vous avez reçu 1 message à traiter et 2 messages personnels. "
                  "1 message reste à vérifier.",
        }
        fine = "Bien, monsieur."
        self.hermes.summary = {"en": "One. Two. Three. Four. Five.", "fr": fine}  # And the count: six.
        self.pass_()
        self.assertIn("At most four sentences.", self.hermes.replies[-2])
        self.assertEqual(self.text(), expected)
        for bad in [
            "See https://example.com now.", "See www.example.com now.", "Go to example.ca, sir.",
            "Write to a@b.example, sir.", "Call 514-555-0199, sir.", "Call (514) 555 0199, sir.",
            "The code is 4821, sir.", "The code is 482 913, sir.", "The code is 4 8 2 1, sir.",
            "The code is G-48X91Q, sir.", "The code is ABCD-EFGH, sir.",
            "The code is four eight two one, sir.", "The code is QWERTZ, sir.", "", "   ",
            "Go to example dot com, sir.", "Écrivez à zoé arobase exemple, monsieur.",
            'He says "one." "Two." "Three." "Four." "Five."',
        ]:
            for language in ("en", "fr"):
                with self.subTest(bad=bad, language=language):
                    self.hermes.summary = {"en": fine, "fr": fine, language: bad}
                    self.rewrite()
                    self.assertEqual(self.text(), expected)
        for broken in ({"en": "Only."}, {"en": fine, "fr": 3}, {}):
            with self.subTest(broken=broken):
                self.hermes.summary = broken
                self.rewrite()
                self.assertEqual(self.text(), expected)
        self.assertEqual(self.causes(), set())
        self.pass_()  # Refused twice: Hermes is not asked again before the next important message.
        written = len(self.hermes.summaries)
        self.pass_(3)
        self.assertEqual(len(self.hermes.summaries), written)
        self.assertNotIn("example.com", self.logs())

    def test_a_text_corrected_after_a_refusal_is_accepted(self):
        good = self.hermes.summary
        self.hermes.summary = {"en": "The code is 4821, sir.", "fr": "Bien, monsieur."}

        def correct(told):
            if "emails" in told and self.hermes.replies[-1:] and "once more" in self.hermes.replies[-1]:
                self.hermes.summary = good
        self.hermes.before_answer = correct
        self.sort("personal", False)
        self.assertEqual(self.text(), good)

    def rewrite(self):
        """A restart loses the memory-only file, and the summary is written again."""
        self.stop()
        for path in (self.folder / "run").iterdir():
            path.unlink()
        self.start()
        self.pass_()

    def test_ordinary_sentences_are_accepted(self):
        for text in [
            "Sir, Mr. Roy confirms Tuesday at 2:30 p.m. for the visit. Dr. Lee writes too.",
            "One. Two! Three? Four. Five.",
            "Le dentiste vous attend mardi à 14 h 30, monsieur ; M. Roy, à 9h15.",
        ]:
            with self.subTest(text=text):
                self.hermes.summary = {"en": text, "fr": text}
                self.sort("personal", False)
                self.assertEqual(self.text()["en"], text)

    def silent(self):
        """An important message sorted, then a Hermes that writes nothing."""
        self.hermes.summary = None
        self.sort("personal", False)
        self.assertNotReady()

    def assertNotReady(self):
        self.assertEqual(self.api("GET", "/summary"), (503, {"error": "not_ready"}))

    COUNTED = "Sir, you have received 1 personal message."

    def test_the_counts_serve_until_hermes_writes(self):
        good = self.hermes.summary
        self.silent()
        self.advance(14 * MINUTE)
        self.assertNotReady()
        self.advance(2 * MINUTE)
        wait_for(lambda: self.api("GET", "/summary")[0] == 200, "the fixed sentence")
        self.assertEqual(self.text()["en"], self.COUNTED)
        self.hermes.summary = good
        self.pass_()
        self.assertEqual(self.text(), good)

    def test_what_was_read_is_not_written_again(self):
        self.silent()
        self.advance(16 * MINUTE)
        wait_for(lambda: self.api("GET", "/summary")[0] == 200, "the fixed sentence")
        self.assertEqual(self.read(), 200)
        woken = self.hermes.woken["summary"]
        self.pass_()
        self.assertEqual(self.hermes.woken["summary"], woken)
        self.assertNothing()

    def test_the_counts_do_not_interrupt_hermes(self):
        good = self.hermes.summary
        self.silent()

        def slow(_):
            self.advance(16 * MINUTE)
            wait_for(lambda: self.api("GET", "/summary")[0] == 200, "the fixed sentence")
        self.hermes.summary, self.hermes.before_answer = good, slow
        self.hermes.run("summary")
        self.assertEqual(self.text(), good)

    def test_hermes_is_asked_three_times_at_most(self):
        self.silent()
        self.pass_(6)
        self.assertEqual(self.hermes.woken["summary"], 3)
        self.sort("personal", False)
        self.assertEqual(self.hermes.woken["summary"], 4)

    def test_a_backlog_is_sorted_first_for_half_an_hour(self):
        self.hermes.answers["Many"] = ("personal", False)
        for n in range(60):
            self.gmail.deliver(subject=f"Many {n}")
        self.pass_(5)
        self.assertEqual(self.hermes.summaries, [])
        self.assertNotReady()
        self.pass_(3)
        self.assertEqual(len(self.hermes.summaries[0]), 35)

    def test_only_the_current_reference(self):
        self.silent()
        self.assertEqual(self.hermes.waiting("summary"), {"waiting": 1})
        for reference in ("", None, "0000"):
            text, refused = self.hermes.call("summary", "submit_summary",
                                             {"reference": reference, "en": "Fine.", "fr": "Bien."})
            self.assertTrue(refused)
        self.assertNotReady()

    def test_it_is_written_again_after_a_restart(self):
        self.sort("personal", False)
        self.rewrite()
        self.assertEqual(self.text(), self.hermes.summary)
        self.assertEqual(self.read(), 200)
        self.rewrite()
        self.assertNothing()


class Reading(SummaryTest):
    def test_once_read_it_is_gone(self):
        self.sort("personal", False)
        self.assertEqual(self.read(), 200)
        self.assertNothing()
        self.assertEqual(list((self.folder / "run").iterdir()), [])
        self.pass_()
        self.assertNothing()
        self.sort("personal", False, subject="S-NEXT")
        self.assertIn("S-NEXT", self.told())
        self.assertNotIn("Subject 0", self.told())

    def test_a_message_that_arrived_meanwhile_is_in_the_next_one(self):
        self.sort("personal", False, subject="S-FIRST")
        version = self.summary()["version"]
        self.sort("personal", False, subject="S-SECOND")
        self.assertNotEqual(self.summary()["version"], version)
        self.assertEqual(self.read(version), 200)
        self.pass_()
        self.assertFalse(self.summary()["nothing"])
        self.assertIn("S-SECOND", self.told())
        self.assertNotIn("S-FIRST", self.told())

    def test_what_remains_is_not_nothing(self):
        self.sort("personal", False, subject="S-FIRST")
        version = self.summary()["version"]
        self.sort("personal", False, subject="S-SECOND")
        self.gmail.failing = 503  # The next one cannot be written.
        self.assertEqual(self.read(version), 200)
        self.assertEqual(self.api("GET", "/summary"), (503, {"error": "not_ready"}))
        self.gmail.failing = None
        self.pass_()
        self.assertFalse(self.summary()["nothing"])

    def test_reading_while_the_next_one_is_written(self):
        self.sort("personal", False, subject="S-FIRST")
        version = self.summary()["version"]
        statuses = []

        def read(told):
            if "emails" in told and not statuses:
                statuses.append(self.read(version))
        self.hermes.before_answer = read
        self.sort("personal", False, subject="S-SECOND")
        self.pass_()
        self.assertEqual(statuses, [200])
        self.assertNotIn("S-FIRST", self.told())
        self.assertFalse(self.summary()["nothing"])

    def test_an_unknown_version_marks_nothing(self):
        self.sort("personal", False)
        version = self.summary()["version"]
        for unknown in ("other-1", version + "0", "", "x", None, 3, {}):
            with self.subTest(unknown=unknown):
                status, _ = self.api("POST", "/summary/read", {"version": unknown})
                self.assertEqual(status, 409)
        self.assertEqual(self.api("POST", "/summary/read")[0], 409)
        self.assertEqual(self.summary()["version"], version)

    def test_it_disappears_after_seven_days(self):
        self.sort("personal", False)
        self.gmail.failing = 503
        self.advance(7 * DAY - HOUR)
        self.pass_()
        self.assertFalse(self.summary()["nothing"])
        self.advance(HOUR)
        self.assertTrue(self.summary()["nothing"])
        self.assertEqual(list((self.folder / "run").iterdir()), [])


class Stopped(SummaryTest):
    def test_it_starts_by_saying_that_the_sorting_stopped(self):
        self.sort("personal", False)
        self.gmail.failing = 503
        self.pass_()
        self.assertEqual(self.text(), self.hermes.summary)
        self.advance(HOUR)
        self.assertEqual(self.text(), {k: f"{STOPPED[k]} {self.hermes.summary[k]}" for k in STOPPED})
        self.assertEqual(self.read(), 200)
        answer = self.summary()
        self.assertTrue(answer["nothing"])
        self.assertEqual(answer["en"], f"{STOPPED['en']} {NOTHING['en']}")
        self.gmail.failing = None
        self.pass_()
        self.assertNothing()


class Access(SummaryTest):
    def test_only_with_the_token(self):
        self.sort("personal", False)
        version = self.summary()["version"]
        for token in (None, "", "wrong", "api-token2", "é"):
            for method, path, body in [("GET", "/summary", None), ("GET", "/else", None),
                                       ("POST", "/summary/read", {"version": version})]:
                with self.subTest(token=token, path=path):
                    status, answer = self.api(method, path, body, token=token and token.encode().decode("latin-1"))
                    self.assertEqual((status, answer), (401, {"error": "unauthorized"}))
        self.assertEqual(self.summary()["version"], version)

    def test_only_two_actions(self):
        for method, path in [("GET", "/metrics"), ("GET", "/"), ("DELETE", "/summary"),
                             ("POST", "/summary"), ("GET", "/summary/read")]:
            with self.subTest(method=method, path=path):
                self.assertEqual(self.api(method, path)[0], 404)

    def test_the_summary_stays_in_its_file(self):
        self.hermes.summary = {"en": "ENGLISHMARK, sir.", "fr": "FRENCHMARK, monsieur."}
        self.sort("personal", False)
        self.summary()
        self.assertEqual([p.name for p in (self.folder / "run").iterdir()], ["summary.json"])
        data = b"".join(p.read_bytes() for p in (self.folder / "data").iterdir())
        for mark in ("ENGLISHMARK", "FRENCHMARK"):
            self.assertNotIn(mark.encode(), data)
            self.assertNotIn(mark, self.logs())
            self.assertNotIn(mark, self.metrics())
