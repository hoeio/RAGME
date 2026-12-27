"""Every row of a sheet in SQLite, in memory, so that totals are worked out and not guessed."""
import re, sqlite3, time

NUMBER = re.compile(r"\(?[-+]?\s*(?:(?:USD|EUR|GBP|[$€£])\s*)?[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*%?\)?")
TOTAL = re.compile(r"(?:.{0,40}\b)?(?:sub[ -]?)?totals?:?", re.I)
SECONDS, ROWS = 10, 200
MONTH = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
DAY = re.compile(r"(?:(\d{1,2})(?:st|nd|rd|th)?(?: of)? )?(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?(?: (\d{1,2})(?:st|nd|rd|th)?)?,? ((?:19|20)\d\d)", re.I)


def day(cell):
    """"17 March 2028" as 2028-03-17 and "March 2028" as 2028-03, or None. As text, a year cannot be asked for and later is not greater."""
    m = DAY.fullmatch(cell) if len(cell) <= 40 else None
    if not m or m[1] and m[3]:
        return None
    return f"{m[4]}-{MONTH[m[2][:3].lower()]:02}" + (f"-{int(m[1] or m[3]):02}" if m[1] or m[3] else "")


def number(cell):
    """The cell as a number, or None. A code such as 007 is not one."""
    if len(cell) > 40 or not NUMBER.fullmatch(cell) or re.match(r"0\d", cell):
        return None
    n = float(re.sub(r"[^\d.]", "", cell)) * (-1 if "-" in cell or cell[0] == "(" else 1)
    return int(n) if n.is_integer() else n


def unit(cells):
    """"3 days", "21 days": the word they all share, so that they can be counted as numbers."""
    ends = [m[1].lower().rstrip("s") if len(c) <= 60 and (m := re.fullmatch(r".*\d\)?\s*([A-Za-z][A-Za-z/. ]{0,15})", c)) and number(c[:m.start(1)].strip()) is not None else "" if number(c) is not None else "?" for c in cells]
    best = max(set(ends) - {"", "?"}, key=ends.count, default="")
    return best if best and ends.count(best) + ends.count("") >= 0.8 * len(ends) else ""


def slug(name, taken):
    s = re.sub(r"\W+", "_", name.lower()).strip("_")[:40] or "column"
    s = f"c_{s}" if s[0].isdigit() else s
    try:
        sqlite3.connect(":memory:").execute(f"SELECT {s} FROM (SELECT 1 AS {s})")
    except sqlite3.Error:  # order, group: words of the language itself
        s += "_"
    n, out = 2, s
    while out in taken:
        out, n = f"{s}_{n}", n + 1
    taken.add(out)
    return out


