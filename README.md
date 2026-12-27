![RAGME answering with its source, writing and revising a document, and asking before it moves a file](docs/demo/ragme-1.0.1.gif)

# RAGME

An on-device assistant for macOS. It searches your documents, answers in English with the passage
each claim rests on, writes English Word documents, and carries out file tasks. Nothing leaves the Mac.

Current version: **1.0.2**. [What changed in each version](#versions). The film shows the real app, still in version 1.0.1, with made-up documents; waiting is shortened.

## Install

Open **Terminal**, paste this line and press Return:

```sh
curl -fsSL https://github.com/hoeio/RAGME/releases/latest/download/install.sh | sh
```

It downloads about 5.6 GB once, then opens RAGME. Choose the folder it may read, and ask.
Later, open **RAGME** from Spotlight. To update, quit RAGME and run `~/.local/share/ragme/install.sh`: your folders, index and models stay.
From 1.0.2 on, that copy checks each update against the key you already have and refuses one that is altered, unsigned or older. The first install has nothing to check against but GitHub itself.

Needs a Mac with Apple Silicon (M1 or newer), macOS 14 or newer and 8 GB of free disk space. Built and measured on an M4 Pro with 24 GB (macOS 15.3); other Macs are untested.

Closed the tab? Open RAGME again and the window comes back. Quit from the documents window (top right), or close the Terminal window.

To remove it: `rm -rf ~/.local/share/ragme ~/Applications/RAGME.app ~/.ragme`

## What it does

| Mode | What it does |
|---|---|
| Ask | Quick cited answer. If nothing is found, or the answer rests on reasoning, it takes a second, wider look and replaces the quick answer. Until then the text is grey and marked as a draft |
| Write | Collects facts, writes a document with citations, corrects wrong sums and past dates written as still to come, saves it as .docx in `~/Documents/RAGME Output` with the quoted passages listed at the end |
| Do | Finds and reads files, calculates, creates files, drafts emails, makes calendar files. Moving or deleting waits for your click |

Reads `.md .txt .eml .html .csv .tsv .docx .xlsx .pptx .pdf .odt`, the old `.doc .xls .ppt .rtf`, and scanned PDFs through the text recognition built into macOS.
Files it cannot read (locked, damaged, Word 95, not in English) are listed under Documents, never skipped silently.
**Check figures from a scan against the page:** in poor or tightly set print a digit, comma or point can be misread. The source card says when a passage came from a scan.

- **Long documents.** For a total, a highest or lowest, a count, a complete list or a summary, RAGME goes through the whole document instead of its closest passages, shows how far it is, and can be stopped. Code works out the figure. "Chapter 13" or "pages 10 to 20" is read in full. Totals over a spreadsheet are worked out over every row. A line under the answer says what was checked, and warns when something could not be read.
- **Where to look.** The button beside Send limits a request to chosen folders or documents. Nothing else is searched or read, and if the answer is not there RAGME says so.
- **Revise.** After a document is written, say what to change: "shorten the second paragraph", "rewrite it for the board". Untouched parts keep their words and citations, changes are marked in blue where they were made, and each changed part has its own Undo. Every version is a new file. "Revise this" picks up an earlier one.
- **History.** Finished requests are kept on this Mac and survive a reload. A saved answer keeps the passages it quotes, even after you remove their folder, until you delete it under History.
- **Word template.** Under Documents, choose your company's `.docx` or `.dotx`. Header, footer, margins and styles are kept. Put `{{content}}` where the text should go, or it replaces the body. RAGME works on a copy.

While RAGME works, the Sources panel shows it: a map of the documents each search finds, and the pages being read at that moment.
Then every citation gets its exact quote and the grounds that decided it, such as "Passage contains 12 May" or "Closest in meaning". These come from the code that matches sentences to passages, not from the model.
Click a citation number, a document on the map or a card to light up all three. Edited files are picked up when you return to the window.

**How long it takes** on an M4 Pro, in 28 requests: a quick answer 2 to 3 seconds, an answer that takes a second look 12 to 21, a document 12 to 27, a task 10 to 32. The text starts to appear earlier. A question about the whole of a 160-page document took 40 seconds to 2 minutes on a busy Mac, and 5 where nearly every page counts, a summary of 40 pages 2 to 3 minutes, a total over a spreadsheet 5 to 8 seconds. If you pause while typing the first question of a conversation, its answer starts almost at once.

## What is enforced by code, not by asking the model

- **No network.** macOS refuses every outside connection, including DNS, for the app, the document reader and the AI engines. The engines have no TCP port.
- **Each part locked up by itself** (`sandbox/`). Every document is read in a process of its own that can open no other file, start no program, write nothing you keep, and is stopped when it takes too long or too much memory. The app can start no program and cannot touch hidden folders, your Library folder (keys, passwords, mail, browsers) or its own code; iCloud Drive and other cloud folders stay available. Only a small launcher (`ragme/launcher.py`) is outside, with a fixed list of things it does.
- **No unapproved change.** Move and delete run only from your click, with the exact file shown, and only if it has not changed since. Delete means Trash. There is no send function: you read the draft in the app, then open it in Mail.
- **No orders from documents.** Moving or deleting a file or drafting an email is refused unless your own request asks for it, whatever a document says. Hidden text, invisible characters and forged control marks are taken out, and passages that address an AI in the usual wording are not shown to the model. Such documents are listed under Documents. A draft tells you which document its address came from.
- **Harmless files.** Formulas in a `.csv` become text, and pictures from the web in a `.md` are not loaded.
- **No invented facts in files.** Dates, amounts and addresses that appear in neither your request nor the documents are rejected; figures still unexplained after two tries are flagged. Blanks such as `[Your Name]` are pointed out under the file.
- **No false "done".** If a step failed, the app says so even when the model claims success.
- **Only your folders.** Paths outside them, links and `..` are refused.

**Long documents, what to check.** The figures an answer rests on are each found in the passage they come from, but an item can still be missed: compare the number of items under the answer with what you expect. In a table of a summary, a cell without a citation number is worth a look. Totals across several files are not added up, and a file over 50 MB is not read.

**What this cannot do.** A program already running under your account can read your documents without RAGME. No filter finds every planted order, and white or tiny text in a PDF is not detected: check a flagged document, and any address, before you act on it. Your index and history are not encrypted, so turn on FileVault in case the Mac is lost.

## Versions

### 1.0.2 (27 December 2026)

**Safer**
- **Separate sandboxes** for the app, the engines and each document being read. In 1.0.1 one sandbox held them all, and code that took over RAGME through a hostile file could have started another program outside it.
- **Planted orders:** a document could forge the marks that tell the model who is speaking. They are broken now, hidden text is removed, and suspicious documents are flagged. Moving a file needs your own words too.
- **Files that never end:** a 5 KB workbook could keep RAGME reading without end. Reading now has limits.
- **Signed updates** that cannot be swapped or rolled back.
- Formulas and web pictures in files RAGME writes do nothing.

**Long documents**
- **Read as a whole when the question needs it.** Before, a total or a complete list from a long document rested on a few passages, and nothing said so: 0 of 4 such questions came out right.
- **Spreadsheet totals** over every row, without the total rows already in the sheet.
- **First reading** shows its progress inside a large file and continues after an interruption. An edited file is read again only where it changed.
- **Dates and limits** in such questions ("which leases end in 2028", "after 1 January 2032") are compared as dates by code, and a search that finds nothing is checked once more. Before, a list could come back with 6 of 10 items.
- **A document that reaches its length limit** says so and ends at a whole sentence, and the limit is higher. Before, it just broke off.
- **In Do** as well: a task about the whole of a long file goes through it first. Before, a total or list was made from the few passages at hand.

**Faster and lighter**
- **First reading:** 46 short documents in 12.8 s instead of 16.3, 200 notes in 8.4 s instead of 15.0, a 24-page scan in 9.1 s instead of 13.7 (M4 Pro). The next file is read while the last one is worked in.
- **Questions on a long document** take about 11% less time, other requests 1 to 4% less. Answers and documents kept their wording in our tests; 4 of 27 tasks were worded differently, with all 27 done.
- **At rest** the engines wake the processor 4 times a second instead of 428. In exchange the first word comes about 0.1 s later.
- **After a pause** the engines load while you type, all at once.
- Coming back to the window no longer loads the whole index again when nothing changed.

**Changed:** the index is built again once, by itself. Hidden folders and most of the Library folder can no longer be shared.

**Not measured again:** the quality scores below. They belong to 1.0.0. On the development set (123 questions, 18 documents, 27 tasks) answers and documents were word for word as before.

### 1.0.1 (26 December 2026)

**New**
- **Evidence you can see.** The Sources panel maps the documents each search finds and shows the pages being read, then the exact quote behind every citation and why it was chosen. Before, a click on a number showed the passage only.
- **Revise a document** in place, with changes marked, an Undo for each, and a new file for every version.
- **Scanned PDFs and old Office files** (`.doc .xls .ppt .rtf`), which 1.0.0 listed as unreadable.
- **Where to look:** limit a request to chosen folders or documents.
- **History** of finished requests, kept on this Mac until you delete it.
- **Word template:** documents in your company's own `.docx` or `.dotx`.
- **A new, minimal design,** with mint for evidence and blue for edits.

**Better**
- **Faster, with the same wording.** Median time per request: questions -21%, documents -18%, tasks -25%, against the version just before the speed work. A small draft model guesses the next words and the chat model checks them, the first question is read while you type, and repeated work is done once.
- **Documents:** wrong sums and past dates written as still to come are corrected, and the quoted passages are listed at the end. In 18 development documents, sentences that put a past date in the future fell from 8 to 3.

**Safer**
- Damaged or hostile old Office files cannot make RAGME work or grow without limit.
- A Word template that would fetch something from outside is refused.

**Not measured again:** the quality scores below. They belong to 1.0.0.

### 1.0.0 (24 December 2026)

The first release.
- **Ask, Write and Do:** cited answers, Word documents with citations, and file tasks.
- **Runs entirely on the Mac,** with every outside connection refused by macOS itself.
- **Moving and deleting wait for your click,** and there is no way to send anything.
- **Reads** `.md .txt .eml .html .csv .tsv .docx .xlsx .pptx .pdf .odt`.
- **Installs with one line,** with every engine and model file checksummed.

Measured once on questions, documents and tasks kept apart from development:

| | 1.0.0 |
|---|---|
| Comprehension | 95.6% |
| Citations that point to the right passage, answers | 95.2% and 96.2% (two AI judges) |
| Says so when the documents hold no answer | 30 of 30 |
| Tasks done | 20 of 20 |
| First text, answered questions | 1.69 s (median) |

The sample is small and the documents are made up, so expect less from messy real files. All figures and their limits are in [eval/RESULTS.md](eval/RESULTS.md).

## Measure

```sh
./ragme.sh test_ragme.py              # safety checks, seconds, no models
.venv/bin/python test_sandbox.py      # attacks from inside the sandboxes of the reader, the text recognition and the engines
./ragme.sh eval/run.py dev            # search, ask, write, do
```

For a release: raise the version in `pyproject.toml` and `uv.lock`, and add it to [Versions](#versions); the safety checks fail until these match. After the release, run `node docs/demo/record.mjs` to film the new version. The film may be one version behind, not two. `./release.sh` builds and signs the package; keep its key off GitHub.

Add one of `search ask write do` to run a part. `eval/heldout` is the final test: do not read it or tune on it. `.venv/bin/python eval/validate.py` checks the labels. See `eval/RESULTS.md`.

## Layout

`ragme/launcher.py` starts everything in its sandbox, `engine.py` models, `reader.py` one document to text, `legacy.py` old Office files and scans, `index.py` search, `history.py` past conversations, `assistant.py` the three modes, `server.py` + `ui.html` the app.
Your index, history and template are in `~/.ragme` (readable only by you). Delete that folder to erase everything RAGME remembers.
Models leave memory after 10 idle minutes (`RAGME_IDLE`, in seconds).

## From source

```sh
git clone https://github.com/hoeio/RAGME && cd RAGME
./setup.sh     # the only step that uses the network; every engine and model file is checksummed
./ragme.sh
```

## License

MIT, see `LICENSE`. Setup downloads these separately, under their own licenses: [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT),
[Gemma 4 E4B](https://huggingface.co/unsloth/gemma-4-E4B-it-qat-GGUF) (Apache 2.0) with its [draft model](https://huggingface.co/ggml-org/gemma-4-E4B-it-GGUF) (Apache 2.0), [bge-m3](https://huggingface.co/gpustack/bge-m3-GGUF) (MIT),
[bge-reranker-v2-m3](https://huggingface.co/gpustack/bge-reranker-v2-m3-GGUF) (Apache 2.0) and [uv](https://github.com/astral-sh/uv) (MIT or Apache 2.0).
The company, people and documents in `eval/corpus` and `eval/old` are made up.
