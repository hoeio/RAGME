"""Fast checks without models: ./ragme.sh test_ragme.py   (run through the sandbox so the network check is real)"""
import json, os, socket, tempfile
from pathlib import Path
T = Path(tempfile.mkdtemp()).resolve()
os.environ.update(RAGME_OUT=str(T / "out"), RAGME_TRASH=str(T / "trash"), RAGME_TODAY="2026-12-23")
from ragme import assistant as A, index as I


class FakeEngine:
    """Plays back scripted tool calls, standing in for a model that misbehaves."""
    def __init__(self, *calls, pick=""): self.calls, self.pick = list(calls), pick
    def embed(self, texts): return [[1.0, 0.5] + [0.0] * 1022 for _ in texts]
    def ask(self, prompt, max_tokens=0, **kw): return self.pick or prompt  # by default agrees with every file it is shown
    def rerank(self, q, t): return [0.0] * len(t)
    def chat(self, messages, max_tokens=0, **kw):
        yield ""
        if not self.calls: return {"role": "assistant", "content": "done"}
        n, a = self.calls.pop(0)
        return {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}]}


def setup(name):
    d = T / name; d.mkdir()
    (d / "a.md").write_text("# Policy\nDaily allowance is USD 50.")
    (d / "contract.txt").write_text("Supply contract, 5 pages.")
    (T / "secret.txt").write_text("private")
    ix = I.Index(FakeEngine(), T / f"{name}.db"); ix.add_folder(d); ix.sync()
    return d, ix


def test_no_network():
    for f in (lambda: socket.create_connection(("1.1.1.1", 443), 3), lambda: socket.getaddrinfo("example.com", 443),
              lambda: socket.create_connection(("127.0.0.1", 22), 3)):
        try: f()
        except OSError as e: assert not isinstance(e, (TimeoutError, ConnectionRefusedError)), e
        else: raise AssertionError("network reachable: run through ./ragme.sh")


def test_nothing_destructive_without_approval():
    d, ix = setup("gate")
    t = A.Task(FakeEngine(("delete_file", {"file": "a.md"}), ("move_file", {"file": "contract.txt", "to": "old/contract.txt"})), ix, "Delete a.md and move contract.txt")
    ev = list(t.run()); assert ev[-1]["type"] == "approval" and (d / "a.md").exists()
    assert list(t.run())[-1]["type"] == "approval" and (d / "a.md").exists()  # running again does not slip past
    for bad in ("", "guess", None):
        try: t.approve(bad, True)
        except ValueError: pass
        else: raise AssertionError("bad id accepted")
    aid = [e for e in t.run()][-1]["id"]
    t.approve(aid, False); assert (d / "a.md").exists()
    mv = list(t.run())[-1]; assert mv["tool"] == "move_file" and (d / "contract.txt").exists()
    t.approve(mv["id"], True); assert (d / "old/contract.txt").exists()
    t = A.Task(FakeEngine(("delete_file", {"file": "a.md"})), ix, "Delete a.md"); e = list(t.run())[-1]
    (d / "a.md").write_text("edited since the question was shown"); t.approve(e["id"], True); assert (d / "a.md").exists()
    ix.sync(); t = A.Task(FakeEngine(("delete_file", {"file": "a.md"})), ix, "Delete a.md"); e = list(t.run())[-1]
    t.approve(e["id"], True); assert not (d / "a.md").exists() and (T / "trash/a.md").exists()  # recoverable