class Tables:
    def __init__(self):
        self.db, self.sheets = sqlite3.connect(":memory:", check_same_thread=False), []

    @classmethod
    def load(cls, parts):
        """From what the reader made of a sheet: "# name", then one "| a | b |" line per row."""
        out = cls()
        for label, text in parts:
            title = re.match(r"# (.+)", text)
            rows = [[c.strip() for c in l[2:-2].split(" | ")] for l in text.split("\n") if l.startswith("| ") and l.endswith(" |")]
            if rows:
                out.add(title[1].strip() if title else label or "Sheet", rows)
        return out

    def add(self, title, rows):
        full = [sum(map(bool, r)) for r in rows]
        wide = max(full[:200])
        # the header is the first well-filled row of words: a title or a date may stand above it
        top = next((i for i, r in enumerate(rows[:20]) if full[i] >= max(2, 0.6 * wide) and sum(number(c) is not None for c in r) <= full[i] / 4), None)
        if wide == 1:
            top = 0
        width = max(map(len, rows))
        head = rows[top] if top is not None else [f"column {i + 1}" for i in range(width)]
        body = [r for r in rows[0 if top is None else top + 1:] if r != head]
        summed = lambda r: TOTAL.fullmatch(first := next(filter(None, r), "")) or re.match(r"(?:sub|grand)?[ -]?totals?\b", first, re.I) and sum(map(bool, r)) <= max(2, wide / 2)
        kept = [r for r in body if not summed(r)]  # or everything would be counted twice
        taken, name = set(), f"t{len(self.sheets) + 1}"
        units = [unit([r[i] for r in kept if i < len(r) and r[i]]) for i in range(width)]
        kept = [[re.sub(rf"\s*{re.escape(u)}s?$", "", c, flags=re.I) if u and len(c) <= 60 else c for c, u in zip(r + [""] * (width - len(r)), units)] for r in kept] if any(units) else kept
        cols = [slug(" ".join(filter(None, [head[i] if i < len(head) else "", u and f"in {u}s"])), taken) for i, u in enumerate(units)]
        cells = [[(c if (n := number(c)) is None else n) if c else None for c in r + [""] * (width - len(r))] for r in kept]
        kinds, odd = [], {}
        for i, c in enumerate(cols):
            filled = [r[i] for r in cells if r[i] is not None]
            words = sum(isinstance(v, str) for v in filled)
            kinds.append("REAL" if filled and words <= 0.2 * len(filled) else "TEXT")
            if kinds[-1] == "REAL" and words:
                odd[c] = words
            if kinds[-1] == "TEXT":  # as it stands in the sheet
                for r, raw in zip(cells, kept):
                    r[i] = (raw[i] if i < len(raw) else "") or None
        for i in range(width):  # dates in words get a column beside them that can be compared
            days = [r[i] and kinds[i] == "TEXT" and day(r[i]) for r in cells]
            if any(days) and sum(map(bool, days)) >= 0.8 * sum(r[i] is not None for r in cells):
                cols.append(slug(f"{cols[i][:34]}_date", taken))
                kinds.append("TEXT")
                cells = [[*r, d or None] for r, d in zip(cells, days)]
        # without a declared type whole numbers stay whole
        self.db.execute(f"CREATE TABLE {name}({', '.join(c + (' TEXT COLLATE NOCASE' if k == 'TEXT' else '') for c, k in zip(cols, kinds))})")
        self.db.executemany(f"INSERT INTO {name} VALUES({','.join('?' * len(cols))})", cells)
        self.sheets.append({"table": name, "title": title, "rows": len(kept), "totals": len(body) - len(kept), "columns": list(zip(cols, kinds)), "odd": odd, "dates": cols[width:]})

    @property
    def rows(self):
        return sum(s["rows"] for s in self.sheets)

    def notes(self):
        """What a reader of the result should know."""
        return [f"{s['totals']} total row{'s' * (s['totals'] > 1)} of {s['title']} left out" for s in self.sheets if s["totals"]] + \
               [f"{n} cell{'s' * (n > 1)} in {c} of {s['title']} {'are' if n > 1 else 'is'} not a number and not counted" for s in self.sheets for c, n in s["odd"].items()]

    def outline(self):
        """The tables as the model gets to know them: columns, a few rows, and the values of columns that hold only a few."""
        out = []
        for s in self.sheets[:12]:
            t, few = s["table"], []
            for c, k in s["columns"][:40]:
                if k == "TEXT":
                    v = [str(r[0])[:40] for r in self.db.execute(f"SELECT DISTINCT {c} FROM {t} WHERE {c} IS NOT NULL LIMIT 31")]
                    few += [f"{c}: {', '.join(v)}"] if 0 < len(v) <= 30 else []
            out.append(f"Table {t} (sheet {s['title']}, {s['rows']} rows): " + ", ".join(f"{c} {k}" for c, k in s["columns"][:40]) +
                       "\nFirst rows:\n" + "\n".join(" | ".join(str(v)[:60] for v in r) for r in self.db.execute(f"SELECT * FROM {t} LIMIT 3")) +
                       ("\nAll values of " + "; of ".join(few) if few else ""))
        return "\n\n".join(out)

    def run(self, sql):
        """(columns, rows) of one SELECT. The model wrote it, perhaps misled by the sheet: it may read these tables and nothing else."""
        sql = re.sub(r"^\s*```\w*|```\s*$", "", sql.strip()).strip().rstrip(";")
        ok = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
        end = time.monotonic() + SECONDS
        self.db.set_authorizer(lambda what, *a: sqlite3.SQLITE_OK if what in ok else sqlite3.SQLITE_DENY)
        self.db.set_progress_handler(lambda: time.monotonic() > end, 10000)
        old = self.db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
        try:
            c = self.db.execute(sql)
            if not c.description:
                raise ValueError("not a SELECT statement")
            rows = c.fetchmany(ROWS + 1)
            return [d[0] for d in c.description], rows
        except (sqlite3.Error, sqlite3.Warning) as e:
            raise ValueError(str(e)) from None
        finally:
            self.db.set_authorizer(None)
            self.db.set_progress_handler(None, 0)
            self.db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, old)
