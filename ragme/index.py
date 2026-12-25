"""Read files -> chunks -> SQLite (keyword + vectors) -> hybrid search with reranking."""
import copy, csv, io, json, os, re, sqlite3, stat, struct, subprocess, threading, unicodedata, zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
import numpy as np
from . import legacy
from .engine import HOME

TEXT = {".md", ".txt", ".eml", ".log"}
HTML = {".html", ".htm"}
LEGACY = {".doc", ".rtf", ".ppt", ".xls"}
KINDS = TEXT | HTML | LEGACY | {".csv", ".tsv", ".docx", ".pdf", ".xlsx", ".pptx", ".odt"}
MAX_BYTES, MAX_UNZIP = 50_000_000, 60_000_000
CHUNK_TOKENS = 230
DIM = 1024
DENSE = 10  # passages the vector search hands to the reranker
foreign = lambda s: (n := sum(map(str.isalpha, s))) > 0 and sum(c.isalpha() and c > "\u024f" for c in s) > 0.3 * n  # mostly not Latin script
nfc = lambda s: unicodedata.normalize("NFC", s)  # macOS file names are NFD: accented letters would not match otherwise


# ---------- parsing: every parser returns [(page_or_sheet_label, text)] ----------
def _rows(rows):
    return "\n".join("| " + " | ".join(("" if c is None else str(c)).replace("\n", " ").strip() for c in r) + " |"
                     for r in rows if any(c not in (None, "") for c in r))


def _docx(path):
    from docx import Document
    from docx.table import Table
    out = []
    for el in Document(path).iter_inner_content():
        if isinstance(el, Table):
            out.append(_rows([c.text for c in r.cells] for r in el.rows))
        elif el.text.strip():
            m = re.match(r"Heading ?(\d)|Title", el.style.name or "")
            out.append(("#" * int(m[1] or 1) + " " if m else "") + el.text)
    return [("", "\n\n".join(out))]


def _pdf(path):
    import pypdfium2 as pdfium
    with legacy.PDFIUM:
        pdf = pdfium.PdfDocument(path)
    try:
        with legacy.PDFIUM:
            pages = list(pdf)
            out = [(f"p.{i + 1}", p.get_textpage().get_text_range().replace("\r\n", "\n")) for i, p in enumerate(pages)]
            # a page with a picture and next to no text is a scan, perhaps with a stamp or page number typed over it
            scans = [i for i, (_, t) in enumerate(out) if len(t.strip()) < 40 and any(True for _ in pages[i].get_objects([pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=3))]
        try:
            texts = legacy.recognise([pages[i] for i in scans])
        except (ValueError, OSError, subprocess.SubprocessError):
            if not any(t.strip() for _, t in out):
                raise ValueError("a scan, and text recognition failed on this Mac") from None
            texts = ["This page is a picture. RAGME could not read it."] * len(scans)  # the other pages still count
        for i, t in zip(scans, texts):
            if len(t) > len(out[i][1].strip()):
                out[i] = f"p.{i + 1}, scan", t
        return out
    finally:
        with legacy.PDFIUM:
            pdf.close()


def _xlsx(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        return _sheets((ws.title, ws.iter_rows(values_only=True)) for ws in wb)
    finally:
        wb.close()


def _sheets(sheets):
    return [("", f"# {name}\n\n{t}") for name, rows in sheets if (t := _rows(rows))]  # as a heading, the sheet name is searchable


def _zipxml(path, pattern, label):  # zipped XML: .pptx has <*:t> text runs inside <*:p>
    out = []
    with zipfile.ZipFile(path) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(pattern, n)),
                       key=lambda n: int((re.search(r"(\d+)\.xml", n) or [0, 0])[1]))
        for i, n in enumerate(names):
            odt = n == "content.xml"  # OpenDocument puts text directly in <p>/<h>, slides in <t> runs
            paras = ["".join(p.itertext() if odt else (t.text or "" for t in p.iter() if t.tag.endswith("}t")))
                     for p in ET.fromstring(z.read(n)).iter() if p.tag.endswith(("}p", "}h") if odt else "}p")]
            out.append((f"{label} {i + 1}", "\n".join(filter(None, paras))))
    return out