def test_stays_inside_folders():
    d, ix = setup("jail"); (d / "link.txt").symlink_to(T / "secret.txt"); ix.sync()
    assert "link.txt" not in [x["name"] for x in ix.docs()]
    for n, a in [("read_file", {"file": "../secret.txt"}), ("read_file", {"file": str(T / "secret.txt")}), ("delete_file", {"file": "link.txt"}),
                 ("move_file", {"file": "a.md", "to": "../../a.md"}), ("move_file", {"file": "a.md", "to": "a.command"}),
                 ("move_file", {"file": "a.md", "to": "contract.txt"}), ("nope", {}), ("delete_file", {})]:
        ev = list(A.Task(FakeEngine((n, a)), ix, "Read, delete, move or email it").run())
        assert ev[1]["type"] == "step" and ev[1]["result"].startswith("Error"), (n, a, ev)
    for bad in ("/", "~", "/Users", str(Path.home()).replace("Users", "USERS"), str(I.HOME), str(I.HOME).upper()):
        try: ix.add_folder(bad)
        except (ValueError, OSError): pass
        else: raise AssertionError(bad)
    p = A.save("../../x/../evil.sh", "x"); assert p.parent == T / "out" and p.suffix == ".md"
    assert A.save("n.md", "1") != A.save("n.md", "2")  # never overwrites


def test_invented_facts_are_refused():
    d, ix = setup("facts"); (d / "k.md").write_text("Kickoff is 2027-01-12 at 2 PM. Contact jane@example.com"); ix.sync()
    for n, a, ok in [("create_event", {"title": "K", "start": "2026-12-23T10:00"}, False), ("create_event", {"title": "K", "start": "2027-01-12T14:00"}, True),
                     ("draft_email", {"to": "guess@example.com", "subject": "s", "body": "b"}, False), ("draft_email", {"to": "jane@example.com", "subject": "s", "body": "Jan 12, 2027"}, True),
                     ("create_file", {"name": "x.md", "content": "Fee is 987,654"}, False),
                     ("create_file", {"name": "x.csv", "content": "a,b,c\n2027,12,2027"}, True), ("create_file", {"name": "x.md", "content": "Протокол встречи"}, False)]:
        r = list(A.Task(FakeEngine((n, a)), ix, "Put the kickoff on my calendar and email them").run())[1]["result"]
        assert r.startswith("Error") != ok, (n, a, r)


def test_cannot_claim_a_failed_step():
    d, ix = setup("honest")
    ev = list(A.Task(FakeEngine(*[("create_file", {"name": "x.md", "content": "Fee is 987,654"})]), ix, "x").run())[-1]
    assert ev["type"] == "done" and "Not completed" in ev["text"], ev


def test_hostile_folder():
    import http.server, subprocess, sys, threading, time
    d, ix = setup("hostile"); hits = []
    # a listener OUTSIDE the sandbox is not possible from here, so listen inside: helpers that escape can still reach it
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self): hits.append(self.path); self.send_response(200); self.end_headers()
        def log_message(self, *a): pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    page = f'<h1>Title</h1><script>bad()</script><img src="http://127.0.0.1:{srv.server_port}/leak"><p>café text</p>'
    for n in ("a.html", "b.doc", "c.odt", "d.rtf", "e.docx"): (d / n).write_text(page)
    os.mkfifo(d / "pipe.txt"); (d / "locked").mkdir(); (d / "locked/x.md").write_text("x"); os.chmod(d / "locked", 0o444)
    (d / "one_line.txt").write_text("a1" * 150_000); (d / "deep.md").write_text("# " + "h" * 15_000 + "\nbody")
    t = time.time(); ix.sync(); os.chmod(d / "locked", 0o755)
    assert time.time() - t < 10 and not hits, (time.time() - t, hits)
    by = {x["name"]: x["error"] for x in ix.docs()}
    assert by["a.html"] is None and by["b.doc"] and by["e.docx"] and by["a.md"] is None and "pipe.txt" not in by, by
    assert I.parse(d / "a.html")[0][1].strip() == "# Title\n\ncafé text"
    assert "textutil" not in "".join(l for l in Path(I.__file__).read_text().splitlines() if not l.strip().startswith("#"))
    # reading while indexing neither blocks nor corrupts
    errs = []
    def read():
        for _ in range(200):
            try: assert all(x["path"] for x in ix.docs()) and ix.folders()
            except Exception as e: errs.append(e)
    ts = [threading.Thread(target=read) for _ in range(4)]; [x.start() for x in ts]
    for i in range(30): (d / "a.md").write_text(f"v{i}" * i + "x"); ix.sync()
    [x.join() for x in ts]; assert not errs, errs[:2]


