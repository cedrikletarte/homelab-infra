"""A fake Hermes: runs the two jobs over MCP with the answers the test chose, and records what it was told.

It says nothing about how well the model sorts, only about what the gatekeeper does with an answer.
Like the real one, it asks for the tools once, when it connects.
"""

import json
import urllib.error
import urllib.request


class Refused(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class FakeHermes:
    tokens = {"sorting": "sorting-token", "summary": "summary-token", "chats": "chats-token"}

    def __init__(self, url):
        self.url = url
        # What to answer to a message to sort: the first key found in the email wins. A value is
        # (nature, action required, *groups), or raw text for an invalid answer, or None to stop there.
        self.answers = {}
        self.default = ("notification", False)
        self.summary = {"en": "You have mail, sir.", "fr": "Vous avez du courrier, monsieur."}
        self.model_down = False
        self.before_answer = None  # Called with the email, before the answer.
        self.sorts = []  # The emails received to sort: {"reference", "email", "owner_rules"}.
        self.summaries = []  # The lists of emails received to summarize.
        self.replies = []  # What each opinion or summary got back.
        self.woken = {"sorting": 0, "summary": 0}
        self._tools = {}

    # The jobs.

    def run(self, job):
        """What a job does: the script first, then the model if something waits. False when not woken."""
        try:
            if not self.waiting(job)["waiting"]:
                return False
        except (OSError, Refused):
            return False  # The script never wakes the model when it fails.
        self.woken[job] += 1
        if job not in self._tools:
            self._tools[job] = {t["name"]: t for t in self.message(job, "tools/list")["tools"]}
        if not self.model_down:
            self._sort() if job == "sorting" else self._summarize()
        return True

    def _sort(self):
        for _ in range(50):
            text, refused = self.call("sorting", "next_email")
            told = None if refused else json.loads(text)
            if refused or told.get("done"):
                return
            self.sorts.append(told)
            for _ in range(2):
                if self.before_answer:
                    self.before_answer(told)
                answer = self.answer_for(told["email"])
                if answer is None:
                    return
                text, refused = self.call("sorting", "classify", {"reference": told["reference"], **answer})
                self.replies.append(text)
                if "once more" not in text:
                    break
            if "Call next_email" not in text:
                return

    def _summarize(self):
        text, refused = self.call("summary", "read_important_emails")
        told = None if refused else json.loads(text)
        if refused or told.get("done"):
            return
        self.summaries.append(told["emails"])
        for _ in range(2):
            if self.before_answer:
                self.before_answer(told)
            if self.summary is None:
                return
            text, _ = self.call("summary", "submit_summary", {"reference": told["reference"], **self.summary})
            self.replies.append(text)
            if "once more" not in text:
                return

    def answer_for(self, email):
        text = json.dumps(email, ensure_ascii=False)
        answer = next((a for key, a in self.answers.items() if key in text), self.default)
        if isinstance(answer, tuple):
            return {"nature": answer[0], "groups": list(answer[2:]), "action_required": answer[1]}
        if answer is None:
            return None
        try:
            answer = json.loads(answer)
        except ValueError:
            answer = {"nature": answer}
        return answer if isinstance(answer, dict) else {}

    def described(self, job, name):
        return self._tools[job][name]

    # What goes over the network.

    def waiting(self, use, token=None):
        return self.http("GET", f"/{use}/waiting", token=token or self.tokens[use])[1]

    def call(self, use, name, arguments=None):
        """(text, whether it is an error)."""
        result = self.message(use, "tools/call", {"name": name, "arguments": arguments or {}})
        return result["content"][0]["text"], result["isError"]

    def message(self, use, method, parameters=None):
        return self.http("POST", f"/{use}/mcp", {
            "jsonrpc": "2.0", "id": 1, "method": method, "params": parameters or {}}, self.tokens[use])[1]["result"]

    def http(self, method, path, body=None, token=None):
        request = urllib.request.Request(
            self.url + path, method=method, data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {token}"} if token else {})
        try:
            with urllib.request.urlopen(request, timeout=30) as answer:
                return answer.status, json.loads(answer.read() or b"null")
        except urllib.error.HTTPError as error:
            with error:
                raise Refused(error.code) from None
