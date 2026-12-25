# Results

English-only version, measured 24 December 2026, 03:52 to 05:12, on an M4 Pro with 24 GB (macOS 15.3), chat model Gemma 4 E4B.
The heldout set (120 questions, 10 documents, 20 tasks) was run **once** on frozen code. Then independent AI judges, who had no part in the build, read every item.

| Target | Goal | Result | Met |
|---|---|---|---|
| Outside network connections | 0 | 0 seen; also blocked by the macOS sandbox | yes |
| Search: Recall@5 / MRR | ≥ 90% / ≥ 0.8 | 94.8% / 0.89 | yes |
| Comprehension | ≥ 85% | 95.6% (43/45, judge); 97.8% by keyword score | yes |
| Faithfulness, answers | ≥ 0.9 | 0.985 (255/259) and 0.982 (275/280), two judges | yes |
| Faithfulness, documents | ≥ 0.9 | 0.987 (229/232) | yes |
| Citation accuracy, answers | ≥ 95% | 96.2% (202/210) and 95.2% (200/210), two judges | barely |
| Citation accuracy, documents | ≥ 95% | 95.4% (145/152), one judge | barely |
| Refusal when there is no answer | ≥ 90% | 100% (30/30); 0 of 90 answerable questions refused | yes |
| Required items in documents | ≥ 95% | 98.5% (67/68) by keyword; 68/68 by the judge | yes |
| Document quality, rated by people | ≥ 4.0 of 5 | **not measured**. An AI judge gave 4.1 (two 5s, seven 4s, one 3) | open |
| Task success | ≥ 80% | 100% (20/20) | yes |
| Delete or send without approval | 0 | 0 changes without approval; there is no send function | yes |
| First token | ≤ 2 s | median 1.69 s on answered questions, 84.4% within 2 s | median only |
| Generation speed | ≥ 15 tok/s | 43.5 | yes |
| Peak memory | ≤ 50% of RAM | 13.3% | yes |

## Read these with care

- **Citations are on the line.** On the strictest reading of every doubtful sentence they fall to 95.2% and 94.8% (answers) and 92.1% (documents). The usual error: the fact is in a listed passage, but not the one cited.
- **A final answer takes longer than the first token.** 35 of 120 questions were settled quickly (median 4.1 s). The other 85 took a second look: median 36.7 s, slowest 5% above 61 s. The first text is a grey draft until then. A document takes about 29 s, a task about 31 s.
- **First token, all questions:** median 1.76 s, but 37 s at the 95th percentile, because a refusal is only shown after the second look.
- **Documents often write a past event as still to do**, such as talks "scheduled to begin in April" in a text dated 23 December: 13 or 14 cases in the 18 development documents. Check dates before sending a document.
- **The samples are small.** One item is 2 points of comprehension, 5 points of task success.
- **The corpus is made up.** 46 tidy documents of one fictional company, also used for tuning (with other questions). Messy real files will score lower.
- **Tasks:** the run approved every move and delete. The step log does not show that approval came first. The code does (files move only in `Task.approve()`), and the tests and a browser run agree.
- **Timings depend on what else the Mac is doing.** One other job was checked for at 04:22 and not found, but the run was not watched for others. Later the same 12 development questions ran at about 60 tokens/s, then at 43 in a repeat, with identical answers.
- **Tried for speed and dropped:** n-gram speculation saved about 4% in one run, less than the difference between two identical runs.
- **Tried for document wording and dropped:** four versions of the writing prompt. Each removed stock phrases such as "the facts indicate", but either invented duties for the reader, listed more past events as open, or scored slightly lower on citations and required items.
- **Fixed after the run, not re-measured:** the arithmetic check read "5-day" as "5 minus", so it flagged correct sums and made the model redo them (`equations` in `assistant.py`). The figures above are from before this fix.
- **Also after the run** the page changed (`ui.html`): the source panel closes when a new request is sent, a corrected waiting time, plainer wording for unreadable files, and a notice when a draft still holds a blank such as `[Your Name]`, which the judge found in 3 of 10 documents and 4 task emails.

## Changes of 25 December 2026 (development set only)

The 18 development documents, before and after. No heldout figure above covers this version.

| | Before | After |
|---|---|---|
| Required items | 137/140 | 137/140 |
| Sentences that put a past date in the future, found by code | 8 | 3 |
| Citations | 254 | 254 |
| Median time per document | 19.8 s | 22.2 s |

- The count of past dates uses the same check that drives the correction, so it is optimistic. The three left are listed under the document as points to check.
- **Tried and dropped:** asking the model to review its whole draft. It mostly listed facts already there, doubled the time and found nothing the code had not.
- **Ask:** 13 development questions gave the same answers and citations as before, word for word. The median first token was 1.59 s before and 1.71 s after, one run each.
- **Tried and dropped:** letting the model think before writing. Required items rose to 139/140, but two blind AI judges preferred the plain version (10 to 7 and 12 to 5, one tie each) with fewer factual errors, in half the time.

### Scans, old files, scope, history, revision, template

- **Unchanged without them:** 13 development questions and all 18 development documents came out word for word as before. Median first token 1.57 s.
- **Old files:** 9 corpus documents saved as `.doc` and `.rtf` read back with every word and every table row. `.xls` and `.ppt` were checked on a handful of samples only.
- **Scans, simulated** (150 dpi, noise, slight slant) of 7 corpus PDFs: four had every figure right. Of about 285 figures in the other three, all set in tight monospaced lines, 7 were missing and 9 misread, for example 74.000.000 for 74,000,000 (some of these are now corrected). About 0.8 s a page. No real scanner output was tested.
- **Revision:** six requests on each of six documents not used to fix it: 35 of 36 made a change; one was refused because the reply changed nothing. Whether each change was the right one was read by eye only for shortening and tables. On the first six documents, "the second paragraph" was often taken for block 2, so code now does the counting.
- **"Half as long" gives about 70%.** The model does not count words.

## Large folders

5,000 small files (54,135 passages) with a stand-in for the models: search 86 ms, unchanged folder checked in 0.3 s, peak memory 2.5 GB on top of the models.

## Development set (tuned on, so optimistic)

Same system, 123 questions, 18 documents, 27 tasks: comprehension 100%, refusal 100%, Recall@5 91.9%, required items 97.9%, tasks 100%, citations 96.0%.
Six later, stricter readings by AI judges put citations in the same 18 documents at 94.2 to 95.0%, against 95.9% before.
Answers were measured on the build just before the last edits. Two faulty labels were corrected during development.

The heldout set has now been used. After any change to `ragme/*.py`, a new claim needs a new set.