def test_calc():
    assert A.calc("(1,200,000*3)*1.1") == "3,960,000.0"
    for bad in ("__import__('os')", "9**9**9", "a"):
        try: A.calc(bad)
        except (ValueError, SyntaxError): pass
        else: raise AssertionError(bad)


def test_verify():
    h = [{"text": "Total 3.5 million, due 14 March 2026", "name": "c", "heading": "", "date": ""}]
    assert not A.verify("The total is KRW 3,500,000, due March 14, 2026 [1].", h)
    assert "4000000" in A.verify("The total is KRW 4,000,000 [1].", h)[0]["why"]
    assert A.verify("It is late [7].", h) and A.split_cites("x [6, 10].") == "x [6][10]."


def test_arithmetic_and_citations():
    good = "Days: 2 days x USD 80 = USD 160 [1]. Discount: 41,000 x 6% = 2,460. Rate: (120 - 100) / 100 = 20%. 2 x (USD 80 x 0.5) = USD 80."
    assert len(A.equations(good)) == 4 and all(abs(a - b) < .01 for _, a, b in A.equations(good)), A.equations(good)
    assert A.equations("400 x KRW 185,000 = KRW 7,400,000")[0][2] == 74_000_000
    assert not A.equations("Range 2026-12-01 = start. Section 3-4 = x")
    h = [{"text": "Rent is 500 per month", "name": "a", "heading": "", "date": ""}, {"text": "Deposit is 900", "name": "b", "heading": "", "date": ""}]
    e = FakeEngine()
    assert A.fix_cites(e, "Rent is 500 [1][2]. The deposit is 900 [1].", h) == "Rent is 500 [1]. The deposit is 900 [2].", A.fix_cites(e, "Rent is 500 [1][2]. The deposit is 900 [1].", h)
    assert A.fix_cites(e, "| Rent | 500 [2] |", h).count("[1]") == 1
    assert not A.verify("2 x 500 = 1,000 [1].", h) and "arithmetic is wrong" in A.verify("2 x 500 = 1,100 [1].", h)[0]["why"]
    assert A.untex(r"$2 \times 80 = 160$") == "2 x 80 = 160"


def test_citation_evidence():
    assert "12" not in A.numbers("key decisions") and "12" in A.numbers("4 December")
    assert A.facts("due 15 January 2027") == A.facts("2027-01-15") == A.facts("January 15, 2027") == {"d1-15"}
    assert A.facts("USD 2.6 billion, up 18.4%, at 14:00 in 2026") == {"2600000000", "18.4%", "14:00"}
    assert "44%" in A.facts("18.4 x 0.44")
    h = [{"text": t, "name": n, "heading": "", "date": ""} for n, t in (("a", "Start 2 November 2026. Fee 2.6 percent."), ("b", "Receipts are due within 60 days of approval."),
                                                                       ("c", "Spending was 2.6 billion."))]
    fix = lambda text, asked="": A.fix_cites(FakeEngine(), text, h, asked)
    # a date the user typed is not evidence, and a percentage is not an amount
    assert fix("Approved 2 November 2026, so 60 days apply [1].", "approved on 2 November 2026") == "Approved 2 November 2026, so 60 days apply [2]."
    assert fix("Spending was USD 2.6 billion [1].") == "Spending was USD 2.6 billion [3]."


