# Large documents: plan

**Goal:** right answers about the whole of a long document. **Spec:** `../specs/2026-12-26-large-documents-design.md`

**Constraints:** English only; no new dependency; no text of a document reaches the model except through `context`/`disarmed`; the 123 questions, 27 tasks and 18 documents of the development set may not get worse; nothing is committed without the user's word.

- [x] 1. Trial on the handbook and sheet: speed of a stretch, quality of notes, quality of SELECT statements. Choose the stretch size from it.
- [x] 2. `ragme/tables.py`: `load(parts) -> Tables`, `Tables.outline()`, `Tables.run(sql) -> (columns, rows)`. Tests: title rows above the header, total rows, money and text numbers, two sheets, refused statements (ATTACH, PRAGMA, INSERT, endless recursion).
- [x] 3. `assistant.py`: `part_of`, `sweep`, `tally`, wired into `ask` and `write`; `note` in the done event. Tests with a scripted model: every passage is shown once, invented figures are dropped, code does the sum, a named part, Stop between stretches.
- [x] 4. `study_file` and the honest `read_file`. Test both.
- [x] 5. `index.py`: progress inside a file, kept passages, one vector per large-table passage. Tests: interrupted and continued, edited, folder removed while kept passages exist.
- [x] 6. `ui.html`: the note under an answer. Look at it in a browser.
- [x] 7. Repeat the trial with fresh made-up documents (another seed, .docx and .pdf too), then the whole development evaluation. README and RESULTS.

**Review focus:** a question that only sounds like a total ("total of order PO-100037"); a total row in the sheet; a table with a title above the header; a chapter number that also stands in the table of contents; orders planted in the middle of a long document.
