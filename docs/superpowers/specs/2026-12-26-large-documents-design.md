# Large documents

**Why.** In a long document RAGME finds a single fact well, but answers questions about the whole of it from a few passages, and says so nowhere. Approved by the user on 26 December 2026: a correct answer after 1 to 2 minutes is better than a quick wrong one.

## What was found
A made-up handbook (426,000 characters, about 160 pages) and a sheet of 20,000 rows, beside the 46 documents of the corpus:
- Single facts: 16 of 16 right. Highest, total, list: 0 of 4, each stated with confidence (57,403 instead of 2,947,448).
- A summary named 8 of 30 sites; a summary of one chapter had 8 of its 15 costs.
- In a task, `read_file` showed the first 3% of the handbook.
- First reading: 54 s for the handbook and the corpus, 174 s for the sheet. Nothing showed progress inside a file, and an interruption lost all of it.
- The evaluation corpus holds no long document, so none of this had been measured.

## Approaches
1. **Read it all when the question needs it (chosen).** Exact, at the price of time, only for such questions.
2. Summaries made in advance: quick answers, but slow indexing, and what a summary leaves out is lost.
3. A larger context: simple, but more memory, and hundreds of pages still do not fit.

## Design
- **When.** The request asks for a total, extreme, count, complete list or summary, and its central document is too long to be shown whole. Everything else keeps today's path and speed.
- **Totals, extremes, counts, lists** (`items_in` in `ragme/assistant.py`). The model first says what the passage of one item states ("budget of a chapter"). The reranker scores every passage of the document against that; the likeliest are read closely, down to the last clear drop in the scores and on from there until a stretch turns up next to nothing. For each passage the model must answer, in a fixed form, whether it states the thing, and with what name and figure. A figure that is not in the passage is dropped and the answer says how many were. Code then works out the result from the items with one SELECT.
- **Summaries** (`notes_on`). The document is read in order. Every passage gets its own line of notes, with equal room, so that the end counts as much as the start. Words around a figure that is not in the passage are dropped. The text is written from the notes; citations point to the real passages.
- **A named part.** "Chapter 13", "section 4.2", "pages 10 to 20" limits the reading to that part, all of it.
- **Tables** (`ragme/tables.py`). For .xlsx, .xls, .csv and .tsv the model writes one SELECT statement; SQLite, in memory and allowed only to read, runs it over every row. Total rows are left out. The answer shows how many rows it rests on and the statement's meaning can be checked in the source card.
- **Honest.** The status shows how far the reading is, and Stop works between stretches. The answer says what was read or checked, and how much was read closely. Where only the closest passages of a long document were used for such a request, it says that instead.
- **Tasks.** `read_file` says how much it shows; a new tool, `study_file`, answers a question from the whole file in the same way. It is offered only where a long file is in play, because one tool more changed how the model did other tasks. If the model starts to calculate or write from a few passages of such a file, code turns it back once.
- **First reading.** Progress inside a large file. Finished passages are kept, so an interrupted file continues, and an edited one is read again only where it changed. A large table gets one vector per passage instead of several.

Not included: totals over many separate files; files over 50 MB; charts and pictures.