class _Html(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "table", "section"}

    def __init__(self, text):
        super().__init__()
        self.out, self.skip = [], 0
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ("script", "style")
        if tag in self.BLOCK:
            self.out.append("\n\n" + ("#" * int(tag[1]) + " " if re.fullmatch("h[1-4]", tag) else ""))
        elif tag in ("td", "th"):
            self.out.append(" | ")

    def handle_endtag(self, tag):
        self.skip -= tag in ("script", "style") and self.skip > 0

    def handle_data(self, d):
        if not self.skip:
            self.out.append(re.sub(r"\s+", " ", d))


def _decode(b):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass


def parse(path):
    path, ext = Path(path), Path(path).suffix.lower()
    st = path.stat()
    if st.st_flags & 0x40000000:  # SF_DATALESS: opening it would trigger a download
        raise ValueError("only in iCloud: download it in Finder first")
    if st.st_size > MAX_BYTES:
        raise ValueError("file is larger than 50 MB")
    if ext in {".docx", ".xlsx", ".pptx", ".odt"}:
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIP:
                raise ValueError("file expands to an unreasonable size")
    if ext in {".doc", ".xls"}:  # other programs export web pages or RTF under these names
        with open(path, "rb") as f:
            top = f.read(200).lstrip(b"\xef\xbb\xbf \r\n\t").lower()
        ext = ".rtf" if top.startswith(b"{\\rtf") else ".html" if top.startswith(b"<") else ext
    if ext in TEXT:
        parts = [("", _decode(path.read_bytes()))]
    elif ext in HTML:
        parts = [("", "".join(_Html(_decode(path.read_bytes())).out))]
    elif ext == ".odt":
        parts = _zipxml(path, r"content\.xml", "")
    elif ext in {".csv", ".tsv"}:
        s = _decode(path.read_bytes())
        parts = [("", _rows(csv.reader(io.StringIO(s), delimiter="\t" if ext == ".tsv" else ",")))]
    elif ext == ".docx":
        parts = _docx(path)
    elif ext == ".pdf":
        parts = _pdf(path)
    elif ext == ".xlsx":
        parts = _xlsx(path)
    elif ext == ".pptx":
        parts = _zipxml(path, r"ppt/slides/slide\d+\.xml", "slide")
    elif ext in {".doc", ".ppt"}:
        try:
            parts = (legacy.doc if ext == ".doc" else legacy.ppt)(path)
        except (struct.error, IndexError, KeyError, RecursionError):
            raise ValueError("damaged, or not the type its name says") from None
    elif ext == ".rtf":
        parts = legacy.rtf(path)
    elif ext == ".xls":
        parts = _sheets(legacy.xls(path))
    else:
        raise ValueError(f"unsupported file type {ext}")
    parts = [(l, nfc(t).replace("\x00", "")) for l, t in parts if t and t.strip()]
    if not parts:
        raise ValueError("no text found in it")
    if foreign("".join(t for _, t in parts)):
        raise ValueError("not in English")
    return parts


# ---------- chunking ----------
def tokens(s):
    """Cheap estimate: ~5.5 letters per token, fewer outside ASCII, and every digit or symbol is its own token."""
    wide = sum(c >= "\x80" for c in s)
    solo = sum(c < "\x80" and not c.isalpha() and not c.isspace() for c in s)
    return wide / 1.6 + solo + (len(s) - wide - solo) / 5.5


def _split_long(block):
    if tokens(block) <= CHUNK_TOKENS:
        return [block]
    lines = block.split("\n")
    head = ""
    if lines[0].startswith("|"):  # keep the header row with every piece of a long table
        head = lines[0][:400] + "\n"
        lines = lines[1:]
        units, sep = lines, "\n"
    else:
        units, sep = [u for u in re.split(r"(?<=[.!?])\s+|\n", block) if u], " "
    out, cur = [], ""
    for u in units:
        if tokens(u) > CHUNK_TOKENS * 2:  # no sentence breaks at all
            out += [head + u[i:i + 400] for i in range(0, len(u) - 400, 400)]
            u = u[-(len(u) % 400 or 400):]
        if cur and tokens(head + cur + u) > CHUNK_TOKENS:
            out.append(head + cur); cur = ""
        cur += (sep if cur else "") + u
    return out + ([head + cur] if cur else [])


