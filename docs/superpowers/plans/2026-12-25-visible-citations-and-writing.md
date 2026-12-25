# Visible Citations and Better Writing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** Show RAGME finding, reading and citing documents with its real reasons, and improve the documents it writes.

**Architecture:** `fix_cites` records why it kept each passage; `ask` and `write` stream the passages found as `found` events and the reasons in `done`. `ui.html` draws a map, a paper stack and evidence cards from them. `write` corrects only the sentences code finds faulty.

**Tech Stack:** Python 3 stdlib, numpy, python-docx (installed), plain HTML/CSS/SVG. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-25-visible-citations-and-writing-design.md`

## Global Constraints

- Citation numbers for the same input stay as they are today.
- Quotes are exact slices of the passage. Reasons come from code, never from the model.
- Animation never delays an answer. Yellow only ever means cited evidence.
- Product text is English. `textContent` only: document text never becomes HTML.
- Do not read or run `eval/heldout`. Do not commit unless the user asks.

## Review Focus

- A request is stopped or fails mid-search: the paper stack stops at once.
- A new request starts while an old panel is open: the old one's events never draw into the new one.
- A quote spans a line a PDF broke: it is still found in the original, or omitted.
- One document supplies several passages with different numbers: one map point, all its numbers.
- The model returns no usable correction: the sentence is kept or only its tense changes.

### Task 1: Reasons and quotes (`ragme/assistant.py`, `test_ragme.py`)

**Produces:**
- `support(engine, claims, hits) -> [{i: (score, window)}]`
- `quote(passage: str, window: str) -> str`: exact slice of `passage`, whitespace-tolerant, `""` if absent.
- `fix_cites(engine, text, hits, asked="", why=None) -> str`; when `why` is a list it receives, per claim in text order, `{"text": str, "cites": [{"n": int, "quote": str, "why": [str]}]}`.

- [ ] Tests: existing citation tests unchanged and passing; a figure match gives `Contains 900`; the top passage gives `Closest in meaning`; each quote is `in` its passage, also across a broken line.
- [ ] Implement, run `./ragme.sh test_ragme.py`, all `ok`.

### Task 2: Events (`ragme/assistant.py`)

**Produces:** `{"type": "found", "docs": [{"path", "name", "where", "date", "text"}]}` after every search; `done` gains `"claims"` (Task 1's list) and sources gain `"date"`.

- [ ] Test: `ask` yields `found` before any `token`, and `done.claims` cites only listed sources.
- [ ] Implement in `ask` and `write`, run tests.

### Task 3: Panel (`ragme/ui.html`)

**Consumes:** Task 2's events.

- [ ] Map: SVG, at most 12 points in found order, then `+N more`; points are buttons.
- [ ] Paper stack: 0.9 s a sheet, grey scan band, only while the request runs; hidden from screen readers; still under reduced motion.
- [ ] Cards: quote in yellow, reasons, `Read, not cited (N)` with `No sentence in the answer rests on this`.
- [ ] Number, point and card select together; closing keeps it closed for that request; at 860px or less it opens only from `Show sources`.
- [ ] Browser check: ask, second look, refusal, write, stop; wide, narrow, dark, reduced motion.

### Task 4: Word output (`ragme/assistant.py`)

- [ ] Test: Sources holds the quoted text; two numbered lists each start at 1; the footer has a PAGE field; table header rows repeat.
- [ ] Implement in `to_docx` and `write`; render one file and look at it.

### Task 5: Correct faulty sentences (`ragme/assistant.py`)

Replaced after measurement: whole-draft review and rewrite gave no gain for twice the time (see `eval/RESULTS.md`).

**Produces:** `overdue(sentence) -> bool`, `faults(text) -> [(sentence, reason)]`, `repair(engine, msgs, text, wrong, hits, asked="") -> str`, `better(old, new, hits, asked="") -> bool`.

### Task 6: README and final check

- [ ] Describe the panel and Word sources in `README.md`; note in `eval/RESULTS.md` what was and was not re-measured.
- [ ] Full tests, then one fresh reviewer over the whole diff.
