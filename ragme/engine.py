"""Local model processes, reached only over Unix sockets (no TCP port is opened)."""
import fcntl, http.client, json, os, re, socket, threading, time
from pathlib import Path
import numpy as np

HOME = Path(os.environ.get("RAGME_HOME", Path.home() / ".ragme")).resolve()
RUN = HOME / "run"
REMEMBER = 8192  # vectors and scores kept in memory, about 40 MB
# What a chat model reads as the start of a system message or a tool's answer, whoever wrote it. All of Gemma's have one of these forms.
MARK = re.compile(r"<(?=\|)|\|(?=>)|<(?=/?(?:bos|eos|pad|unk|mask|start_of_turn|end_of_turn)>)", re.I)


def inert(text):
    """The same words, with every control mark broken so that the model sees plain letters."""
    return MARK.sub(lambda m: m[0] + " ", text)


def outside(op, data=b"", **args):
    """Ask the launcher for one of the few things this process may not do itself."""
    with socket.socket(socket.AF_UNIX) as c:
        c.connect(os.environ["RAGME_LAUNCH"])
        c.sendall(json.dumps({"op": op, "size": len(data), **args}).encode() + b"\n" + data)
        with c.makefile("rb") as f:
            out = f.read()
    if not out:
        raise ConnectionError("RAGME's launcher has stopped. Open RAGME again.")
    if out[:1] != b"+":
        raise ValueError(out[1:].decode(errors="replace")[:300])
    return out[1:]


class UnixHTTP(http.client.HTTPConnection):
    def __init__(self, path, timeout=600):
        super().__init__("localhost", timeout=timeout)
        self.path_ = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path_)


class Engine:
    cut = False  # the last reply ended at its length limit

    def __init__(self, names=("chat", "embed", "rerank")):
        self.lock, self.known = threading.Lock(), {}
        self.turn, self.early, self.line = 0, False, None  # see hurry()
        RUN.mkdir(parents=True, exist_ok=True)
        os.chmod(HOME, 0o700)
        self.lockfile = open(RUN / "lock", "w")
        try:
            fcntl.flock(self.lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("RAGME is already running.") from None
        self.pids = json.loads(outside("start", names=list(names)))
        for n in names:
            self._wait(n)

    def _wait(self, n):
        for _ in range(600):
            try:
                c = UnixHTTP(RUN / f"{n}.sock", 5)
                c.request("GET", "/health")
                if c.getresponse().status == 200:
                    return
            except OSError:
                pass
            time.sleep(0.1)
        raise RuntimeError(f"{n} model failed to start. Run ./setup.sh first.")

    def _post(self, n, path, body):
        c = UnixHTTP(RUN / f"{n}.sock")
        if n == "chat" and path != "/tokenize":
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

    def wake(self):
        """Load what the engines dropped while idle, all at once. Counting tokens needs the model, but leaves what it has read alone."""
        def one(n):
            try:
                self._post(n, "/tokenize", {"content": "a"})[0].close()
            except (OSError, http.client.HTTPException, RuntimeError):
                pass  # the request itself will tell
        for n in self.pids:
            threading.Thread(target=one, args=(n,), daemon=True).start()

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
        messages = [{**m, "content": inert(m["content"]), **({"tool_calls": json.loads(inert(json.dumps(m["tool_calls"])))} if m.get("tool_calls") else {})} for m in messages]
        body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0, "stream": True,
                "cache_prompt": True, "id_slot": slot, **kw}  # slot 0 keeps the Ask instructions warm
        text, calls = [], {}
        if early is None:
            self.hurry()
        with self.lock:  # one generation at a time keeps the Mac responsive
            self.early = early is not None
            self.cut = self.cut and self.early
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
                    if early is None and (why := ev["choices"][0].get("finish_reason")):
                        self.cut = why == "length"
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
