"""Turns an email into text the model can read, within a size."""

import json
import re
from html.parser import HTMLParser

SKIPPED = {"script", "style", "head", "title", "template", "noscript"}
BLOCKS = {"p", "div", "br", "tr", "li", "table", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "hr"}


# A shorter plain text may only say "view this email in your browser".
STUB = 200


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pieces = []
        self.skipped = []

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.skipped.clear()  # Not every email closes its <head>.
        elif tag in SKIPPED:
            self.skipped.append(tag)
        elif tag in BLOCKS:
            self.pieces.append("\n")
        elif tag in ("td", "th"):
            self.pieces.append(" ")

    def handle_endtag(self, tag):
        if tag in self.skipped:
            del self.skipped[self.skipped.index(tag):]
        elif tag in BLOCKS:
            self.pieces.append("\n")

    def handle_data(self, data):
        if not self.skipped:
            self.pieces.append(data)


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self._inside = False

    def handle_starttag(self, tag, attrs):
        if address := dict(attrs).get("href" if tag in ("a", "area") else "action" if tag == "form" else None):
            self.links.append([address, ""])
            self._inside = True

    def handle_endtag(self, tag):
        if tag in ("a", "form"):
            self._inside = False

    def handle_data(self, data):
        if self._inside:
            self.links[-1][1] += data


def links_of(message):
    """(address, words) of every link of a message, in its plain text and in its HTML."""
    parser = _Links()
    parser.feed(message["html"])
    parser.close()
    written = re.findall(r"([^\n]*\n?[^\n]*?)\b(https?://\S+|www\.\S+)", message["text"], re.IGNORECASE)
    return [*((address, words) for address, words in parser.links), *((address, words) for words, address in written)]


def body_of(message):
    """The plain text of a message, taken from its HTML when it has no other, or only a stub."""
    text = _tidy(message["text"])
    if len(text) >= STUB or not message["html"]:
        return text
    parser = _Text()
    parser.feed(message["html"])
    parser.close()
    return max(text, _tidy("".join(parser.pieces)), key=len)


def _tidy(text):
    text = re.sub(r"[^\S\n]+", " ", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def quoted(value):
    return json.dumps(value, ensure_ascii=False)


def size(text):
    return len(text.encode(errors="replace"))


def cut(text, budget):
    """The start of a text, whose JSON form takes at most `budget` bytes."""
    text = text.encode(errors="replace").decode()  # Without lone surrogates.
    low, high = 0, min(len(text), max(budget, 0))
    while low < high:
        middle = (low + high + 1) // 2
        if size(quoted(text[:middle])) <= budget:
            low = middle
        else:
            high = middle - 1
    return text[:low]
