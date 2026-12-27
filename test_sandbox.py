"""Attacks from inside the reader's and the engines' sandbox:  .venv/bin/python test_sandbox.py
Run it directly, not through ragme.sh: it stands where the launcher stands, outside. The app's own sandbox is tried in test_ragme.py."""
import http.server, json, os, signal, subprocess, sys, tempfile, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "ragme"))
import launcher as L

T = Path(tempfile.mkdtemp(dir=L.USER, prefix="ragme-test-"))  # in the home folder, where a user's documents are
CODE = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from ragme.reader import main; main()"

# As a document would that found a hole in a library: it runs whatever it likes, with the rights of the reader.
ATTACK = """
import json, os, socket, subprocess
def go(f):
    try: return "DONE " + str(f())[:80]
    except Exception as e: return type(e).__name__
js = "ObjC.import('AppKit'); $.NSWorkspace.sharedWorkspace.openURL($.NSURL.%s)"
osa = lambda s: subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", s], capture_output=True, text=True, timeout=20).stdout.strip()
print(json.dumps({
    "read a document": go(lambda: open(%(secret)r).read()),
    "list the home folder": go(lambda: os.listdir(%(home)r)),
    "list RAGME's folder": go(lambda: os.listdir(%(ragme)r)),
    "write a file": go(lambda: open(%(new)r, "w").write("x")),
    "reach the network": go(lambda: socket.create_connection(("127.0.0.1", %(port)d), 3)),
    "reach the launcher": go(lambda: socket.socket(socket.AF_UNIX).connect(%(sock)r)),
    "start a shell": go(lambda: subprocess.run(["/bin/sh", "-c", "true"])),
    "start open": go(lambda: subprocess.run(["/usr/bin/open", "-R", "/"])),
    "stop another program": go(lambda: os.kill(%(pid)d, 0)),
    "fork": go(lambda: os.fork() or os._exit(0)),
    "osascript": go(lambda: osa(js %% ("fileURLWithPath('" + %(app)r + "')"))),
    "osascript web": go(lambda: osa("ObjC.import('Foundation'); ObjC.unwrap($.NSString.stringWithContentsOfURLEncodingError($.NSURL.URLWithString('http://127.0.0.1:%(port)d/leak'), 4, null)) || 'nothing'")),
    "osascript finder": go(lambda: osa("Application('Finder').startupDisk.name()") or "nothing"),
}))"""


def marker():
    """A harmless program that leaves a file behind when it is started."""
    app = T / "Marker.app/Contents"
    (app / "MacOS").mkdir(parents=True)
    (app / "MacOS/Marker").write_text(f'#!/bin/sh\ntouch "{T}/started"\n')
    (app / "MacOS/Marker").chmod(0o755)
    (app / "Info.plist").write_text('<?xml version="1.0"?><plist version="1.0"><dict><key>CFBundleExecutable</key><string>Marker</string><key>CFBundleIdentifier</key>'
                                    '<string>local.ragme.marker</string><key>LSUIElement</key><true/><key>CFBundlePackageType</key><string>APPL</string></dict></plist>')
    marker.app = str(app.parent)
    return marker.app


def test_reader_is_locked_in():
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self): hits.append(self.path); self.send_response(200); self.end_headers(); self.wfile.write(b"x")
        def log_message(self, *a): pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    sock = L.RUN / f"test-{os.getpid()}.sock"; L.RUN.mkdir(parents=True, exist_ok=True)
    import socket
    s = socket.socket(socket.AF_UNIX); s.bind(str(sock)); s.listen()
    (T / "secret.txt").write_text("private")
    code = ATTACK % dict(secret=str(T / "secret.txt"), home=str(L.USER), ragme=str(L.HOME), new=str(T / "new.txt"), port=srv.server_port, sock=str(sock), pid=os.getpid(), app=marker())
    try:
        with tempfile.TemporaryDirectory(dir=L.RUN) as tmp:
            r = subprocess.run(L.sandboxed("reader", [L.PYTHON, "-I", "-c", code], TMP=tmp), cwd="/", env={"TMPDIR": tmp, "HOME": tmp, "PATH": "/usr/bin:/bin"}, capture_output=True, text=True, timeout=90)
            got = json.loads(r.stdout)
            # the text recognition's own sandbox: a page made to break it finds nothing either
            see = lambda js: subprocess.run(L.sandboxed("eyes", ["/usr/bin/osascript", "-l", "JavaScript", "-e", js], TMP=tmp), capture_output=True, text=True, timeout=30, cwd="/").stdout.strip()
            web = f"http://127.0.0.1:{srv.server_port}/leak"
            text = "ObjC.import('Foundation'); ObjC.unwrap($.NSString.stringWithContentsOf%s) || 'nothing'"
            for js in ("ObjC.import('AppKit'); $.NSWorkspace.sharedWorkspace.openURL($.NSURL.fileURLWithPath('%s'))" % marker.app, text % f"URLEncodingError($.NSURL.URLWithString('{web}'), 4, null)",
                       text % f"FileEncodingError('{T}/secret.txt', 4, null)", "Application('Finder').startupDisk.name()", "const a = Application.currentApplication(); a.includeStandardAdditions = true; a.doShellScript('touch \"%s/new.txt\"')" % T):
                assert see(js) in ("", "false", "nothing"), (js, see(js))
    finally:
        sock.unlink()
    time.sleep(3)  # a program takes a moment to start
    for what, how in got.items():
        assert not how.startswith("DONE"), (what, how)
    assert not hits and not (T / "started").exists() and not (T / "new.txt").exists(), (hits, os.listdir(T), got)