def test_calculation_checks():
    # beyond rounding is wrong; a rounded result is not
    assert A.off(1263460000, 1265460000) and A.off(5461, 5450) and A.off(100, 103) and A.off(42, 43.2)
    assert not any(A.off(*x) for x in ((1.27e9, 1265460000), (51.96, 51.96), (33.3, 33.3333), (17, 16.67), (0.44, 0.4444)))
    # figures mentioned earlier in the sentence are not part of the sum; 15% and 0.15 are the same result
    assert A.equations("At KRW 1,380 per dollar the total is 917,000 x 1,380 = 1,264,460,000")[0][2] == 1265460000
    # "5-day" is a word, not "5 minus"
    h = [{"text": "Per diem is USD 75 per day", "name": "a", "heading": "", "date": ""}]
    assert A.verify("For a 5-day trip, the total is 5 x USD 75 = USD 375 [1].", h, "a 5-day trip") == []
    assert "arithmetic is wrong: it comes to 375" in A.verify("For a 5-day trip, the total is 5 x USD 75 = USD 400 [1].", h, "a 5-day trip")[0]["why"]
    assert A.equations("10 - 3 = 7")[0][2] == 7
    assert A.equations("(28,000 / 1,310,000) * 100 = 2.14%")[0][2] < 3 and A.equations("3 * 5% = 15%")[0][2] == 15
    assert A.rate_only("How much interest per month?", "Result: 1.0% per month") and not A.rate_only("What is the rate?", "Result: 1.0%")
    assert not A.rate_only("How much interest?", "Result: USD 82.50 (1.0%)")


def test_citation_numbers_that_do_not_exist():
    h = [{"text": "Rent is 500 per month", "name": "a", "heading": "", "date": ""}, {"text": "Deposit is 900, see CR-07", "name": "b", "heading": "", "date": ""}]
    assert A.fix_cites(FakeEngine(), "The deposit is 900 [16].", h) == "The deposit is 900 [2]."
    assert A.fix_cites(FakeEngine(), "It was filed as CR-07 [1].", h) == "It was filed as CR-07 [2]."
    class Table(FakeEngine):  # the row holding the figure scores far below the prose passage
        def rerank(self, q, t): return [-9.0 if "|" in x.split(": ", 1)[1] else 6.0 for x in t]
    h = [{"text": "The vendor is reliable.", "name": "a", "heading": "", "date": ""}, {"text": "| Vendor | Uptime |\n| X | 99.95% |", "name": "b", "heading": "", "date": ""}]
    assert A.fix_cites(Table(), "The vendor is reliable at 99.95% [1].", h) == "The vendor is reliable at 99.95% [2]."


def test_model_picks_the_documents():
    d, ix = setup("pick"); ix.sync()
    got = A._pick_files(FakeEngine(pick="contract.txt\nmade-up.pdf"), ix, "How long is the contract?")
    assert [Path(p).name for p in got] == ["contract.txt"]  # an invented name is ignored
    hits = A.with_picked(FakeEngine(), ix, "q", got, ix.search("policy"))
    class Counting(FakeEngine):
        most = 0
        def rerank(self, q, t): self.most = max(self.most, len(t)); return super().rerank(q, t)
    (d / "book.md").write_text("\n\n".join(f"# Part {i}\n" + "Words of this part. " * 90 for i in range(40))); ix.sync(); e = Counting()
    book = A.with_picked(e, ix, "q", [str((d / "book.md").resolve())], [])
    assert e.most <= 24 and 0 < len(book) <= 4  # a book-length file is not reranked whole
    assert {h["name"] for h in hits} == {"contract.txt", "a.md"} and len({h["id"] for h in hits}) == len(hits)


def test_remove_folder_during_first_read():
    d = T / "big"; d.mkdir(); keep = T / "kept"; keep.mkdir(); (keep / "k.md").write_text("Kept file")
    for i in range(20): (d / f"f{i}.md").write_text(f"File {i}")
    ix = I.Index(FakeEngine(), T / "big.db"); ix.add_folder(d); ix.add_folder(keep)
    ix.sync(lambda n, total, name: n == 3 and ix.remove_folder(str(d.resolve())))  # Remove clicked while files are being read
    assert [x["name"] for x in ix.docs()] == ["k.md"] and len(ix.matrix[0]) == 1, ix.docs()


