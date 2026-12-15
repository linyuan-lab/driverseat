# DriverSeat public design

## Components and seats

`driverseat.py` implements the discussion engine using the Python standard library. `desktop/app.py` provides a pywebview bridge and launches the engine in a subprocess; `desktop/ui.html` renders the local interface. `desktop/detect.py` discovers agent executables, queries available model catalogs where supported, and opens interactive login terminals when requested.

A table has two independently configurable seats. The driver organizes the question, maintains the shared premise block, and synthesizes a conclusion. The worker contributes responses, checks premise accuracy, and proposes alternatives. Each seat can use any supported preset or a custom adapter; the same tool can occupy both. Model, supported effort level, and supported named account selection belong to each seat.

## Tables as files

A discussion is a directory, not a database record. Files are UTF-8 and remain readable without the desktop application. The engine uses atomic replacement for mutable state files, exclusive-create writes (`xb`) for immutable archives, and a table lock to prevent overlapping operations.

| File or directory | Purpose |
| --- | --- |
| `seat.md` | Seat assignment, current task, status, round count, and current summary/premise card |
| `PROTOCOL.md` | Rules supplied for worker calls |
| `log.md` | Full timestamped responses and diagnostics |
| `brief.md` | Driver's opening requirements brief |
| `state.md` | Latest driver state card or premise snapshot |
| `premise.md` | Active 7-section structured premise block sent in full on every turn |
| `premises/` | Immutable historical premise archives (`premise-vNNN.md`) and metadata index (`index.json`) |
| `summaries.json` | Per-response short cards with speaker and timestamp |
| `rounds/` | Archived transcripts from explicit `round-close` operations |
| `artifacts/` | Location offered for outputs from worker tasks |
| `CONCLUSIONS.md` | Driver's final written conclusion |
| `desktop.json` | Desktop launch selections, `seat_history`, and process outcome |
| `actions.json` | Extracted action items and completion flags, when requested |
| `context/` | Optional per-table copies of selected backgrounds, materials, and initial/resume premise snapshots |
| `attachments/` | Optional copied media supplied to the agents |

These are runtime outputs; no example tables or discussion records are bundled in the release.

## Structured premise block and transfer templates (v1.6)

The premise block uses seven fixed sections so that critical assumptions remain explicit across stateless turns and seat changes:

- `事项归属` — ownership and scope boundaries
- `金额/期限/目标` — budget/scale, timeline, and core goals
- `已定结论` — confirmed conclusions and rules
- `未决分歧` — open trade-offs and disagreements
- `已推翻说法` — overturned claims and obsolete assumptions
- `数据时点与来源` — dates and provenance of cited figures
- `待核项` — unverified items marked `[待核]`

Three built-in transfer prompt templates (`general`, `finance`, `work`) guide external AI tools to export context in this exact 7-section layout. Any pasted or imported external text is formatted through `format_premise_draft` so that unverified claims (including pasted settled items) carry `[待核]` markers and are never silently promoted to confirmed fact.

Before dispatching a new discussion or resuming with switched seats, the desktop backend exposes `preview_premise()` using the same `build_initial_premise()` builder as the engine. The user reviews or edits the full premise block in a confirmation modal; cancelling leaves no table created, and confirming sends the exact confirmed text on turn 1.

Whenever `save_premise()` updates `premise.md`, any existing `premise.md` is first archived with exclusive creation (`xb`) as `premises/premise-vNNN.md` and recorded in `premises/index.json` with version, round number, speaker, reason, and UTC timestamp.

## Automatic loop and seat switching

The driver starts by producing a requirements brief and an updated premise block (`[[PREMISE]]...[[/PREMISE]]`). The worker then responds, and the driver reviews the response and updates the premise block. Only one agent subprocess is invoked at a time. Every turn receives the full active premise block under `## 当前前提块（整包）`, alongside the brief, the other seat's latest full response, and supplied context rather than replaying the whole transcript. If a worker also emits `[[PREMISE]]...[[/PREMISE]]`, the engine merges, archives, and persists it before the next turn.

The driver can end the discussion with a standalone `[[CONCLUDE]]` marker and a nonempty `[[CONCLUSION]]...[[/CONCLUSION]]` block. A final driver turn is also requested when the configured cap is reached, with unresolved matters identified. The CLI defaults to three driver turns; desktop automatic mode uses a ten-turn safety cap, and desktop manual mode accepts 1–100. Automatic mode does not guarantee agreement.

To continue a discussion or switch seats mid-stream or after completion, `run --continue-discussion --premise-file ...` (and desktop `resume_table()`) updates the seat assignments, preserves existing `context/` background and material files, appends a `seat_history` record in `desktop.json`, and resends the complete premise block to the newly seated agents so continuity does not depend on any agent's prior session memory.

Each response is validated. Failed calls, empty output, or missing required driver blocks receive at most one retry for that turn; persistent failure stops the run and records diagnostics. Successful full responses are saved before derived cards and premise files are updated. Legacy tables without `premise.md` remain read-only compatible, and agents that emit only `[[STATE]]...[[/STATE]]` are merged cleanly into the premise structure.

## Per-turn summary cards

Agents are asked to start every response with `[[SUMMARY]]...[[/SUMMARY]]`, using a short human-readable account of agreements, disagreements, and new proposals. The engine stores this alongside the full transcript. If the summary block is absent, it falls back to the first 100 characters of the response. The desktop presents the short card with an expandable full response.

These speech summaries differ from the structured `[[PREMISE]]...[[/PREMISE]]` block (or legacy `[[STATE]]...[[/STATE]]` card), which carries working context between turns. The opening driver response also supplies `[[BRIEF]]...[[/BRIEF]]`. Explicit `round-close` is a separate manual operation that archives the current transcript and installs a user-supplied `--summary` or `--premise` file for the next round.

## Conclusions and actions

The engine writes the final conclusion to `CONCLUSIONS.md`. The desktop displays it and supports copying or exporting Markdown. Reaching the turn cap is recorded separately from concluding early.

Action extraction is an optional further agent call using the discussion's recorded driver settings and account selection. It supplies the conclusion to a disposable child table, parses checklist lines, and stores the result in `actions.json`. Checking an item updates its completion flag locally. Extraction does not execute the actions and does not rewrite the original discussion transcript.

## Agent boundary and accounts

Presets describe executable discovery, arguments, prompt input through stdin or argv, model and effort flags, attachment handling, and account environment variables. Custom adapters use a JSON argv template containing `{prompt}`. Commands do not pass through a shell.

Agent tools own authentication and model access. DriverSeat provides no accounts. Calls consume the quota of the account active in the invoked tool, including retries and action extraction. Named profiles currently use `CODEX_HOME` for Codex and `CLAUDE_CONFIG_DIR` for Claude Code; other tools retain their existing login environment. Default Codex calls use a disposable configuration directory that reuses the existing login.

The application stores local discussion data, but agent tools may transmit prompts and attachments to their providers and may have permission to use tools. Compatibility depends on installed CLI versions and applicable vendor terms. Offline smoke checks validate local contracts with fake programs; they do not certify provider behavior. Of the bundled presets, only Codex and Antigravity have been live-tested against the real CLIs; the remaining presets (Claude Code, Cursor, GitHub Copilot, Gemini, OpenCode) were added from official documentation and have not yet been live-tested.
