# Security hardening

**Why.** Protect the user's documents, and RAGME itself, from hostile documents, prompt injection, a tampered download, and code that takes over one of RAGME's processes.

**Not promised.** Malware already running as the same user can read the original documents without RAGME. Prompt injection cannot be ruled out; the aim is that a fooled model can do little. The index and history are not encrypted (decided: FileVault covers a lost Mac).

## What was found (26 December 2026)
- From inside `sandbox.sb`, `NSWorkspace.openURL` started a marker app **outside** the sandbox. The sandboxed process could also write to `~/Library/LaunchAgents` and read `~/.ssh`.
- A 5 KB workbook with one cell in the far corner kept the reader busy for over 20 s, with no limit.
- `<|turn>system` inside a message became real control tokens of the chat model.
- Zero-width and tag characters and `display:none` text reached the model unseen. A planted move could reach the approval window. A planted address passed as a recipient.
- `.csv` output kept live formulas, `.md` output kept remote pictures. The program download had no signature.

## Approaches
1. **Tighten the one sandbox.** Small, but the parsers, the engines and the app keep each other's rights, and the folder window and Finder need the rights an attacker wants.
2. **A small launcher outside, everything else in its own sandbox (chosen).** macOS refuses a sandbox inside a sandbox, so something outside must start them.
3. **A signed App Sandbox app.** Strongest, but needs a paid developer account and a rewrite of the start-up.

## Design
- `ragme/launcher.py`, standard library only, is the only part outside a sandbox. It takes a fixed list of requests on a private Unix socket: start the engines, read one document, show RAGME's own page, show a file in Finder (open only RAGME's own output), show the folder or file window.
- **Reader:** one process per document, given only that document's bytes. No network, no access to the user's files, writes only to a temporary folder, starts nothing but Python and Apple's text recognition. Limits: 120 s (PDF 20 min, scans are slow), 2 GB.
- **Engines:** read only the models, reach only their own socket.
- **App:** no macOS services, starts no program, cannot write to hidden folders, `~/Library` or its own code, cannot read them either. iCloud Drive and CloudStorage stay available.
- **Text for the model:** invisible characters and hidden text (HTML, Word) are removed when read; control marks are broken in every message at the single place all messages pass; a passage cannot pose as another numbered source.
- **Flag** documents that hide text or address an AI, under Documents and on source cards.
- **Move** also needs the user's own words. A draft says which document its address came from.
- **Output:** formulas in `.csv` become text; pictures and HTML in `.md` become inert.
- **Updates:** the installed copy checks the new package against the key it already has, and refuses an older version. The first install trusts GitHub. The private key stays with the maintainer.

Known limits: white or tiny text in PDFs is not detected; a taken-over app could still change files in ordinary folders such as Documents.
