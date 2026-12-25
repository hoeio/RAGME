"""Local web UI on 127.0.0.1. Host, Origin and token checks keep other web pages out."""
import hmac, json, os, secrets, signal, sqlite3, subprocess, sys, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from . import assistant
from .engine import HOME, Engine
from .history import History
from .index import Index, foreign

PORT = int(os.environ.get("RAGME_PORT", "8765"))
UI = Path(__file__).with_name("ui.html")
TOKEN = secrets.token_urlsafe(24)
again = threading.Event()
state = {"ready": False, "error": None, "indexing": None}
engine = index = history = None
tasks = {}
# The Mac's own folder window, kept above the browser: opened by a background process it could otherwise appear behind it.
PICKER = """ObjC.import('AppKit'); const app = $.NSApplication.sharedApplication; app.setActivationPolicy(1);
const p = $.NSOpenPanel.openPanel; p.canChooseDirectories = true; p.canChooseFiles = false; p.message = 'RAGME';
p.level = 3; app.activateIgnoringOtherApps(true); p.runModal == 1 ? p.URL.path.js : ''"""
FILE_PICKER = PICKER.replace("p.canChooseDirectories = true; p.canChooseFiles = false;", "p.canChooseDirectories = false; p.allowedFileTypes = $(['docx', 'dotx']);")


def choose(script):
    r = subprocess.run(["osascript", "-l", "JavaScript", "-e", script], capture_output=True, text=True)
    if r.returncode:
        raise ValueError("The file window could not open.")
    return r.stdout.strip()


def scoped(b):
    """The index, or only the part of it the user chose for this request."""
    paths = b.get("scope") or []
    if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
        raise ValueError("Choose where to look again.")
    return index.only(paths) if paths else index


def boot():
    global engine, index
    try:
        engine = Engine()
        index = Index(engine)
        state["ready"] = True
        sync()
    except Exception as e:
        state["error"] = str(e)


def sync():
    if state["indexing"]:
        again.set()  # a folder was added mid-run: go round once more
        return
    state.update(indexing="Checking files", error=None)
    try:
        while True:
            again.clear()
            index.sync(lambda n, total, name: state.update(indexing=f"Reading {n + 1} of {total}: {name}" if name else "Finishing"))
            if not again.is_set():
                break
    except Exception as e:
        state["error"] = str(e)
    finally:
        state["indexing"] = None


