"""The only part of RAGME outside a sandbox: macOS allows no sandbox within a sandbox, so something must start them all.
Kept small, and to the standard library. It never looks inside a document, and does a fixed list of things for the app."""
import ctypes, json, os, re, shutil, signal, socket, stat, subprocess, sys, tempfile, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USER = Path.home().resolve()
HOME = Path(os.environ.get("RAGME_HOME", USER / ".ragme")).resolve()
OUT = Path(os.environ.get("RAGME_OUT", USER / "Documents" / "RAGME Output")).resolve()
TRASH = Path(os.environ.get("RAGME_TRASH", USER / ".Trash")).resolve()
MODELS = Path(os.environ.get("RAGME_MODELS", ROOT / "models")).resolve()
PORT = int(os.environ.get("RAGME_PORT", "8765"))
RUN, LLAMA, PYTHON = HOME / "run", ROOT / "vendor/llama", str(ROOT / ".venv/bin/python")
SOCK = RUN / f"launch-{os.getpid()}.sock"
SHARED = dict(HOME=HOME, ROOT=ROOT, PY=Path(sys.base_prefix).resolve(), VENV=(ROOT / ".venv").resolve())

MEMORY, SECONDS, SCAN_SECONDS, REPLY = 2 << 30, 120, 1200, 200_000_000  # one document. A scan of hundreds of pages takes minutes
CHAT_MODEL = os.environ.get("RAGME_CHAT_MODEL", "chat.gguf")
DRAFT = "draft.gguf"  # guesses the next few tokens of chat.gguf, which then checks them all in one pass: the same text, sooner
IDLE = os.environ.get("RAGME_IDLE", "600")  # seconds idle before weights leave RAM
COMMON = ["--offline", "--no-ui", "--no-slots", "-ngl", "99", "--sleep-idle-seconds", IDLE, "--log-disable"]
SERVERS = {
    "chat": [CHAT_MODEL, "-c", "24576", "-np", "2", "--no-kv-unified", "-ub", "1024", "--cache-ram", "512",
             "--swa-full", "--reasoning-budget", "1800", "--jinja"],
    "embed": ["embed.gguf", "--embeddings", "--pooling", "cls", "-c", "8192", "-np", "4", "-b", "2048", "-ub", "2048"],
    "rerank": ["rerank.gguf", "--rerank", "-c", "8192", "-np", "4", "-b", "4096", "-ub", "4096"],
}
# The Mac's own folder window, kept above the browser: opened by a background process it could otherwise appear behind it.
PICKER = """ObjC.import('AppKit'); const app = $.NSApplication.sharedApplication; app.setActivationPolicy(1);
const p = $.NSOpenPanel.openPanel; p.canChooseDirectories = true; p.canChooseFiles = false; p.message = 'RAGME';
p.level = 3; app.activateIgnoringOtherApps(true); p.runModal == 1 ? p.URL.path.js : ''"""
PICKERS = {"folder": PICKER, "template": PICKER.replace("p.canChooseDirectories = true; p.canChooseFiles = false;", "p.canChooseDirectories = false; p.allowedFileTypes = $(['docx', 'dotx']);")}
engines = {}


def sandboxed(profile, command, **params):
    return ["/usr/bin/sandbox-exec", *[x for k, v in (SHARED | params).items() for x in ("-D", f"{k}={v}")], "-f", str(ROOT / "sandbox" / f"{profile}.sb"), *command]


def footprint(pid):
    buf = (ctypes.c_uint64 * 40)()
    return buf[9] if ctypes.CDLL(None).proc_pid_rusage(pid, 0, buf) == 0 else 0


