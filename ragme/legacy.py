"""Scans and old Office files, read here and nowhere else. No converter: macOS textutil hands files to a helper outside
our sandbox that downloads what they link to. Text recognition is Apple's Vision framework, which works on this Mac."""
import bisect, contextlib, datetime as dt, json, os, re, struct, subprocess, tempfile, threading, zlib
from pathlib import Path

LOCKED = "locked with a password"
DAMAGED = "damaged, or not the type its name says"
MAX_CELLS, MAX_TEXT = 5_000_000, 60_000_000  # a small file can claim far more than any real workbook holds
PDFIUM = threading.Lock()  # pdfium crashes the whole app when two threads are in it
u16 = lambda b, i: struct.unpack_from("<H", b, i)[0]
u32 = lambda b, i: struct.unpack_from("<I", b, i)[0]


def _ole(file):
    import olefile
    if not olefile.isOleFile(file):
        raise ValueError(DAMAGED)
    return olefile.OleFileIO(file)


# ---------- .doc: [MS-DOC] file header -> piece table -> text ----------
def doc(file):
    with _ole(file) as f:
        if not f.exists("WordDocument"):
            raise ValueError(DAMAGED)
        b = f.openstream("WordDocument").read()
        flags = u16(b, 0x0A)
        if flags & 0x0100:
            raise ValueError(LOCKED)
        if u16(b, 2) < 0xC1:
            raise ValueError("made with Word 95 or older: save it as .docx")
        table = f.openstream("1Table" if flags & 0x0200 else "0Table").read()
    at, size = u32(b, 0x1A2), u32(b, 0x1A6)
    end, text = at + size, []
    while at < end and table[at] == 1:  # formatting changes, not text
        at += 3 + u16(table, at + 1)
    if at >= end or table[at] != 2:
        raise ValueError(DAMAGED)
    n = (u32(table, at + 1) - 4) // 12
    at += 5
    marks = [_runs(b, table, *where) for where in ((0xFA, 1, 0x0800), (0x102, 13, 0x2416), (0x102, 13, 0x2417))]  # deleted in review, in a table, a row's end
    text, rows, read = [], bytearray(), 0
    for i in range(n):
        chars = u32(table, at + 4 * i + 4) - u32(table, at + 4 * i)
        start = u32(table, at + 4 * (n + 1) + 8 * i + 2)
        wide = 1 if start & 0x40000000 else 2  # bytes a letter
        start = (start & 0x3FFFFFFF) // (3 - wide)
        raw = b[start:start + wide * chars] if chars > 0 else b""
        read += len(raw)
        if read > len(b):  # pieces that overlap could grow without end
            raise ValueError(DAMAGED)
        piece = list(raw.decode("cp1252", "replace")) if wide == 1 else [chr(c) for c in struct.unpack(f"<{len(raw) // 2}H", raw[:len(raw) // 2 * 2])]
        flag = bytearray(len(piece))
        for (starts, ends), act in zip(marks, "dtr"):
            for k in range(max(0, bisect.bisect_right(starts, start) - 1), bisect.bisect_left(starts, start + len(raw))):
                for c in range(max(0, (starts[k] - start) // wide), min(len(piece), (ends[k] - start) // wide)):
                    if act == "t":
                        flag[c] = 1
                    elif act == "d":
                        piece[c] = ""
                    elif piece[c] == "\x07":
                        piece[c] = "\x06"
        text += piece
        rows += flag
    out, at = [], 0
    for m in re.finditer(rb"\x01+", rows):
        out += ["".join(text[at:m.start()]), "\r"]
        out += [_row(r.removesuffix("\x07").split("\x07")) + "\r" for r in "".join(text[m.start():m.end()]).split("\x06") if r.strip("\x07\r ")]
        at = m.end()
    s = "".join(out + text[at:]).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace").replace("\x07", " ")
    s = re.sub(r"\x13[^\x13-\x15]*\x14?|\x15", "", re.sub(r"\x13[^\x13\x14\x15]*\x15", "", s))  # field codes; their results stay
    s = s.replace("\x0b", "\n").replace("\x1e", "-").replace("\xa0", " ")
    return [("", re.sub(r"\n{3,}", "\n\n", re.sub(r"\n(?!\|)|(?<!\|)\n", "\n\n", re.sub(r"[\r\x0c]+", "\n", re.sub(r"[\x00-\x08\x0e-\x1f]", "", s)))))]


def _runs(b, table, at, step, wanted):
    """Where in the file a yes/no property is on: (starts, ends), in order. at: which index of 512-byte pages; step: 13 for paragraphs, 1 for letters."""
    at, size = u32(b, at), u32(b, at + 4)
    n, found, seen = max(0, size - 4) // 8, [], set()
    for i in range(n):
        page = b[(p := (u32(table, at + 4 * (n + 1) + 4 * i) & 0x3FFFFF) * 512):p + 512]
        if len(page) < 512:
            break
        if p in seen:
            continue
        seen.add(p)
        for k in range(min(page[511], 504 // (4 + step))):
            o = page[4 * (page[511] + 1) + step * k] * 2
            if not o:
                continue
            if step == 1:
                a, z = o + 1, o + 1 + page[o]
            else:  # a length in words, then the paragraph's style number
                a, z = (o + 4, o + 2 + 2 * page[o + 1]) if not page[o] else (o + 3, o + 2 * page[o])
            while a + 2 < min(z, 511):
                op = u16(page, a)
                kind = op >> 13
                if op == wanted and page[a + 2] == 1:
                    found.append((u32(page, 4 * k), u32(page, 4 * k + 4)))
                a += 2 + (1 + u16(page, a + 2) if op == 0xD608 else 1 + page[a + 2] if kind == 6 else (1, 1, 2, 4, 2, 2, 0, 3)[kind])
    starts, ends = [], []
    for a, z in sorted(found):  # joined where they overlap, so that no letter is marked over and over
        if ends and a <= ends[-1]:
            ends[-1] = max(ends[-1], z)
        elif z > a:
            starts.append(a); ends.append(z)
    return starts, ends


def _row(cells):
    return "| " + " | ".join(" ".join(c.split()) for c in cells) + " |"


# ---------- .ppt: [MS-PPT] records. Only what the newest save refers to: deleted text can linger in the file ----------
def ppt(file):
    with _ole(file) as f:
        if not f.exists("PowerPoint Document") or not f.exists("Current User"):
            raise ValueError(DAMAGED)
        b, user = f.openstream("PowerPoint Document").read(), f.openstream("Current User").read()
        if u32(user, 12) == 0xF3D1C4DF or f.exists("EncryptedSummary"):
            raise ValueError(LOCKED)

    left = 2 * len(b)

    def spend(size):
        """Records that point at the same bytes again and again could grow without end."""
        nonlocal left
        left -= size
        if left < 0:
            raise ValueError(DAMAGED)

    def inside(at, stop=len(b)):
        """(type, instance, start, end) of each record in the container at this offset. stop: where the container around it ends."""
        end, at = min(stop, at + 8 + u32(b, at + 4)), at + 8
        while at + 8 <= end:
            size = u32(b, at + 4)
            yield u16(b, at + 2), u16(b, at) >> 4, at, min(end, at + 8 + size)
            at += 8 + size

    def texts(at, stop=len(b)):
        out = []
        for kind, _, a, z in inside(at, stop):
            if kind == 0x0FA0:
                out.append(b[a + 8:z].decode("utf-16-le", "replace"))
            elif kind == 0x0FA8:
                out.append(b[a + 8:z].decode("latin-1"))
            elif u16(b, a) & 0xF == 0xF:
                out += texts(a, z)
        return out

    objects, edit, seen, root = {}, u32(user, 16), set(), None
    while edit and edit not in seen:  # from the newest save back
        seen.add(edit)
        root = root or u32(b, edit + 8 + 16)
        at = u32(b, edit + 8 + 12)
        a, z = at + 8, at + 8 + u32(b, at + 4)
        spend(min(z, len(b)) - at)
        while a + 4 <= z:
            first, count = u32(b, a) & 0xFFFFF, u32(b, a) >> 20
            for i in range(count):
                objects.setdefault(first + i, u32(b, a + 4 + 4 * i))
            a += 4 + 4 * count
        edit = u32(b, edit + 8 + 8)
    slides, outline = [], []
    for kind, which, at, _ in inside(objects[root]):
        if kind == 0x0FF0 and which == 0:  # the list of slides, with the text of their title and body boxes
            for k, _, a, z in inside(at):
                if k == 0x03F3:
                    own = objects.get(u32(b, a + 8))
                    if own is not None:
                        spend(min(8 + u32(b, own + 4), len(b)))
                    slides.append(texts(own) if own is not None else [])
                    outline.append([])
                elif k in (0x0FA0, 0x0FA8) and slides:
                    outline[-1].append(b[a + 8:z].decode("utf-16-le" if k == 0x0FA0 else "latin-1", "replace"))
    clean = lambda t: re.sub(r"[\x00-\x08\x0e-\x1f]", "", t.replace("\r", "\n").replace("\x0b", "\n")).strip()
    out = []
    for i, (own, listed) in enumerate(zip(slides, outline), 1):
        own, listed = [clean(t) for t in own], [clean(t) for t in listed]
        out.append((f"slide {i}", "\n".join(t for t in [t for t in listed if t not in own] + own if t and t != "*")))
    return out


# ---------- .xls ----------
def xls(data):
    """[(sheet, rows)]"""
    import xlrd
    try:
        book = xlrd.open_workbook(file_contents=data, on_demand=True, ragged_rows=True, logfile=open("/dev/null", "w"))
    except xlrd.XLRDError as e:
        raise ValueError(LOCKED if "encrypted" in str(e).lower() else DAMAGED) from None

    def value(c):
        if c.ctype == xlrd.XL_CELL_DATE:
            try:
                d = xlrd.xldate_as_datetime(c.value, book.datemode)
                return d.time() if c.value < 1 else d.date() if d.time() == dt.time() else d
            except (ValueError, OverflowError, xlrd.XLDateError):
                return c.value
        if c.ctype == xlrd.XL_CELL_NUMBER and c.value == int(c.value):
            return int(c.value)
        return {xlrd.XL_CELL_BOOLEAN: bool(c.value), xlrd.XL_CELL_ERROR: "#error"}.get(c.ctype, c.value)
    left = 2 * len(book.mem)
    for at in book._sh_abs_posn:  # sheets that share their bytes would be read again and again: measure each from its start to its end
        deep = None
        while deep != 0 and at + 4 <= len(book.mem):
            code, size = struct.unpack("<HH", book.mem[at:at + 4])
            deep = (deep or 0) + (code in (0x009, 0x209, 0x409, 0x809)) - (code == 0x00A)
            at, left = at + 4 + size, left - 4 - size
            if left < 0:
                raise ValueError(DAMAGED)
    out, cells, size = [], 0, 0
    for i in range(book.nsheets):
        s, rows = book.sheet_by_index(i), []
        for r in range(s.nrows):
            rows.append([value(c) for c in s.row(r)])
            cells += len(rows[-1]) + 1  # an empty row costs memory too
            size += sum(len(v) for v in rows[-1] if isinstance(v, str))
            if cells > MAX_CELLS or size > MAX_TEXT:
                raise ValueError("file expands to an unreasonable size")
        out.append((s.name, rows))
        book.unload_sheet(i)
    return out


# ---------- .rtf ----------
RTF = re.compile(rb"\\([a-z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-z])|([{}])|[\r\n]+|([^\\{}\r\n]+)")
HIDDEN = {b"fonttbl", b"colortbl", b"stylesheet", b"info", b"pict", b"object", b"themedata", b"datastore", b"listtable", b"listoverridetable",
          b"rsidtbl", b"generator", b"xmlnstbl", b"fldinst", b"latentstyles", b"deleted", b"header", b"footer", b"headerl", b"headerr", b"footerl", b"footerr"}
BREAK = {b"par": "\n\n", b"line": "\n", b"sect": "\n\n", b"page": "\n\n", b"tab": "\t", b"cell": "\x07", b"trowd": "\x05", b"row": "\x06", b"nestcell": " ", b"emdash": "—", b"endash": "–",
         b"lquote": "‘", b"rquote": "’", b"ldblquote": "“", b"rdblquote": "”", b"bullet": "•"}


def rtf(b):
    if not b.lstrip().startswith(b"{\\rtf"):
        raise ValueError(DAMAGED)
    page = re.search(rb"\\ansicpg(\d+)", b[:2000])
    code, out, stack, hide, uc, skip, at = f"cp{int(page[1])}" if page else "cp1252", [], [], False, 1, 0, 0
    try:
        b"".decode(code)
    except LookupError:
        code = "cp1252"
    while m := RTF.search(b, at):
        at = m.end()
        word, num, hexa, sign, brace, plain = m.groups()
        if brace == b"{":
            stack.append((hide, uc)); skip = 0
        elif brace:
            hide, uc = stack.pop() if stack else (False, 1)
            skip = 0
        elif word == b"bin":
            at += max(0, int(num or 0))
        elif word in HIDDEN and num != b"0" or sign == b"*":
            hide = True
        elif word == b"uc":
            uc = int(num or 1)
        elif hide:
            continue
        elif word == b"u":
            out.append(chr(int(num or 0) % 65536)); skip = uc  # the next characters repeat it for old programs
        elif word:
            out.append(BREAK.get(word, ""))
        elif hexa:
            if skip:
                skip -= 1
            else:
                out.append(bytes.fromhex(hexa.decode()).decode(code, "replace"))
        elif sign:
            out.append({b"~": " ", b"_": "-", b"-": ""}.get(sign, sign.decode("latin-1")))
        elif plain:
            out.append(plain[skip:].decode(code, "replace")); skip = max(0, skip - len(plain))
    s = "".join(out).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    out = []
    for part in s.split("\x06"):  # a row runs from \\trowd to \\row; Word repeats \\trowd just before \\row
        row, cell, rest = part.rpartition("\x07")
        if cell:
            before, _, row = row.partition("\x05") if "\x05" in row else ("", "", row)
            out += [before, "\n", _row(row.replace("\x05", "").split("\x07")), "\n"]
        out.append(rest)
    s = re.sub(r"[\x05-\x07]", "\n", "".join(out))
    return [("", re.sub(r"\|\n(?=[^|\n])", "|\n\n", re.sub(r"\|\n+(?=\| )", "|\n", s)))]


# ---------- scans ----------
# Language correction stays off: it reads words a little better and figures worse.
AMOUNT = re.compile(r"(?<![\d.,])\d{1,3}(?:[.,]\d{3})+[.,]000(?!\d)")  # 74.000,000: a comma in poor print looks like a point
READER = """ObjC.import('Vision');
function run(files){return JSON.stringify(files.map(f=>{const r=$.VNRecognizeTextRequest.alloc.init;r.recognitionLevel=0;r.usesLanguageCorrection=false;r.automaticallyDetectsLanguage=true;
const h=$.VNImageRequestHandler.alloc.initWithURLOptions($.NSURL.fileURLWithPath(f),$());if(!h.performRequestsError($([r]),Ref()))return null;
return ObjC.unwrap(r.results).map(o=>{const b=o.boundingBox;return [ObjC.unwrap(ObjC.unwrap(o.topCandidates(1))[0].string),b.origin.x,1-b.origin.y-b.size.height,b.size.width,b.size.height]})}))}"""


def _png(a):
    h, w = a.shape[:2]
    part = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + \
        part(b"IDAT", zlib.compress(b"".join(b"\0" + r.tobytes() for r in a.reshape(h, w)), 0)) + part(b"IEND", b"")


def _clean(a, dpi):
    """Straighten a page and put space between its lines: tight or slanted lines are what makes digits come out wrong."""
    import numpy as np  # here, not above: only scans need it, and it takes a moment
    a = a.reshape(a.shape[:2])
    s = a[::4, ::4].astype(np.float32)
    s, (h, w) = s.mean() - s, s.shape
    x, run = np.arange(w), np.pad(np.cumsum(s, 1, dtype=np.float64), ((0, 0), (1, 0)))
    def sharp(k):  # columns that move by the same step move together
        step = np.round(x * k).astype(int)
        ends = np.r_[0, np.flatnonzero(np.diff(step)) + 1, w]
        return np.var(sum(np.roll(run[:, b] - run[:, a], -step[a]) for a, b in zip(ends, ends[1:])))
    slope = max(np.arange(-.03, .0301, .001), key=sharp)
    h, w = a.shape
    if abs(slope) > .0005:
        a = a[(np.arange(h)[:, None] + np.round(np.arange(w) * slope).astype(int)).clip(0, h - 1), np.arange(w)]
    paper, n, r = np.median(a), max(1, int(dpi // 75)), max(1, int(dpi // 14))  # r: the least height of a line
    ink = np.convolve(np.clip(paper - 40 - a.astype(np.float32), 0, None).sum(1), np.ones(n) / n, "same")
    see = np.lib.stride_tricks.sliding_window_view
    lo, hi = np.pad(ink, r, constant_values=np.inf), np.pad(ink, r, constant_values=-np.inf)
    low, high = see(lo, r + 1).min(1), see(hi, r + 1).max(1)  # [:h] looks up, [r:] looks down
    peak = np.minimum(high[:h], high[r:])
    cuts = []
    for i in np.flatnonzero((peak > 0) & (ink <= np.minimum(low[:h], low[r:])) & (ink < .25 * peak)):
        if not cuts or i - cuts[-1] > r:
            cuts.append(i)
    gap = np.full((int(dpi // 15), w), paper, np.uint8)
    out = []
    for part in np.split(a, cuts):
        out += [part, gap]
    return np.concatenate(out)


def _lines(found):
    """Pieces that stand side by side form a table row; the rest stay lines, in the order they were read."""
    out = []
    for t, x, y, w, h in found:
        prev = out[-1][-1] if out else None
        if prev and abs((prev[2] + prev[4] / 2) - (y + h / 2)) < 0.5 * min(h, prev[4]) and x > prev[1] + prev[3]:
            out[-1].append((t, x, y, w, h))
        else:
            out.append([(t, x, y, w, h)])
    return "\n".join(_row([p[0] for p in r]) if len(r) > 1 else r[0][0] for r in out)


eyes = None  # in the reader: (ask, told), pipes to the launcher, which runs the text recognition in a sandbox of its own


def _see(d, first, n):
    """Start reading n pictures, first.png and on. Calling the result waits for the text."""
    if eyes:
        os.write(eyes[0], bytes([first + n - 1]))
        return lambda: json.loads(eyes[1].readline())
    p = subprocess.Popen(["/usr/bin/osascript", "-l", "JavaScript", "-e", READER, *[f"{d}/{first + k}.png" for k in range(n)]], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    return lambda: json.loads(p.communicate(timeout=600)[0] or "null")


def recognise(pages):
    """The text in pictures of pages (pypdfium2 pages), in order. The next eight are prepared while the last eight are being read."""
    out, seen = [], None
    with tempfile.TemporaryDirectory() if not eyes else contextlib.nullcontext(tempfile.gettempdir()) as d:  # readable only by this user, gone in seconds
        for i in range(0, len(pages) + 8, 8):
            first, some = i % 16, pages[i:i + 8]
            for k, p in enumerate(some):
                with PDFIUM:
                    scale = min(300 / 72, 4000 / max(p.get_size()))
                    picture = p.render(scale=scale, grayscale=True).to_numpy().copy()
                Path(f"{d}/{first + k}.png").write_bytes(_png(_clean(picture, scale * 72)))
            if seen:
                found = seen()
                if found is None:
                    raise ValueError("a scan, and text recognition failed on this Mac")
                out += [AMOUNT.sub(lambda m: m[0].replace(".", ","), _lines(f or [])) for f in found]
            seen = _see(d, first, len(some)) if some else None
    return out
