# RAGME

An on-device assistant for macOS. It searches your documents, answers in English with the passage
each claim rests on, writes English Word documents, and carries out file tasks. Nothing leaves the Mac.

## Install

Open **Terminal**, paste this line and press Return:

```sh
curl -fsSL https://github.com/hoeio/RAGME/releases/latest/download/install.sh | sh
```

It downloads about 5.6 GB once, then opens RAGME. Choose the folder it may read, and ask.
Later, open **RAGME** from Spotlight. Run the same line again to update.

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

- **Where to look.** The button beside Send limits a request to chosen folders or documents. Nothing else is searched or read, and if the answer is not there RAGME says so.
- **Revise.** After a document is written, say what to change: "shorten the second paragraph", "rewrite it for the board". Untouched parts keep their words and citations, changes are marked in blue where they were made, and each changed part has its own Undo. Every version is a new file. "Revise this" picks up an earlier one.
- **History.** Finished requests are kept on this Mac and survive a reload. A saved answer keeps the passages it quotes, even after you remove their folder, until you delete it under History.
- **Word template.** Under Documents, choose your company's `.docx` or `.dotx`. Header, footer, margins and styles are kept. Put `{{content}}` where the text should go, or it replaces the body. RAGME works on a copy.

While RAGME works, the Sources panel shows it: a map of the documents each search finds, and the pages being read at that moment.
Then every citation gets its exact quote and the grounds that decided it, such as "Passage contains 12 May" or "Closest in meaning". These come from the code that matches sentences to passages, not from the model.
Click a citation number, a document on the map or a card to light up all three. Edited files are picked up when you return to the window.

## What is enforced by code, not by asking the model

- **No network.** `sandbox.sb` makes macOS refuse every outside connection, including DNS, for the app and the AI engines. The engines have no TCP port.
- **No unapproved change.** Move and delete run only from your click, with the exact file shown, and only if it has not changed since. Delete means Trash. There is no send function: you read the draft in the app, then open it in Mail.
- **No orders from documents.** Deleting a file or drafting an email is refused unless your own request asks for it, whatever a document says.
- **No invented facts in files.** Dates, amounts and addresses that appear in neither your request nor the documents are rejected; figures still unexplained after two tries are flagged. Blanks such as `[Your Name]` are pointed out under the file.
- **No false "done".** If a step failed, the app says so even when the model claims success.
- **Only your folders.** Paths outside them, links and `..` are refused.

## Measure

```sh
./ragme.sh test_ragme.py              # safety checks, seconds, no models
./ragme.sh eval/run.py dev            # search, ask, write, do
```

Add one of `search ask write do` to run a part. `eval/heldout` is the final test: do not read it or tune on it. `.venv/bin/python eval/validate.py` checks the labels. See `eval/RESULTS.md`.

## Layout

`ragme/engine.py` models, `index.py` parsing and search, `legacy.py` old Office files and scans, `history.py` past conversations, `assistant.py` the three modes, `server.py` + `ui.html` the app.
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