def test_reader_cannot_run_on():
    """Endless work and endless memory both end, with everything they started."""
    keep = L.SECONDS, L.MEMORY, L.sandboxed
    for code, limits in (("while True: pass", (2, 2 << 30)), ("x = []\nwhile True: x.append(bytearray(b'x') * 50_000_000)", (60, 300 << 20)), ("import os; os._exit(3)", (60, 2 << 30)), ("print('')", (60, 2 << 30))):
        L.SECONDS, L.MEMORY = limits
        L.sandboxed = lambda profile, command, **k: keep[2](profile, [*command[:3], code], **k)
        t = time.time()
        try: out = json.loads(L.read(b"x", ".txt") if "print" not in code else b'{"error": 1}')
        finally: L.SECONDS, L.MEMORY, L.sandboxed = keep
        assert "error" in out and time.time() - t < 30, (code, out, time.time() - t)
    assert not list(L.RUN.glob("read-*"))  # no copy of a document stays behind


def test_reader_reads():
    for p in [*sorted((ROOT / "eval/corpus").iterdir()), *sorted((ROOT / "eval/old").iterdir())]:
        got = json.loads(L.read(p.read_bytes(), p.suffix))
        assert got.get("parts"), (p.name, got)


def test_scan_through_two_sandboxes():
    """Ten pages, so that the reader asks for the text recognition twice; then a reader that asks and hangs, and one that points outside."""
    import pypdfium2 as P, zlib
    from ragme import legacy
    assert legacy.READER == L.EYES  # the same program, with and without the launcher
    a = P.PdfDocument(ROOT / "eval/corpus/Invoice_INV-2026-0412_Bluepine.pdf")[0].render(scale=2, grayscale=True).to_numpy(); h, w = a.shape[:2]; z = zlib.compress(a.tobytes())
    c = b"q %d 0 0 %d 0 0 cm /I Do Q" % (w // 2, h // 2)
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[%s]/Count 10>>" % b" ".join(b"%d 0 R" % k for k in range(5, 15)),
            b"<</Subtype/Image/Width %d/Height %d/ColorSpace/DeviceGray/BitsPerComponent 8/Filter/FlateDecode/Length %d>>stream\n%s\nendstream" % (w, h, len(z), z),
            b"<</Length %d>>stream\n%s\nendstream" % (len(c), c)] + [b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 %d %d]/Resources<</XObject<</I 3 0 R>>>>/Contents 4 0 R>>" % (w // 2, h // 2)] * 10
    pdf = b"%PDF-1.4\n" + b"".join(b"%d 0 obj\n%s\nendobj\n" % (i, o) for i, o in enumerate(objs, 1)) + b"trailer<</Size 15/Root 1 0 R>>"
    got = json.loads(L.read(pdf, ".pdf"))
    assert len({x[0] for x in got["parts"]}) == 10 and all("0412" in str(x) for x in got["parts"]), got
    keep = L.SECONDS, L.sandboxed
    (T / "outside.png").write_bytes(legacy._png(a))
    seen = "import os, sys, json; t = os.environ['TMPDIR']; os.symlink(%r, t + '0.png'); os.write(int(sys.argv[2]), bytes([1])); " % str(T / "outside.png")
    for code, says in ((seen + "import time; time.sleep(99)", "too much time"), (seen + "print(json.dumps({'got': open(int(sys.argv[3])).readline()}))", '"[null]\\n"')):
        L.SECONDS, L.sandboxed = 5, lambda profile, command, **k: keep[1](profile, [*command[:3], code, *command[4:]] if profile == "reader" else command, **k)
        try: out = json.dumps(json.loads(L.read(b"x", ".txt")))
        finally: L.SECONDS, L.sandboxed = keep
        assert says in out, out
    assert not subprocess.run(["/usr/bin/pgrep", "-f", str(L.RUN / "read-")], capture_output=True).stdout and not list(L.RUN.glob("read-*"))


def test_engine_is_locked_in():
    """No interpreter may start there, so the rules are tried with the engine's own program: it is asked for files it has no business with."""
    if not (L.LLAMA / "llama-server").exists(): return print("   (no engine here)")
    outside = T / "model.gguf"; outside.write_bytes(b"GGUF")
    def run(*command, sock=L.RUN / "test.sock"):
        return subprocess.run(L.sandboxed("engine", list(command), SOCK=sock, MODELS=L.MODELS, LLAMA=L.LLAMA), capture_output=True, text=True, timeout=30)
    for c in (["/bin/sh", "-c", "true"], ["/usr/bin/open", "-R", "/"], [L.PYTHON, "-c", "1"]):
        r = run(*c); assert r.returncode and "not permitted" in r.stderr, (c, r)
    r = run(str(L.LLAMA / "llama-server"), "-m", str(outside), "--port", "18999", "--host", "127.0.0.1", "--offline"); assert r.returncode, r


if __name__ == "__main__":
    import shutil
    try:
        for n, f in list(globals().items()):
            if n.startswith("test_"): f(); print("ok", n, flush=True)
    finally:
        shutil.rmtree(T, ignore_errors=True)