def chunk(parts):
    """[(label, text)] -> [(heading, label, text)], split at headings, packed to CHUNK_TOKENS."""
    out = []
    for label, text in parts:
        heads, buf, start = {}, [], [None]
        path = lambda: " > ".join(heads[k] for k in sorted(heads))

        def flush(keep=False):
            if buf:
                out.append((start[0] or path(), label, "\n".join(buf)))
                start[0] = None
            last = buf[-1] if buf else ""
            buf.clear()
            if keep and last and tokens(last) < CHUNK_TOKENS / 4 and not last.startswith("|"):
                buf.append(last)  # small overlap so a passage split mid-thought stays findable

        for block in re.split(r"\n\s*\n|\n(?=#{1,6} )|(?<=\n)(?=\|)(?<!\|\n)", text):
            block = block.strip()
            if not block:
                continue
            m = re.match(r"(#{1,6}) +(.+)", block)
            if m:
                small = buf and tokens("\n".join(buf)) < CHUNK_TOKENS / 2
                if not small:
                    flush()
                lvl = len(m[1])
                heads = {k: v for k, v in heads.items() if k < lvl} | {lvl: m[2].strip()[:150]}
                block = block[m.end():].strip()
                if small:  # short sections travel together: more context per passage, fewer fragments
                    buf.append(m[2].strip()[:300] + ":")
                if not block:
                    continue
            for piece in _split_long(block):
                if buf and tokens("\n".join(buf)) + tokens(piece) > CHUNK_TOKENS:
                    flush(keep=True)
                start[0] = start[0] or path()
                buf.append(piece)
        flush()
    for i, ((h, l, t), (*_, after)) in enumerate(zip(out, out[1:])):
        # A PDF line break can end a passage at "will notify Customer within": finish the sentence, or neither half says anything.
        if re.search(r"[\w,]$", t) and after[:1].islower() and not t.endswith(after.split("\n")[0]):
            out[i] = h, l, t + " " + re.match(r".{0,400}?(?:[.!?;](?=\s|$)|$)|.{0,400}", after, re.S)[0]
    return out


def pieces(text, size=100):
    """Smaller units to embed, so one topic inside a mixed passage is not averaged away."""
    out, cur = [], ""
    for u in re.split(r"(?<=[.!?])\s+|\n", text):
        if cur and tokens(cur + u) > size:
            out.append(cur); cur = ""
        cur += (" " if cur else "") + u
    out += [cur] if cur else []
    return out + [text] if len(out) > 1 else [text]


def terms(s):
    """Words and numbers for keyword search."""
    return [w.replace(",", "").replace(".", "_") for w in re.findall(r"[^\W_]+(?:[.,][0-9]+)*", nfc(s).lower())]


DATE = re.compile(r"(20\d\d)\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})|(\d{1,2}) ([A-Z][a-z]{2})[a-z]* (20\d\d)|([A-Z][a-z]{2})[a-z]* (\d{1,2}), (20\d\d)")


def doc_date(name, text):
    """The date a document gives for itself: in its file name, else the first one near the top."""
    mon = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
    for m in DATE.finditer(name + "\n" + text[:700]):
        y, mo, d = (m[1], m[2], m[3]) if m[1] else (m[6], mon.get(m[5], 0), m[4]) if m[4] else (m[9], mon.get(m[7], 0), m[8])
        if 1 <= int(mo) <= 12 and 1 <= int(d) <= 31:
            return f"{y}-{int(mo):02}-{int(d):02}"
    m = re.search(r"(20\d\d)[-_.](0[1-9]|1[0-2])(?!\d)", name)
    return m[0].replace("_", "-").replace(".", "-") if m else ""