def openable(path):
    """Only indexed documents and our own output may be opened from the page."""
    p = Path(path).resolve()
    if assistant.OUT.resolve() in p.parents or str(p) in {d["path"] for d in index.docs()}:
        if not p.exists():  # an answer from the history can name a file that has gone since
            raise ValueError("This file has been moved or deleted.")
        return p
    raise ValueError("That file is not part of your shared folders.")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):  # requests contain private questions: never logged
        pass

    def _head(self, code, ctype, nonce=""):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        # the page itself may not contact anything but this server, even if a document injects markup
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'nonce-%s'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" % nonce)
        self.end_headers()

    def _json(self, obj, code=200):
        self._head(code, "application/json")
        self.wfile.write(json.dumps(obj, ensure_ascii=False).encode())

    def _local(self):
        return self.headers.get("Host") in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}

    def do_GET(self):
        if not self._local() or self.path != "/":
            return self._json({"error": "not found"}, 404)
        nonce = secrets.token_urlsafe(16)
        self._head(200, "text/html; charset=utf-8", nonce)  # carries no secret: any local process can fetch this page
        self.wfile.write(UI.read_text().replace("{{NONCE}}", nonce).encode())

    def do_POST(self):
        origin = self.headers.get("Origin")
        if not self._local() or (origin and origin not in {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}) \
                or not hmac.compare_digest(self.headers.get("X-Token", ""), TOKEN):
            return self._json({"error": "forbidden"}, 403)
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n > 1_000_000:
                raise ValueError("Request too large.")
            body = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/state":
                docs = index.docs() if index else []
                ok = [d for d in docs if not d["error"]]
                return self._json({**state, "folders": [{"path": f, "n": sum(d["path"].startswith(f.rstrip("/") + "/") for d in ok)}
                                                        for f in (index.folders() if index else [])],
                                   "docs": len(docs),
                                   "template": t.stem if (t := assistant.template()) else None, "failed": [{"name": d["name"], "why": d["error"]} for d in docs if d["error"]]})
            if self.path == "/quit":
                self._json({"ok": True})
                return os.kill(os.getpid(), signal.SIGTERM)
            if self.path == "/history":
                return self.past(body)
            if not state["ready"]:
                raise ValueError(state["error"] or "Still starting. Try again in a moment.")
            fn = {"/ask": self.ask, "/warm": self.warm, "/write": self.write_doc, "/undo": self.undo, "/do": self.do, "/approve": self.approve,
                  "/folder": self.folder, "/open": self.open_file, "/pick": self.pick, "/docs": self.docs, "/template": self.template}.get(self.path)
            if not fn:
                return self._json({"error": "not found"}, 404)
            if foreign(str(body.get("text", ""))):
                raise ValueError("Please write your request in English.")
            fn(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # user pressed Stop
        except Exception as e:
            try:
                self._json({"error": str(e)}, 400)
            except OSError:
                pass

    def _stream(self, events):
        self._head(200, "application/x-ndjson")
        try:
            for e in events:
                self.wfile.write(json.dumps(e, ensure_ascii=False).encode() + b"\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            raise
        except Exception as e:
            self.wfile.write(json.dumps({"type": "error", "text": str(e)}).encode() + b"\n")
        finally:
            events.close()

    def _kept(self, mode, b, events):
        """Save the finished turn before the page hears of it, so nothing shown as done can be lost."""
        mark = history.mark(b.get("chat"))
        try:
            for e in events:
                if e["type"] == "done":
                    try:
                        e["chat"], e["turn"] = history.add(b.get("chat"), mode, b["text"][:4000], b.get("scope") or [], e, mark)
                    except sqlite3.Error:  # a full disk must not cost the answer
                        e["unsaved"] = True
                yield e
        finally:
            events.close()

    def ask(self, b):
        assistant.begin(engine, b["text"][:4000], b.get("scope"))
        self._stream(self._kept("ask", b, assistant.ask(engine, scoped(b), b["text"][:4000], b.get("history", [])[-2:])))

    def warm(self, b):
        """The question so far, before it is sent. Nothing of it is kept."""
        assistant.warm(engine, scoped(b), b["text"][:4000], b.get("scope"))
        self._json({"ok": True})

    def write_doc(self, b):
        where, text = scoped(b), b["text"][:4000]
        if not b.get("revise"):
            return self._stream(self._kept("write", b, assistant.write(engine, where, text)))
        self._stream(self._kept("write", b, assistant.revise(engine, where, text, self._written(b["revise"]))))

    def _written(self, turn):
        mode, prev = history.turn(turn)
        if mode != "write" or prev.get("refused"):
            raise ValueError("That document is no longer in your history. Start a new one instead.")
        return prev

    def undo(self, b):
        """The page says only which changes; the wording comes from the history."""
        e = assistant.undo(self._written(b.get("turn")), b.get("undo"))
        n = len(set(b["undo"]))
        b["text"] = f"Undo {n} change{'s' * (n != 1)}"
        self._json(list(self._kept("write", b, (x for x in [e])))[-1])

    def do(self, b):
        t = assistant.Task(engine, scoped(b), b["text"][:4000])
        t.request, t.steps_done = b, []
        tasks.clear()  # one task at a time; an abandoned approval can never fire later
        tid = secrets.token_hex(8)
        tasks[tid] = t
        self._run_task(tid, t)

    def approve(self, b):
        t = tasks.get(b["task"])
        if not t:
            raise ValueError("This task is no longer active.")
        src = (t.pending or {}).get("src", "")
        t.approve(b["id"], b["ok"] is True)
        t.steps_done.append({"tool": "approval", "result": f"{Path(src).name}: {'Approved' if b['ok'] is True else 'Kept as is'}"})
        t.request = {**t.request, "chat": b.get("chat")}  # another question may have opened a conversation meanwhile
        self._run_task(b["task"], t)

    def _run_task(self, tid, t):
        def events():
            for e in t.run():
                if e["type"] == "step":
                    t.steps_done.append({"tool": e["tool"], "result": e["result"]})
                yield {**e, "task": tid} if e["type"] == "approval" else {**e, "steps": t.steps_done} if e["type"] == "done" else e
        self._stream(self._kept("do", t.request, events()))

    def folder(self, b):
        if b.get("remove"):
            index.remove_folder(b["remove"])
        else:
            if b.get("add"):
                index.add_folder(b["add"])
            threading.Thread(target=sync, daemon=True).start()
        self._json({"ok": True})

    def pick(self, b):
        self._json({"path": choose(PICKER)})

    def docs(self, b):
        self._json({"folders": index.folders(), "docs": [d["path"] for d in index.docs() if not d["error"]]})

    def template(self, b):
        """The page never names a file to read: the user picks it in the Mac's own window."""
        if b.get("remove"):
            assistant.set_template(None)
        elif path := choose(FILE_PICKER):
            assistant.set_template(path)
        self._json({"ok": True})

    def past(self, b):
        if b.get("delete"):
            history.delete(None if b["delete"] == "all" else str(b["delete"]))
        if b.get("chat"):
            return self._json({"turns": history.turns(str(b["chat"]))})
        self._json({"chats": history.chats(str(b.get("find", ""))[:200])})

    def open_file(self, b):
        # Documents are only revealed in Finder. Just the plain files RAGME wrote itself open directly.
        p = openable(b["path"])
        ours = assistant.OUT.resolve() in p.parents and p.suffix.lower() in {".docx", ".ics", ".md", ".txt"}
        subprocess.run(["open", *([] if b.get("open") is True and ours else ["-R"]), str(p)], check=True)
        self._json({"ok": True})


def main():
    for sig in (signal.SIGTERM, signal.SIGHUP):  # closing the Terminal window must also stop the model processes
        signal.signal(sig, lambda *_: sys.exit(0))
    link = HOME / "run" / "url"  # inside the user-only folder that also holds the index
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        if link.exists():  # already running: bring its window back instead of failing
            return webbrowser.MacOSXOSAScript("default").open(link.read_text())
        sys.exit(f"Port {PORT} is in use. RAGME may already be running; if not, start it with RAGME_PORT=8770 ./ragme.sh")
    global history
    history = History()
    srv.daemon_threads = True
    threading.Thread(target=boot, daemon=True).start()
    # The key travels in the URL fragment, which browsers never send to any server, so only this window can act.
    url = f"http://127.0.0.1:{PORT}/#{TOKEN}"
    link.write_text(url)
    print(f"RAGME is running at {url}  (Ctrl-C to quit)", flush=True)
    if not os.environ.get("RAGME_NO_BROWSER"):
        webbrowser.MacOSXOSAScript("default").open(url)  # not webbrowser.open: $BROWSER (e.g. VS Code) needs a socket the sandbox denies
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        link.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
