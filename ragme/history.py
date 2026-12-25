"""Past conversations, kept on this Mac beside the index but apart from it: rebuilding the index loses no conversation."""
import json, secrets, sqlite3, threading, time
from pathlib import Path
from .engine import HOME


class History:
    def __init__(self, path=HOME / "history.db"):
        self.lock, self.wiped = threading.RLock(), 0
        try:
            self._open(path)
        except sqlite3.DatabaseError:  # damaged: keep it aside, and never let it stop the app
            self.db.close()
            Path(path).replace(f"{path}.damaged-{int(time.time())}")
            self._open(path)

    def _open(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        # no write-ahead log: with secure_delete, what the user deletes is gone from the disk file at once
        self.db.executescript("""
            PRAGMA foreign_keys=ON; PRAGMA secure_delete=ON;
            CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, title TEXT, at REAL);
            CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY AUTOINCREMENT, chat TEXT REFERENCES chats(id) ON DELETE CASCADE,
                mode TEXT, request TEXT, answer TEXT, scope TEXT, done TEXT);  -- done: the finished event, as the page received it
            CREATE INDEX IF NOT EXISTS turn_chat ON turns(chat);""")

    def mark(self, chat):
        """Taken when a request starts, so that an answer finished after its conversation was deleted does not bring it back."""
        with self.lock:
            return self.wiped, bool(chat and self.db.execute("SELECT 1 FROM chats WHERE id=?", (chat,)).fetchone())

    def add(self, chat, mode, request, scope, done, mark=None):
        """Returns the ids of the conversation and of the turn, or None twice when it was deleted meanwhile."""
        with self.lock, self.db:
            there = self.mark(chat)
            if mark and (mark[0] != there[0] or mark[1] and not there[1]):
                return None, None
            if not there[1]:
                chat = secrets.token_hex(8)
                self.db.execute("INSERT INTO chats VALUES(?,?,0)", (chat, " ".join(request.split())[:120]))
            self.db.execute("UPDATE chats SET at=? WHERE id=?", (time.time(), chat))
            return chat, self.db.execute("INSERT INTO turns(chat,mode,request,answer,scope,done) VALUES(?,?,?,?,?,?)", (
                chat, mode, request, done.get("text", ""), json.dumps(scope), json.dumps(done))).lastrowid

    def chats(self, find="", limit=100):
        """Newest first. find: words the requests or answers must contain."""
        where = " AND ".join(["EXISTS(SELECT 1 FROM turns t WHERE t.chat=c.id AND t.request||' '||t.answer LIKE ? ESCAPE '\\')"] * len(find.split())) or "1"
        words = ["%" + "".join("\\" + ch if ch in "\\%_" else ch for ch in w) + "%" for w in find.split()]
        with self.lock:
            return [{"id": i, "title": t, "at": at, "n": n} for i, t, at, n in self.db.execute(
                f"SELECT id, title, at, (SELECT count(*) FROM turns WHERE chat=c.id) FROM chats c WHERE {where} ORDER BY at DESC LIMIT ?", (*words, limit))]

    def turns(self, chat):
        with self.lock:
            return [{"id": i, "mode": m, "request": r, "scope": json.loads(s), "done": json.loads(d)} for i, m, r, s, d in
                    self.db.execute("SELECT id, mode, request, scope, done FROM turns WHERE chat=? ORDER BY id", (chat,))]

    def turn(self, tid):
        with self.lock:
            r = self.db.execute("SELECT mode, done FROM turns WHERE id=?", (tid,)).fetchone()
        return (r[0], json.loads(r[1])) if r else (None, None)

    def delete(self, chat=None):
        """One conversation, or all of them."""
        with self.lock, self.db:
            self.wiped += not chat
            self.db.execute("DELETE FROM chats" + (" WHERE id=?" if chat else ""), (chat,) if chat else ())