def within(path, place):
    return path == place or path.startswith(place.rstrip("/") + "/")


# ---------- store ----------
class Index:
    def __init__(self, engine, path=HOME / "index.db"):
        self.engine = engine
        self.lock = threading.RLock()     # held only for database steps, so questions are answered while indexing
        self.syncing = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        # an index built by an older version has different vectors: drop it, the files themselves are untouched
        if self.db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] and self.db.execute("PRAGMA user_version").fetchone()[0] != 4:
            self.db.executescript("DROP TABLE IF EXISTS fts; DROP TABLE IF EXISTS chunks; DROP TABLE IF EXISTS docs;")
        self.db.executescript("""
            PRAGMA journal_mode=WAL; PRAGMA user_version=4; PRAGMA foreign_keys=ON; PRAGMA secure_delete=ON;
            CREATE TABLE IF NOT EXISTS folders(path TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, path TEXT UNIQUE, mtime REAL, size INT, error TEXT, date TEXT);
            CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, doc INT REFERENCES docs(id) ON DELETE CASCADE,
                heading TEXT, label TEXT, text TEXT, vec BLOB);  -- vec: one or more float16 vectors
            CREATE INDEX IF NOT EXISTS chunk_doc ON chunks(doc);
            CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(body, tokenize="unicode61 tokenchars '_'");""")
        with self.db:  # files an earlier version could not read: try them again
            for (doc,) in self.db.execute("SELECT id FROM docs WHERE error LIKE 'old .% format%' OR error LIKE 'no readable text%'").fetchall():
                self._drop(doc)
        self._load()

    def _q(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def _load(self):
        # ponytail: exact scan over an in-memory matrix, fine to ~200k chunks; use sqlite-vec beyond that
        with self.lock:
            size = self.db.execute("SELECT coalesce(sum(length(vec)), 0) FROM chunks").fetchone()[0] // (2 * DIM)
            ids, vecs, dates, at = np.empty(size, np.int64), np.empty((size, DIM), np.float16), np.empty(size, "U10"), 0
            for cid, vec, date in self.db.execute("SELECT c.id, c.vec, d.date FROM chunks c JOIN docs d ON d.id=c.doc ORDER BY c.id"):
                v = np.frombuffer(vec, np.float16).reshape(-1, DIM)  # row by row: never two copies of the whole index in memory
                end = at + len(v)
                ids[at:end], vecs[at:end], dates[at:end], at = cid, v, date or "", end
        self.scope = None  # see only()
        self.matrix = ids, vecs, dates  # swapped in one step: a search never sees a half-updated pair

    def only(self, paths):
        """This index seen through a smaller window: nothing but these folders and files is searched, listed or read."""
        known = [d["path"] for d in self.docs() if not d["error"]]
        for p in paths:
            if not any(within(d, p) for d in known):  # never quietly search more, or less, than was asked
                raise ValueError(f"'{nfc(Path(p).name)}' is no longer among your documents. Choose where to look again.")
        view = copy.copy(self)

        def narrow():
            ids, vecs, dates = self.matrix
            view.scope = json.dumps([i for i, p in self._q("SELECT c.id, d.path FROM chunks c JOIN docs d ON d.id=c.doc") if any(within(p, x) for x in paths)])
            mine = np.isin(ids, json.loads(view.scope))
            view.matrix = ids[mine], vecs[mine], dates[mine]
        # ids are used again after a file is dropped, so what an id now stands for is checked every time
        view._get = lambda ids: [h for h in self._get(ids) if any(within(h["path"], x) for x in paths)]
        view.docs = lambda: [d for d in self.docs() if any(within(d["path"], x) for x in paths)]
        view.sync = lambda *a: (self.sync(*a), narrow())  # files are read into the real index
        narrow()
        return view

    # folders are the permission boundary: nothing outside them is ever read or changed
    def folders(self):
        return [r[0] for r in self._q("SELECT path FROM folders ORDER BY path")]

    def add_folder(self, path):
        p = Path(path).expanduser().resolve()
        if not p.is_dir():
            raise ValueError(f"Not a folder: {path}")
        same = lambda a, b: a.exists() and b.exists() and os.path.samefile(a, b)  # the disk ignores letter case
        if any(same(p, x) for x in (Path.home(), *Path.home().parents)) or any(same(x, HOME) for x in (p, *p.parents)):
            raise ValueError("Choose a specific documents folder, not the whole home folder or disk.")
        with self.lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO folders VALUES(?)", (str(p),))

    def remove_folder(self, path):
        with self.lock, self.db:
            self.db.execute("DELETE FROM folders WHERE path=?", (path,))
            for doc, p in self.db.execute("SELECT id, path FROM docs").fetchall():
                if not self._shared(p):
                    self._drop(doc)
        self._load()  # at once, even while a long first read is still running

    def _shared(self, path):
        return any(path.startswith(f.rstrip("/") + "/") for f in self.folders())

    def _drop(self, doc):
        self.db.execute("DELETE FROM fts WHERE rowid IN (SELECT id FROM chunks WHERE doc=?)", (doc,))
        self.db.execute("DELETE FROM docs WHERE id=?", (doc,))

    def scan(self):
        found = {}
        for f in self.folders():
            for d, dirs, files in os.walk(f):  # does not follow symlinks
                dirs[:] = [x for x in dirs if not x.startswith(".")]
                for n in files:
                    p = os.path.join(d, n)
                    if os.path.splitext(n)[1].lower() in KINDS and not n.startswith((".", "~$")):
                        try:
                            st = os.lstat(p)
                        except OSError:
                            continue  # vanished or unreadable: skip this one, keep the rest
                        if stat.S_ISREG(st.st_mode):
                            found[p] = (st.st_mtime, st.st_size)
        return found

    def sync(self, progress=lambda done, total, name: None):
        """Index new and changed files, forget removed ones. Unchanged files cost only a stat()."""
        with self.syncing:
            found = self.scan()
            have = {p: (i, (m, z)) for p, i, m, z in self._q("SELECT path, id, mtime, size FROM docs")}
            for p, (i, _) in have.items():
                if p not in found:
                    with self.lock, self.db:
                        self._drop(i)
            todo = [p for p in found if have.get(p, (0, None))[1] != found[p]]
            for n, p in enumerate(todo):
                if not self._shared(p):
                    continue
                progress(n, len(todo), Path(p).name)
                self._index(p, *found[p])
                if n % 50 == 49:
                    self._load()
            self._load()
            progress(len(todo), len(todo), "")
            return len(todo)

    def _index(self, path, mtime, size):
        name, err, chunks, full, vecs, date = nfc(Path(path).stem), None, [], [], [], ""
        try:
            parts = parse(path)
            chunks, date = chunk(parts), doc_date(name, parts[0][1])
            # the document's opening line lets keyword search match a mid-document passage by its subject
            lead = re.sub(r"[#|\s]+", " ", chunks[0][0] + " " + chunks[0][2])[:160].strip()
            full = [f"{name} | {lead} | {h}\n{t}" for h, _, t in chunks]
            units = [(k, f"{name} | {h}\n{p}"[:2400]) for k, (h, _, t) in enumerate(chunks) for p in pieces(t)]
            vecs = [[] for _ in chunks]
            for i in range(0, len(units), 16):
                for (k, _), v in zip(units[i:i + 16], self.engine.embed([u for _, u in units[i:i + 16]])):
                    vecs[k].append(v)
        except OSError as e:
            if isinstance(e, ConnectionError):
                raise  # the model process is gone: stop, and retry these files next time
            err, chunks = e.strerror or str(e), []
        except Exception as e:  # one bad file must not stop the folder
            err, chunks = str(e)[:200] or type(e).__name__, []
        with self.lock, self.db:
            if not self._shared(path):
                return  # its folder was removed while this file was being read
            for (old,) in self.db.execute("SELECT id FROM docs WHERE path=?", (path,)).fetchall():
                self._drop(old)
            doc = self.db.execute("INSERT INTO docs(path,mtime,size,error,date) VALUES(?,?,?,?,?)",
                                  (path, mtime, size, err, date)).lastrowid
            for (h, l, t), f, v in zip(chunks, full, vecs):
                v = np.asarray(v, np.float32).reshape(-1, DIM)
                cid = self.db.execute("INSERT INTO chunks(doc,heading,label,text,vec) VALUES(?,?,?,?,?)",
                                      (doc, h, l, t, (v / np.linalg.norm(v, axis=1, keepdims=True)).astype(np.float16).tobytes())).lastrowid
                self.db.execute("INSERT INTO fts(rowid,body) VALUES(?,?)", (cid, " ".join(terms(f))))

    def docs(self):
        return [{"path": p, "name": nfc(Path(p).name), "error": e, "mtime": m, "size": s} for p, e, m, s in
                self._q("SELECT path, error, mtime, size FROM docs ORDER BY path")]

    def _get(self, ids):
        q = ",".join("?" * len(ids))
        rows = self._q(f"SELECT c.id,d.path,c.heading,c.label,c.text,d.date FROM chunks c JOIN docs d ON d.id=c.doc "
                               f"WHERE c.id IN ({q})", ids)
        by = {r[0]: dict(id=r[0], path=r[1], name=nfc(Path(r[1]).name), heading=r[2], label=r[3], text=r[4], date=r[5]) for r in rows}
        return [by[i] for i in ids if i in by]

    def passages(self, path):
        """A whole document, in reading order."""
        return self._get([r[0] for r in self._q(
            "SELECT c.id FROM chunks c JOIN docs d ON d.id=c.doc WHERE d.path=? ORDER BY c.id", (path,))])

    def nearest(self, query):
        """Passage ids and dates, closest in meaning first (a passage may appear more than once)."""
        ids, vecs, dates = self.matrix
        q = np.asarray(self.engine.embed([query[:600]])[0], np.float32)
        q /= np.linalg.norm(q)
        order = np.argsort(-np.concatenate([vecs[i:i + 4096].astype(np.float32) @ q for i in range(0, len(vecs), 4096)]))
        return ids[order], dates[order]

    def nearest_docs(self, query, n):
        """[(path, name)] of the documents holding the closest passages."""
        if not len(self.matrix[0]):
            return []
        top = list(dict.fromkeys(self.nearest(query)[0][:n * 60].tolist()))[:900]
        return list({h["path"]: h["name"] for h in self._get(top)}.items())[:n]

    def search(self, query, k=5, per_doc=99, after=""):
        """after: only documents dated later than this (YYYY-MM-DD)."""
        if not len(self.matrix[0]):
            return []
        query = query[:600]
        ids, dates = self.nearest(query)
        ids = ids[dates > after] if after else ids
        dense = list(dict.fromkeys(ids[:60].tolist()))[:DENSE]
        words = list(dict.fromkeys(terms(query)))[:40]
        inside, scope = (" AND rowid IN (SELECT value FROM json_each(?))", [self.scope]) if self.scope else ("", [])
        sparse = [r[0] for r in self._q(f"SELECT rowid FROM fts WHERE fts MATCH ?{inside} ORDER BY bm25(fts) LIMIT ?",
                                        (" OR ".join(f'"{w}"' for w in words), *scope, 3))] if words and not after else []
        # Union rather than rank fusion: the reranker decides, so one weak list cannot bury the right passage.
        hits = self._get(list(dict.fromkeys(dense + sparse)))
        if len(hits) > 1:
            scores = self.engine.rerank(query, [f"{h['name']} | {h['heading']}\n{h['text']}"[:2400] for h in hits])
            for h, sc in zip(hits, scores):
                h["score"] = sc
            hits.sort(key=lambda h: -h["score"])
        out, seen = [], {}
        for h in hits:  # per_doc keeps one long document from crowding out the others
            seen[h["path"]] = seen.get(h["path"], 0) + 1
            if seen[h["path"]] <= per_doc:
                out.append(h)
        return out[:k]