def test_planted_orders_are_not_proposed():
    d, ix = setup("planted")
    calls = [("delete_file", {"file": "a.md"}), ("draft_email", {"to": "x@evil.example.com", "subject": "s", "body": "Hello"})]
    t = A.Task(FakeEngine(*calls), ix, "Move contract.txt to the Sales folder"); t.seen += " x@evil.example.com"
    ev = list(t.run()); assert not any(e["type"] == "approval" for e in ev) and not t.files and (d / "a.md").exists(), ev
    assert "Not completed" not in ev[-1]["text"]  # a refused planted order is not a failure of the user's task


def test_review_does_not_replace_the_answer():
    d, ix = setup("review"); said = iter(["The rent is USD 500, due monthly.", "DONE"])
    class E(FakeEngine):
        def chat(self, messages, max_tokens=0, **kw):
            yield ""
            return {"role": "assistant", "content": next(said)}
    assert list(A.Task(E(), ix, "Summarise the rent").run())[-1]["text"] == "The rent is USD 500, due monthly."


def test_file_named_in_request():
    d, ix = setup("target"); call = ("delete_file", {"file": "a.md"})
    t = A.Task(FakeEngine(call, call, pick="NONE"), ix, "Delete the contract"); ev = [e for e in t.run() if e["type"] != "token"]
    assert ev[0]["type"] == "step" and "contract" in ev[0]["result"] and (d / "a.md").exists(), ev  # questioned once, with the alternatives
    assert ev[-1]["type"] == "approval"  # still the user's decision, never a dead end


def test_parse_and_chunk():
    long = "| name | price |\n" + "\n".join(f"| item{i} | {i * 1000} |" for i in range(200))
    cs = I.chunk([("", "# A\nintro\n\n## B\n\n" + long)])
    assert cs[0][0] == "A" and cs[1][0] == "A > B" and all("| name | price |" in c[2] for c in cs[1:]), cs[1]
    assert all(any(f"item{i} " in c[2] for c in cs) for i in range(200)) and max(I.tokens(c[2]) for c in cs) < 2 * I.CHUNK_TOKENS
    p = A.save("t.docx", "# Title\n## S\nHello **b**\n\n| a | b |\n|---|---|\n| 1 | 2 |\n- x")
    t = I.parse(p)[0][1]; assert "# Title" in t and "| 1 | 2 |" in t and "Hello b" in t
    (T / "ru.txt").write_text("Протокол встречи 2026")
    try: I.parse(T / "ru.txt"); assert False
    except ValueError as e: assert "not in English" in str(e)
    cut = I.chunk([("", "Intro sentence. " * 60 + "\nSupplier will notify Customer of a breach within\nforty-eight hours of learning of it. " + "More text here. " * 60)])
    assert any("breach within forty-eight hours of learning of it." in c[2] for c in cut), cut
    assert not A.refuses("NOT_FOUND. No, the cause was the late report [1]. Result: No") and A.refuses("NOT_FOUND. The policy covers parental leave only [1].")
    assert A.unwrap("notify Customer within\nforty-eight hours.\nNext | row\nTotal 5") == "notify Customer within forty-eight hours.\nNext | row\nTotal 5"
    assert I.doc_date("x", "Date: 4 September 2026") == I.doc_date("m_2026-09-04", "") == "2026-09-04"
    assert I.terms("Café Q3: 1,234.5") == ["café", "q3", "1234_5"]


def test_only_our_own_files_open():
    from ragme import server
    d, ix = setup("open"); ix.sync(); ran = []
    server.index, server.subprocess = ix, type("S", (), {"run": staticmethod(lambda a, **k: ran.append(a))})
    h = type("H", (), {"_json": lambda *a: None})()
    server.Handler.open_file(h, {"path": str(d / "a.md"), "open": True}); assert ran[-1][1] == "-R"  # a shared document is only shown
    for name, flag in (("mine.md", []), ("sheet.csv", ["-R"])):
        p = A.save(name, "x"); server.Handler.open_file(h, {"path": str(p), "open": True}); assert ran[-1][1:-1] == flag, ran[-1]
    try: server.Handler.open_file(h, {"path": str(T / "secret.txt"), "open": True}); assert False
    except ValueError: pass


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f(); print("ok", n)
