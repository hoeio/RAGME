"""Local model processes, reached only over Unix sockets (no TCP port is opened)."""
import atexit, fcntl, http.client, json, os, re, signal, socket, subprocess, threading, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("RAGME_HOME", Path.home() / ".ragme")).resolve()
RUN = HOME / "run"
MODELS = Path(os.environ.get("RAGME_MODELS", ROOT / "models"))
CHAT_MODEL = os.environ.get("RAGME_CHAT_MODEL", "chat.gguf")
DRAFT = "draft.gguf"  # guesses the next few tokens of chat.gguf, which then checks them all in one pass: the same text, sooner
REMEMBER = 8192  # vectors and scores kept in memory, about 40 MB
IDLE = os.environ.get("RAGME_IDLE", "600")  # seconds idle before weights leave RAM

COMMON = ["--offline", "--no-ui", "--no-slots", "-ngl", "99", "--sleep-idle-seconds", IDLE, "--log-disable"]
SERVERS = {
    "chat": [CHAT_MODEL, "-c", "24576", "-np", "2", "--no-kv-unified", "-ub", "1024", "--cache-ram", "512",
             "--swa-full", "--reasoning-budget", "1800", "--jinja"],
    "embed": ["embed.gguf", "--embeddings", "--pooling", "cls", "-c", "8192", "-np", "4", "-b", "2048", "-ub", "2048"],
    "rerank": ["rerank.gguf", "--rerank", "-c", "8192", "-np", "4", "-b", "4096", "-ub", "4096"],
}


class UnixHTTP(http.client.HTTPConnection):
    def __init__(self, path, timeout=600):
        super().__init__("localhost", timeout=timeout)
        self.path_ = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path_)


class Engine:
    def __init__(self, names=("chat", "embed", "rerank")):
        self.procs, self.lock, self.known = {}, threading.Lock(), {}
        self.turn, self.early, self.line = 0, False, None  # see hurry()
        RUN.mkdir(parents=True, exist_ok=True)
        os.chmod(HOME, 0o700)
        self.lockfile = open(RUN / "lock", "w")
        try:
            fcntl.flock(self.lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("RAGME is already running.") from None
        exe = str(ROOT / "vendor/llama/llama-server")
        for n in names:
            self._reap(n)
            sock = RUN / f"{n}.sock"
            sock.unlink(missing_ok=True)
            model, *args = SERVERS[n]
            if model == "chat.gguf" and (MODELS / DRAFT).exists():  # made for this model only
                args += ["-md", str(MODELS / DRAFT), "--spec-type", "draft-mtp", "--spec-draft-n-max", "3"]
            p = subprocess.Popen([exe, "-m", str(MODELS / model), "--host", str(sock), *COMMON, *args],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.procs[n] = p
        atexit.register(self.close)
        for n in names:
            self._wait(n)

    def _reap(self, n):
        """Kill our own orphan from a crash. We hold the single-instance lock, so whatever still uses our socket is one.
        (pgrep, not ps: ps is setuid and the sandbox refuses to run it.)"""
        r = subprocess.run(["pgrep", "-f", f"llama-server .*{re.escape(str(RUN / n))}[.]sock"], capture_output=True, text=True)
        for pid in map(int, r.stdout.split()):
            os.kill(pid, signal.SIGTERM)

    def _wait(self, n):
        for _ in range(600):
            if self.procs[n].poll() is not None:
                raise RuntimeError(f"{n} model failed to start. Run ./setup.sh first.")
            try:
                c = UnixHTTP(RUN / f"{n}.sock", 5)
                c.request("GET", "/health")
                if c.getresponse().status == 200:
                    return
            except OSError:
                pass
            time.sleep(0.1)
        raise RuntimeError(f"{n} model did not become ready")

    def close(self):
        for p in self.procs.values():
            p.terminate()
        for p in self.procs.values():
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()

    def _post(self, n, path, body):
        c = UnixHTTP(RUN / f"{n}.sock")
        if n == "chat":
            self.line = c
        c.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        r = c.getresponse()
        if r.status != 200:
            raise RuntimeError(f"{n}: {r.read().decode(errors='replace')[:300]}")
        return c, r

    def _once(self, query, texts, work):
        """The same texts come back within a question and in the next one: work out only the new ones."""
        have = {t: self.known.get((query, t)) for t in texts}
        if new := [t for t, v in have.items() if v is None]:
            have.update(zip(new, work(new)))
            self.known.update(((query, t), have[t]) for t in new)
            for old in list(self.known)[:-REMEMBER]:
                self.known.pop(old, None)
        return [have[t] for t in texts]

    def embed(self, texts):
        return self._once(None, texts, self._embed)

    def rerank(self, query, texts):
        return self._once(query, texts, lambda new: self._rerank(query, new))

    def _embed(self, texts):
        c, r = self._post("embed", "/v1/embeddings", {"input": texts})
        data = json.load(r)["data"]
        c.close()
        return [np.array(d["embedding"], np.float32) for d in sorted(data, key=lambda d: d["index"])]

    def _rerank(self, query, texts):
        c, r = self._post("rerank", "/v1/rerank", {"query": query, "documents": texts})
        out = [0.0] * len(texts)
        for x in json.load(r)["results"]:
            out[x["index"]] = x["relevance_score"]
        c.close()
        return out

    def hurry(self):
        """A real request is here: drop whatever is being read ahead. What was read so far stays read."""
        self.turn += 1
        if self.early and self.line and self.line.sock:
            try:
                self.line.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # just finished

    def chat(self, messages, max_tokens=700, think=False, slot=1, early=None, **kw):
        """early: the turn this belongs to, for reading ahead; it gives way as soon as another turn begins.
        Yields text deltas; the generator's return value is the complete message (with tool_calls)."""
        kw["chat_template_kwargs"] = {"enable_thinking": think}
        body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0, "stream": True,
                "cache_prompt": True, "id_slot": slot, **kw}  # slot 0 keeps the Ask instructions warm
        text, calls = [], {}
        if early is None:
            self.hurry()
        with self.lock:  # one generation at a time keeps the Mac responsive
            self.early = early is not None
            if self.early and early != self.turn:
                return
            c, r = self._post("chat", "/v1/chat/completions", body)
            try:
                for line in r:
                    if not line.startswith(b"data: ") or b"[DONE]" in line:
                        continue
                    ev = json.loads(line[6:])
                    if "error" in ev:
                        raise RuntimeError(str(ev["error"])[:300])
                    self.timings = ev.get("timings", getattr(self, "timings", None))
                    if not ev.get("choices"):
                        continue
                    d = ev["choices"][0].get("delta", {})
                    for tc in d.get("tool_calls") or []:
                        cur = calls.setdefault(tc["index"], {"id": "", "type": "function",
                                                             "function": {"name": "", "arguments": ""}})
                        cur["id"] = tc.get("id") or cur["id"] or f"call_{tc['index']}"
                        for k in ("name", "arguments"):
                            cur["function"][k] += tc.get("function", {}).get(k) or ""
                    if d.get("content"):
                        text.append(d["content"])
                        yield d["content"]
            finally:
                c.close()  # closing early cancels generation in the server
        msg = {"role": "assistant", "content": "".join(text)}
        if calls:
            msg["tool_calls"] = list(calls.values())
        return msg

    def ask(self, prompt, max_tokens=200, **kw):
        return "".join(self.chat([{"role": "user", "content": prompt}], max_tokens, **kw)).strip()
