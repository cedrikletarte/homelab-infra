"""What the owner's chats see of the mailbox, and what they never see."""

import json
import time

from tests.harness import DAY, GatekeeperTest


class ChatsTest(GatekeeperTest):
    def search(self, **filters):
        text, refused = self.hermes.call("chats", "search_emails", filters)
        self.assertFalse(refused, text)
        return json.loads(text)["emails"]

    def found(self, **filters):
        return [email["id"] for email in self.search(**filters)]

    def read(self, message):
        text, refused = self.hermes.call("chats", "read_email", {"id": message})
        return None if refused else json.loads(text)

    def old(self, **message):
        """A message from before Jarvis, without a label."""
        return self.gmail.deliver(**{"received": self.now() - 30 * DAY, "history": False, **message})

    def assertHidden(self, message, *marks):
        self.assertIn(message, self.found(after="2000-01-01"))
        [shown] = [e for e in self.search(after="2000-01-01") if e["id"] == message]
        for seen in (shown, self.read(message)):
            self.assertEqual(set(seen), {"id", "from", "received", "hidden"})
            for mark in marks:
                self.assertNotIn(mark, json.dumps(seen, ensure_ascii=False))


class Search(ChatsTest):
    def test_by_words_sender_label_and_day(self):
        day = lambda n: time.strftime("%Y-%m-%d", time.localtime(self.now() - n * DAY))
        a = self.old(subject="Souper chez Zoé", sender="Zoé <zoe@example.com>", received=self.now() - 30 * DAY)
        b = self.old(subject="Garage", text="Votre auto est prête.", received=self.now() - 20 * DAY)
        self.gmail.label(b, "Personnel")
        self.assertEqual(self.found(words="souper zoé"), [a])
        self.assertEqual(self.found(words="souper auto"), [])
        self.assertEqual(self.found(sender="zoe@example.com"), [a])
        self.assertEqual(self.found(label="Personnel"), [b])
        self.assertEqual(self.found(label="Commandes"), [])
        self.assertEqual(self.found(after=day(20)), [b])
        self.assertEqual(self.found(before=day(30)), [a])
        self.assertEqual(self.found(after=day(20), before=day(20)), [b])
        self.assertEqual(self.found(after=day(40)), [b, a])

    def test_ten_results_at_most_and_the_last_ones(self):
        messages = [self.old(received=self.now() - (30 - n) * DAY) for n in range(12)]
        self.assertEqual(self.found(words="Hello"), messages[:1:-1])

    def test_what_is_shown(self):
        message = self.sort("personal", False, subject="Garage", text="Votre auto est prête.")
        [shown] = self.search(words="garage")
        self.assertEqual(set(shown), {"id", "from", "received", "subject", "labels"})
        self.assertEqual(shown["labels"], ["Personnel"])
        self.assertEqual(self.read(message)["text"], "Votre auto est prête.")

    def test_never_spam_trash_nor_drafts(self):
        messages = [self.old(labels=[label]) for label in ("SPAM", "TRASH", "DRAFT")]
        self.assertEqual(self.found(words="Hello"), [])
        for message in [*messages, "absent", "", "../labels", None, 3]:
            self.assertIsNone(self.read(message))

    def test_no_operator_goes_through(self):
        self.old(labels=["SPAM"], subject="S-SPAM")
        for words in ('in:spam', '" in:spam "', "{in:anywhere}", "-in:trash OR in:spam", "is:unread"):
            self.search(words=words)
            self.search(sender=words)
        queries = [r for r in self.gmail.requests if r[1].endswith("/messages")]
        self.assertTrue(queries)

    def test_refused_filters(self):
        for filters in ({}, {"words": ""}, {"words": '"'}, {"after": "yesterday"}, {"label": "Travail"},
                        {"query": "in:spam"}, {"words": ["a"]}):
            with self.subTest(filters=filters):
                self.assertTrue(self.hermes.call("chats", "search_emails", filters)[1])

    def test_nothing_changes_in_the_mailbox(self):
        self.read(self.old())
        self.search(words="Hello")
        self.assertEqual(self.gmail.writes(), [])


class Hidden(ChatsTest):
    def test_security_and_to_check(self):
        self.assertHidden(self.sort("security", False, subject="S-ALERT", text="T-ALERT"), "S-ALERT", "T-ALERT")
        self.assertHidden(self.sort("uncertain", False, subject="S-DOUBT"), "S-DOUBT")

    def test_not_sorted_yet(self):
        message = self.gmail.deliver(subject="S-NEW")
        self.assertHidden(message, "S-NEW")
        self.pass_()
        self.assertEqual(self.read(message)["subject"], "S-NEW")

    def test_the_owner_removed_the_label(self):
        message = self.sort("order", False)
        self.gmail.unlabel(message, "Commandes")
        self.assertIn("text", self.read(message))

    def test_an_old_message_and_a_sent_one_are_shown(self):
        self.assertIn("text", self.read(self.old()))
        self.assertIn("text", self.read(self.gmail.deliver(labels=["SENT"])))

    def test_login_codes(self):
        for subject, text in [
            ("Your code", "482913"), ("482913 is your verification code", "Hello."),
            ("Sign-in", "Your code is 482 913."), ("Connexion", "Votre code : 4821"),
            ("Code", "G-48X91Q"), ("Code à usage unique", "Entrez 4 8 2 9 1 3 pour continuer."),
            ("Votre NIP temporaire", "Le voici : 90210"), ("Google", "Your code: ABC-4D2-XYZ"),
            ("Votre mot de passe temporaire", "XK42PL9"),
        ]:
            with self.subTest(subject=subject):
                self.assertHidden(self.old(subject=subject, text=text), text)

    def test_a_code_only_in_the_html(self):
        message = self.old(subject="Hello", text="Read this in your browser. " * 10,
                           html="<p>Your verification code</p><b>482913</b>")
        self.assertHidden(message, "482913")

    def test_links_that_open_an_account(self):
        for link in ("https://example.com/reset?token=abc", "https://example.com/password/kJ38dhq2LmPq93xZ",
                     "https://example.com/magic/9f8e7d6c5b4a3210"):
            with self.subTest(link=link):
                self.assertHidden(self.old(text=f"Click here: {link}"), link)
                self.assertHidden(self.old(text=None, html=f'<a href="{link}">Click here</a>'), link)
        opaque = "https://t.example.com/c/kJ38dhq2LmPq93xZ"
        self.assertHidden(self.old(text=None, html=f'<a href="{opaque}">Reset my password</a>'))
        self.assertHidden(self.old(text=f"Pour réinitialiser votre mot de passe :\n{opaque}"), opaque)

    def test_ordinary_messages_are_shown(self):
        for text in (
            "Le souper est vendredi 9 janvier 2027 à 18 h.", "The amount due is 1,250.00 dollars.",
            "Votre colis arrive demain. Suivi : https://example.com/suivi",
            "Votre facture est de 4210 $.", "Rendez-vous au 1200 rue Principale.",
        ):
            with self.subTest(text=text):
                self.assertIn("text", self.read(self.old(text=text)))