# ---------- what the app may ask for ----------
def start(_, names):
    """The engines, by name. Returns their process numbers."""
    for old in RUN.glob("read-*"):  # left by a crash
        if time.time() - old.stat().st_mtime > SCAN_SECONDS:
            shutil.rmtree(old, ignore_errors=True)
    for n in names:
        model, *args = SERVERS[n]
        if not (MODELS / model).exists():
            raise ValueError(f"The {n} model is missing. Run ./setup.sh first.")
        sock = RUN / f"{n}.sock"
        # an orphan from a crash still uses our socket. The app holds the single-instance lock, so it can be nobody else's
        found = subprocess.run(["/usr/bin/pgrep", "-f", f"llama-server .*{re.escape(str(RUN / n))}[.]sock"], capture_output=True, text=True).stdout
        for pid in map(int, found.split()):
            os.kill(pid, signal.SIGTERM)
        sock.unlink(missing_ok=True)
        if model == "chat.gguf" and (MODELS / DRAFT).exists():  # made for this model only
            args += ["-md", str(MODELS / DRAFT), "--spec-type", "draft-mtp", "--spec-draft-n-max", "3"]
        engines[n] = subprocess.Popen(sandboxed("engine", [str(LLAMA / "llama-server"), "-m", str(MODELS / model), "--host", str(sock), *COMMON, *args], SOCK=sock, MODELS=MODELS, LLAMA=LLAMA),
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return json.dumps({n: engines[n].pid for n in names}).encode()


def read(data, ext):
    """The text of one document, worked out by a process that has nothing else and does not outlive it."""
    if not re.fullmatch(r"\.[a-z]{2,4}", ext):
        raise ValueError("unsupported file type")
    with tempfile.TemporaryDirectory(dir=RUN, prefix="read-") as tmp, tempfile.TemporaryFile(dir=tmp) as given, tempfile.TemporaryFile(dir=tmp) as told:
        given.write(data)
        given.seek(0)
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from ragme.reader import main; main()"
        p = subprocess.Popen(sandboxed("reader", [PYTHON, "-I", "-c", code, ext], TMP=tmp), stdin=given, stdout=told,
                             stderr=subprocess.DEVNULL, cwd="/", env={"TMPDIR": tmp + "/", "HOME": tmp, "PATH": "/usr/bin:/bin"}, start_new_session=True)
        end, why = time.monotonic() + (SCAN_SECONDS if ext == ".pdf" else SECONDS), "damaged: reading it stopped halfway"
        try:
            while True:
                try:
                    p.wait(0.1)
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() > end or footprint(p.pid) > MEMORY:
                        why = "takes too much time or memory to read"
                        break
        finally:
            try:
                os.killpg(p.pid, signal.SIGKILL)  # with whatever it started
            except (ProcessLookupError, PermissionError):
                pass  # nothing is left of it
            p.wait()
        told.seek(0)
        out = told.read(REPLY + 1)
    return out if p.returncode == 0 and 0 < len(out) <= REPLY else json.dumps({"error": why}).encode()


def show(_, key):
    """RAGME's own page. No other address can be asked for: an address can carry text to whoever owns it."""
    if not re.fullmatch(r"[\w-]{20,64}", key):
        raise ValueError("not a key")
    subprocess.run(["/usr/bin/open", f"http://127.0.0.1:{PORT}/#{key}"], check=True)
    return b""


def reveal(_, path, launch=False):
    """Show a file in Finder. Only the plain files RAGME wrote itself open directly."""
    p = Path(path)
    if not p.is_absolute() or p.resolve() != p or not stat.S_ISREG(p.lstat().st_mode):
        raise ValueError("not a plain file")
    ours = OUT in p.parents and p.suffix.lower() in {".docx", ".ics", ".md", ".txt"}
    subprocess.run(["/usr/bin/open", *([] if launch is True and ours else ["-R"]), str(p)], check=True)
    return b""


def pick(_, what):
    r = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", PICKERS[what]], capture_output=True, text=True)
    if r.returncode:
        raise ValueError("The file window could not open.")
    return r.stdout.strip().encode()


ASKS = {"start": start, "read": read, "show": show, "reveal": reveal, "pick": pick}


def answer(c):
    """One request: a line of JSON, then its bytes. One reply: "+" or "-", then bytes."""
    with c, c.makefile("rb") as f:
        try:
            ask = json.loads(f.readline(100_000))
            size, op = int(ask.pop("size")), ask.pop("op")
            if not 0 <= size <= 60_000_000:
                raise ValueError("too large")
            out = b"+" + ASKS[op](f.read(size), **ask)
        except Exception as e:
            out = b"-" + (str(e) or type(e).__name__).encode()
        try:
            c.sendall(out)
        except OSError:
            pass  # the app has gone


def listen(srv):
    while True:
        threading.Thread(target=answer, args=(srv.accept()[0],), daemon=True).start()


def main():
    os.umask(0o077)
    RUN.mkdir(parents=True, exist_ok=True)
    os.chmod(HOME, 0o700)
    os.chdir(ROOT)
    srv = socket.socket(socket.AF_UNIX)
    SOCK.unlink(missing_ok=True)
    srv.bind(str(SOCK))
    srv.listen(64)
    app = None

    def stop(*_):  # closing the Terminal window must stop everything
        if app:
            app.terminate()
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl-C reaches the app too, which then ends
    try:
        app = subprocess.Popen(sandboxed("app", [PYTHON, *sys.argv[1:]], RUN=RUN, USER=USER, USER_RE=re.sub(r"([^\w/ -])", r"\\\1", str(USER)), OUT=OUT, TRASH=TRASH),
                               env={**os.environ, "RAGME_LAUNCH": str(SOCK), "RAGME_HOME": str(HOME)}, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.default_int_handler))
        threading.Thread(target=listen, args=(srv,), daemon=True).start()
        code = app.wait()
    finally:
        SOCK.unlink(missing_ok=True)
        for p in engines.values():
            p.terminate()
        for p in engines.values():
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
    os._exit(code if code >= 0 else 128 - code)  # a folder window still open does not hold this up


if __name__ == "__main__":
    main()
