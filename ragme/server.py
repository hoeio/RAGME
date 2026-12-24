"""Local web UI on 127.0.0.1. Host, Origin and token checks keep other web pages out."""
import hmac, json, os, secrets, signal, subprocess, sys, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from . import assistant
from .engine import HOME, Engine
from .index import Index, foreign

PORT = int(os.environ.get("RAGME_PORT", "8765"))
UI = Path(__file__).with_name("ui.html")
TOKEN = secrets.token_urlsafe(24)
again = threading.Event()
state = {"ready": False, "error": None, "indexing": None}
engine = index = None
tasks = {}
# The Mac's own folder window, kept above the browser: opened by a background process it could otherwise appear behind it.
PICKER = """ObjC.import('AppKit'); const app = $.NSApplication.sharedApplication; app.setActivationPolicy(1);
const p = $.NSOpenPanel.openPanel; p.canChooseDirectories = true; p.canChooseFiles = false; p.message = 'RAGME';
p.level = 3; app.activateIgnoringOtherApps(true); p.runModal == 1 ? p.URL.path.js : ''"""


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
                ok = sorted((d for d in docs if not d["error"]), key=lambda d: -d["mtime"])
                return self._json({**state, "folders": [{"path": f, "n": sum(d["path"].startswith(f.rstrip("/") + "/") for d in ok)}
                                                        for f in (index.folders() if index else [])],
                                   "docs": len(docs), "recent": [d["name"] for d in ok[:3]],
                                   "failed": [{"name": d["name"], "why": d["error"]} for d in docs if d["error"]]})
            if self.path == "/quit":
                self._json({"ok": True})
                return os.kill(os.getpid(), signal.SIGTERM)
            if not state["ready"]:
                raise ValueError(state["error"] or "Still starting. Try again in a moment.")
            fn = {"/ask": self.ask, "/write": self.write_doc, "/do": self.do, "/approve": self.approve,
                  "/folder": self.folder, "/open": self.open_file, "/pick": self.pick}.get(self.path)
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

    def ask(self, b):
        self._stream(assistant.ask(engine, index, b["text"][:4000], b.get("history", [])[-2:]))

    def write_doc(self, b):
        self._stream(assistant.write(engine, index, b["text"][:4000]))

    def do(self, b):
        t = assistant.Task(engine, index, b["text"][:4000])
        tasks.clear()  # one task at a time; an abandoned approval can never fire later
        tid = secrets.token_hex(8)
        tasks[tid] = t
        self._run_task(tid, t)

    def approve(self, b):
        t = tasks.get(b["task"])
        if not t:
            raise ValueError("This task is no longer active.")
        t.approve(b["id"], b["ok"] is True)
        self._run_task(b["task"], t)

    def _run_task(self, tid, t):
        def events():
            for e in t.run():
                yield {**e, "task": tid} if e["type"] == "approval" else e
        self._stream(events())

    def folder(self, b):
        if b.get("remove"):
            index.remove_folder(b["remove"])
        else:
            if b.get("add"):
                index.add_folder(b["add"])
            threading.Thread(target=sync, daemon=True).start()
        self._json({"ok": True})

    def pick(self, b):
        r = subprocess.run(["osascript", "-l", "JavaScript", "-e", PICKER], capture_output=True, text=True)
        if r.returncode:
            raise ValueError("The folder window could not open. Type the path instead.")
        self._json({"path": r.stdout.strip()})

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
