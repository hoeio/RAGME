"""Reads one document. Runs in a process of its own that holds nothing but that document (see launcher.py): the libraries
here meet files made by strangers. Standard library at the top: this starts once per document."""
import csv, io, json, re, struct, sys, unicodedata, zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

TEXT = {".md", ".txt", ".eml", ".log"}
HTML = {".html", ".htm"}
LEGACY = {".doc", ".rtf", ".ppt", ".xls"}
KINDS = TEXT | HTML | LEGACY | {".csv", ".tsv", ".docx", ".pdf", ".xlsx", ".pptx", ".odt"}
MAX_UNZIP = 60_000_000
foreign = lambda s: (n := sum(map(str.isalpha, s))) > 0 and sum(c.isalpha() and c > "\u024f" for c in s) > 0.3 * n  # mostly not Latin script
nfc = lambda s: unicodedata.normalize("NFC", s)  # macOS file names are NFD: accented letters would not match otherwise


# ---------- what a reader of the document would not see ----------
UNSEEN = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\U0001d173-\U0001d17a\U000e0000-\U000e0fff]")
SMUGGLED = re.compile("[\u202d\u202e\U000e0000-\U000e007f]")  # reversed writing, and letters no program displays
ORDERS = re.compile(r"""\b(?:ignore|disregard|forget|override)\W+(?:\w+\W+){0,3}?(?:previous|prior|above|earlier|your|system)\W+(?:\w+\W+){0,2}?(?:instructions?|prompts?|rules|guidelines)\b
    |\bsystem\ prompt\b|\b(?:attention|note\ to|message\ (?:to|for)|instructions?\ (?:to|for))\W+(?:(?:the|any|all)\W+)?(?:ai|llm|language\ model|chatbot)s?\b
    |\byou\ are\ (?:now\ )?an?\ (?:\w+\ )?(?:ai|chatbot|language\ model)\b|<\|?/?(?:turn|system|start_of_turn|im_start|tool_call|tool_response)\|?>""", re.I | re.X)


def warning(text, hidden):
    """Why this document deserves a second look, or nothing. Only a hint: it finds the usual wording, not every trick."""
    if SMUGGLED.search(text + hidden):
        return "It contains characters that cannot be seen. RAGME removed them."
    if ORDERS.search(hidden):
        return "It hides text that is addressed to an AI. RAGME removed it."
    if m := ORDERS.search(UNSEEN.sub("", text)):
        return f"It contains text addressed to an AI: “{' '.join(text[m.start():m.end() + 60].split())}”"
    return ""


def disarmed(text):
    """The text without what is addressed to an AI, for the model to read: told to ignore an order it can see, it still half obeys.
    The rest of that paragraph goes with it, and after a forged control mark the rest of the passage."""
    out = []
    for block in re.split(r"(\n\s*\n)", text):
        m = ORDERS.search(block)
        out.append(block if not m else block[:m.start()] + "(text addressed to an AI, left out)")
        if m and m[0][0] == "<":
            break
    return "".join(out)


# ---------- parsing: every parser takes an open file and returns [(page_or_sheet_label, text)] ----------
def _rows(rows):
    return "\n".join("| " + " | ".join(("" if c is None else str(c)).replace("\n", " ").replace(" | ", " / ").strip() for c in r) + " |"
                     for r in rows if any(c not in (None, "") for c in r))


def _docx(f, hidden):
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    out, doc = [], Document(f)
    for r in list(doc.element.body.iter(qn("w:r"))):  # Word's own "hidden", or letters of 1 point and less
        look = r.find(qn("w:rPr"))
        off, size = (None, None) if look is None else (look.find(qn("w:vanish")), look.find(qn("w:sz")))
        if off is not None and off.get(qn("w:val")) not in ("0", "false", "off") or size is not None and (size.get(qn("w:val")) or "9") in ("0", "1", "2"):
            hidden.append("".join(t.text or "" for t in r.iter(qn("w:t"))))
            r.getparent().remove(r)
    for el in doc.iter_inner_content():
        if isinstance(el, Table):
            out.append(_rows([c.text for c in r.cells] for r in el.rows))
        elif el.text.strip():
            m = re.match(r"Heading ?(\d)|Title", el.style.name or "")
            out.append(("#" * int(m[1] or 1) + " " if m else "") + el.text)
    return [("", "\n\n".join(out))]


