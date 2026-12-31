"""What the gatekeeper remembers, in SQLite: identifiers, senders, labels and dates.

Never a text nor a subject. Losing this file loses nothing: see Sorter._collect.
"""

import sqlite3
import threading
import uuid

from .log import log

KEPT = 30 * 86400

SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (name TEXT PRIMARY KEY, value) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS pending (
    position INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    failures INTEGER NOT NULL DEFAULT 0,   -- passes where it failed while others succeeded
    last_failed REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS messages (
    position INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    conversation TEXT NOT NULL,
    sender TEXT NOT NULL,
    labels TEXT NOT NULL,                  -- identifiers, separated by spaces
    received REAL NOT NULL,
    sorted REAL NOT NULL
);
"""


class Store:
    def __init__(self, path):
        self._lock = threading.RLock()
        try:
            self._open(path)
        except sqlite3.OperationalError:
            raise  # Locked or not writable: the file itself may be fine.
        except sqlite3.DatabaseError:
            log("database_damaged")
            for name in (path, path.with_name(path.name + "-journal")):
                name.unlink(missing_ok=True)
            self._open(path)

    def _open(self, path):
        self._db = sqlite3.connect(path, timeout=1, check_same_thread=False)
        try:
            self._db.execute("PRAGMA secure_delete = ON")
            if self._db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise sqlite3.DatabaseError
            self._db.executescript(SCHEMA)
        except sqlite3.Error:
            self._db.close()
            raise

    # Facts.

    def fact(self, name, default=None):
        with self._lock:
            row = self._db.execute("SELECT value FROM facts WHERE name = ?", (name,)).fetchone()
        return row[0] if row else default

    def remember(self, name, value):
        with self._lock, self._db:
            self._remember(name, value)

    def _remember(self, name, value):
        self._db.execute("INSERT OR REPLACE INTO facts VALUES (?, ?)", (name, value))

    def identity(self):
        """Tells this database from the one it replaces, if that one was lost."""
        with self._lock:
            if not self.fact("identity"):
                self.remember("identity", uuid.uuid4().hex[:8])
            return self.fact("identity")

    def count(self, name):
        """Adds one to a fact. Returns the total."""
        with self._lock:
            self.remember(name, self.fact(name, 0) + 1)
            return self.fact(name)

    # Messages to sort.

    def collect(self, point, identifiers):
        """The new messages and the new point, together: a stop between them loses nothing."""
        with self._lock, self._db:
            self._db.executemany(
                "INSERT OR IGNORE INTO pending (id) SELECT ?1 WHERE NOT EXISTS "
                "(SELECT 1 FROM messages WHERE id = ?1)", [(i,) for i in identifiers])
            self._remember("point", point)

    def pending(self):
        """Those that never failed first, so that bad ones cannot block the others."""
        with self._lock:
            return [row[0] for row in
                    self._db.execute("SELECT id FROM pending ORDER BY last_failed, position")]

    def pending_count(self):
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM pending").fetchone()[0]

    def postpone(self, identifier, now):
        with self._lock, self._db:
            self._db.execute("UPDATE pending SET last_failed = ? WHERE id = ?", (now, identifier))

    def failed(self, identifier):
        """Counts a pass where it failed while others succeeded. Returns how many."""
        with self._lock, self._db:
            self._db.execute("UPDATE pending SET failures = failures + 1 WHERE id = ?", (identifier,))
            return self._db.execute(
                "SELECT failures FROM pending WHERE id = ?", (identifier,)).fetchone()[0]

    def drop(self, identifier):
        with self._lock, self._db:
            self._db.execute("DELETE FROM pending WHERE id = ?", (identifier,))

    # Sorted messages.

    def sorted(self, message, labels, now):
        with self._lock, self._db:
            self._db.execute("DELETE FROM pending WHERE id = ?", (message["id"],))
            self._db.execute(
                "INSERT OR IGNORE INTO messages (id, conversation, sender, labels, received, sorted) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (message["id"], message["conversation"], message["sender"], " ".join(labels),
                 message["received"], now))

    def sorted_after(self, position, received):
        """(position, identifier, labels) of the messages sorted after a position."""
        with self._lock:
            rows = self._db.execute(
                "SELECT position, id, labels FROM messages WHERE position > ? AND received >= ? "
                "ORDER BY position", (position, received)).fetchall()
        return [(position, identifier, labels.split()) for position, identifier, labels in rows]

    def is_sorted(self, identifier):
        with self._lock:
            return self._db.execute("SELECT 1 FROM messages WHERE id = ?", (identifier,)).fetchone() is not None

    def last_position(self):
        with self._lock:
            return self._db.execute("SELECT COALESCE(MAX(position), 0) FROM messages").fetchone()[0]

    def forget_old(self, now):
        with self._lock, self._db:
            self._db.execute("DELETE FROM messages WHERE sorted <= ?", (now - KEPT,))
