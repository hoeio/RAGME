"""Check the eval sets against the corpus. Usage: .venv/bin/python eval/validate.py
Prints ids only, never question text, so it is safe to run on the held-out set."""
import difflib, json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ragme import index as I

EV = ROOT / "eval"
HANGUL = re.compile("[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7ff]")
squash = lambda s: re.sub(r"\s+", "", I.nfc(str(s))).lower()
flat = lambda s: re.sub(r"\s+", " ", str(s).replace(",", "").replace("**", "")).lower()
met = lambda must, text: [any(flat(a) in flat(text) for a in g) for g in must]
errors = []
err = lambda *a: errors.append(" ".join(map(str, a)))


def covers(hit, ev):  # same test as eval/run.py
    if hit["name"] != I.nfc(ev["doc"]): return False
    q, t = squash(ev["quote"]).replace("|", ""), squash(hit["text"] + hit["heading"]).replace("|", "")
    return q in t or any(q[i:i + len(q) // 2] in t for i in range(0, len(q) // 2 + 1, 3) if len(q) > 30)


chunks, corpus = [], ""
for p in sorted((EV / "corpus").iterdir()):
    try:
        parts = I.parse(p)
    except Exception as e:
        err("corpus", p.name, "does not parse:", e); continue
    chunks += [{"name": I.nfc(p.name), "heading": h, "text": t} for h, _, t in I.chunk(parts)]
    corpus += "\n" + "\n".join(t for _, t in parts)
names = {c["name"] for c in chunks}
is_groups = lambda m: isinstance(m, list) and all(isinstance(g, list) and g and all(isinstance(a, str) and a.strip() for a in g) for g in m)


def load(folder, f, split, keys):
    path = EV / folder / f
    if not path.exists():
        err("missing", path.relative_to(EV)); return []
    rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    for r in rows:
        if set(r) != keys: err(r.get("id"), "keys", sorted(set(r) ^ keys))
        if r.get("split") != split: err(r.get("id"), "split")
    ids = [r.get("id") for r in rows]
    if len(set(ids)) != len(ids): err(folder or "dev", f, "duplicate ids")
    return rows


def questions(rows):
    for r in rows:
        i = r["id"]
        if r["type"] not in ("fact", "comprehension", "unanswerable"): err(i, "type")
        if r["type"] == "unanswerable":
            if r["must"] or r["evidence"]: err(i, "unanswerable item has must or evidence")
            continue
        if not r["must"] or not is_groups(r["must"]): err(i, "must is empty or malformed"); continue
        if not all(met(r["must"], r["answer"])): err(i, "the gold answer does not satisfy its own must")
        if not r["evidence"]: err(i, "no evidence")
        for e in r["evidence"]:
            if set(e) - {"doc", "quote", "alt", "group"} or not {"doc", "quote"} <= set(e): err(i, "evidence keys")
            elif e["doc"] not in names: err(i, "evidence file does not exist:", e["doc"])
            elif not any(covers(c, e) for c in chunks): err(i, "evidence quote not found in", e["doc"])


def doctasks(rows):
    for r in rows:
        if not r["must"] or not is_groups(r["must"]): err(r["id"], "must is empty or malformed")
        for n, ok in enumerate(met(r["must"], corpus)):
            if not ok: err(r["id"], f"must group {n} is not in any document")


def agenttasks(rows):
    for r in rows:
        i, x = r["id"], r["expect"]
        if set(x) - {"event", "email", "file", "moved", "deleted", "answer_must", "unchanged"}: err(i, "expect keys")
        for n in x.get("deleted", []) + [m["from"] for m in x.get("moved", [])]:
            if n not in names: err(i, "file does not exist:", n)
        for m in x.get("moved", []):
            if Path(m["to"]).suffix != Path(m["from"]).suffix or (EV / "corpus" / m["to"]).exists(): err(i, "bad move target")
        if "email" in x and x["email"]["to"].lower() not in (corpus + r["instruction"]).lower(): err(i, "address is in no document")
        if "event" in x and not re.fullmatch(r"20\d\d-\d\d-\d\dT\d\d:\d\d", x["event"]["start"]): err(i, "event start format")
        if "file" in x and x["file"].get("ext") not in (".docx", ".md", ".txt", ".csv"): err(i, "file ext")
        groups = [g for k in ("email", "file") for g in x.get(k, {}).get("must", [])] + x.get("event", {}).get("title_must", []) + x.get("answer_must", [])
        if not is_groups(groups): err(i, "must is malformed")
        if not any(k in x for k in ("event", "email", "file", "moved", "deleted", "answer_must")): err(i, "nothing is checked")


Q = {"id", "type", "split", "q", "answer", "must", "evidence"}
D = {"id", "split", "instruction", "must"}
T = {"id", "split", "instruction", "expect"}
sets = {s: (load(f, "questions.jsonl", s, Q), load(f, "doctasks.jsonl", s, D), load(f, "agenttasks.jsonl", s, T)) for s, f in (("dev", ""), ("heldout", "heldout"))}
for q, d, t in sets.values():
    questions(q); doctasks(d); agenttasks(t)

hq, hd, ht = sets["heldout"]
count = lambda k: sum(r["type"] == k for r in hq)
if (len(hq), count("fact"), count("comprehension"), count("unanswerable"), len(hd), len(ht)) != (120, 45, 45, 30, 10, 20):
    err("heldout counts", len(hq), count("fact"), count("comprehension"), count("unanswerable"), len(hd), len(ht))
for rows, pat in ((hq, r"h-q\d{3}"), (hd, r"h-doc\d{2}"), (ht, r"h-task\d{2}")):
    for r in rows:
        if not re.fullmatch(pat, r["id"]): err(r["id"], "id format")

# the same or nearly the same wording in two items, within a set or between dev and heldout
norm = lambda s: " ".join(re.findall(r"[a-z0-9]+", s.lower()))
for k in range(3):
    items = [(r["id"], norm(r.get("q") or r["instruction"])) for s in sets.values() for r in s[k]]
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            if difflib.SequenceMatcher(None, items[a][1], items[b][1]).ratio() > 0.85: err("near-duplicate", items[a][0], items[b][0])

for p in sorted(EV.rglob("*")):
    if p.is_file() and "__pycache__" not in p.parts:
        try:
            text = "\n".join(t for _, t in I.parse(p)) if p.suffix.lower() in I.KINDS - I.LEGACY and "corpus" in p.parts else p.read_text(errors="ignore")
        except Exception as e:
            err("unreadable", p.relative_to(EV), e); continue
        if HANGUL.search(I.nfc(text) + I.nfc(str(p.relative_to(EV)))): err("Hangul in", p.relative_to(EV))

print("corpus:", len(names), "documents,", len(chunks), "passages")
for s, (q, d, t) in sets.items():
    print(f"{s}: {len(q)} questions ({', '.join(f'{sum(r['type'] == k for r in q)} {k}' for k in ('fact', 'comprehension', 'unanswerable'))}), {len(d)} doc tasks, {len(t)} agent tasks")
print("\n".join(errors) if errors else "OK: no problems found")
sys.exit(bool(errors))