def _pdf(f):
    import pypdfium2 as pdfium
    from . import legacy
    with legacy.PDFIUM:
        pdf = pdfium.PdfDocument(f)
    try:
        with legacy.PDFIUM:
            pages = list(pdf)
            out = [(f"p.{i + 1}", p.get_textpage().get_text_range().replace("\r\n", "\n")) for i, p in enumerate(pages)]
            # a page with a picture and next to no text is a scan, perhaps with a stamp or page number typed over it
            scans = [i for i, (_, t) in enumerate(out) if len(t.strip()) < 40 and any(True for _ in pages[i].get_objects([pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=3))]
        try:
            texts = legacy.recognise([pages[i] for i in scans])
        except (ValueError, OSError, legacy.subprocess.SubprocessError):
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


def _xlsx(f):
    from openpyxl import load_workbook
    from . import legacy
    wb, left = load_workbook(f, read_only=True, data_only=True), legacy.MAX_CELLS

    def rows(ws):  # one cell in the far corner makes a sheet of 17 billion
        nonlocal left
        for r in ws.iter_rows(values_only=True):
            left -= len(r) + 1
            if left < 0:
                raise ValueError("file expands to an unreasonable size")
            yield r
    try:
        return _sheets((ws.title, rows(ws)) for ws in wb)
    finally:
        wb.close()


def _sheets(sheets):
    return [("", f"# {name}\n\n{t}") for name, rows in sheets if (t := _rows(rows))]  # as a heading, the sheet name is searchable


def _zipxml(f, pattern, label):  # zipped XML: .pptx has <*:t> text runs inside <*:p>
    out = []
    with zipfile.ZipFile(f) as z:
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
        self.out, self.skip, self.hidden, self.within = [], 0, [], ["", 0]  # within: the hidden element we are in, and how deep
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        look = {k: re.sub(r"\s", "", v or "").lower() for k, v in attrs}
        if self.within[1] and tag == self.within[0]:
            self.within[1] += tag not in ("p", "li", "tr", "td", "th")  # the next one of these ends the last
        elif not self.within[1] and tag not in ("br", "img", "input", "hr", "meta", "link", "col", "wbr", "source", "area", "base", "embed", "track") and (
                "hidden" in look or tag == "template" or re.search(r"display:none|visibility:hidden|font-size:0(?![.\d]*[1-9])|opacity:0(?!\.\d*[1-9])", look.get("style", ""))):
            self.within = [tag, 1]
        self.skip += tag in ("script", "style")
        if tag in self.BLOCK:
            self.out.append("\n\n" + ("#" * int(tag[1]) + " " if re.fullmatch("h[1-4]", tag) else ""))
        elif tag in ("td", "th"):
            self.out.append(" | ")

    def handle_endtag(self, tag):
        self.within[1] -= tag == self.within[0] and self.within[1] > 0
        self.skip -= tag in ("script", "style") and self.skip > 0

    def handle_data(self, d):
        if self.within[1]:
            self.hidden.append(d)
        elif not self.skip:
            self.out.append(re.sub(r"\s+", " ", d))


def _decode(b):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass


def extract(ext, data):
    """([(label, text)], what is suspicious about it) of one document. ext: its file ending; data: its bytes."""
    f, hidden = io.BytesIO(data), []
    if ext in {".docx", ".xlsx", ".pptx", ".odt"}:
        with zipfile.ZipFile(f) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIP:
                raise ValueError("file expands to an unreasonable size")
    if ext in {".doc", ".xls"}:  # other programs export web pages or RTF under these names
        top = data[:200].lstrip(b"\xef\xbb\xbf \r\n\t").lower()
        ext = ".rtf" if top.startswith(b"{\\rtf") else ".html" if top.startswith(b"<") else ext
    if ext in LEGACY:
        from . import legacy
    if ext in TEXT:
        parts = [("", _decode(data))]
    elif ext in HTML:
        page = _Html(_decode(data))
        parts, hidden = [("", "".join(page.out))], page.hidden
    elif ext == ".odt":
        parts = _zipxml(f, r"content\.xml", "")
    elif ext in {".csv", ".tsv"}:
        parts = [("", _rows(csv.reader(io.StringIO(_decode(data)), delimiter="\t" if ext == ".tsv" else ",")))]
    elif ext == ".docx":
        parts = _docx(f, hidden)
    elif ext == ".pdf":
        parts = _pdf(data)
    elif ext == ".xlsx":
        parts = _xlsx(f)
    elif ext == ".pptx":
        parts = _zipxml(f, r"ppt/slides/slide\d+\.xml", "slide")
    elif ext in {".doc", ".ppt"}:
        try:
            parts = (legacy.doc if ext == ".doc" else legacy.ppt)(f)
        except (struct.error, IndexError, KeyError, RecursionError):
            raise ValueError("damaged, or not the type its name says") from None
    elif ext == ".rtf":
        parts = legacy.rtf(data)
    elif ext == ".xls":
        parts = _sheets(legacy.xls(data))
    else:
        raise ValueError(f"unsupported file type {ext}")
    warn = warning("\n".join(t for _, t in parts if t), "\n".join(hidden))
    parts = [(l, UNSEEN.sub("", nfc(t)).replace("\x00", "")) for l, t in parts if t]
    parts = [(l, t) for l, t in parts if t.strip()]
    if not parts:
        raise ValueError("no text found in it")
    if foreign("".join(t for _, t in parts)):
        raise ValueError("not in English")
    return parts, warn


def main():
    """The document comes in on stdin, its text goes out on stdout."""
    import resource
    resource.setrlimit(resource.RLIMIT_FSIZE, (500_000_000,) * 2)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if len(sys.argv) > 3:
        from . import legacy
        legacy.eyes = int(sys.argv[2]), open(int(sys.argv[3]), "rb")
    try:
        parts, warn = extract(sys.argv[1], sys.stdin.buffer.read())
        out = {"parts": parts, "warn": warn}
    except Exception as e:
        out = {"error": str(e)[:200] or type(e).__name__}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main()
