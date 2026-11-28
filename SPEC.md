# DriverSeat public design

## Components and seats

`driverseat.py` implements the discussion engine using the Python standard library. `desktop/app.py` provides a pywebview bridge and launches the engine in a subprocess; `desktop/ui.html` renders the local interface. `desktop/detect.py` discovers agent executables and opens interactive login terminals when requested.

A table has two independently configurable seats. The driver organizes the question, maintains the state card, and synthesizes a conclusion. The worker contributes responses and alternatives. Each seat can use any supported preset or a custom adapter; the same tool can occupy both. Model, supported effort level, and supported named account selection belong to each seat.

## Tables as files

A discussion is a directory, not a database record. Files are UTF-8 and remain readable without the desktop application. The engine uses atomic replacement for state files and a table lock to prevent overlapping operations.

| File or directory | Purpose |
| --- | --- |
| `seat.md` | Seat assignment, current task, status, round count, and current summary card |
| `PROTOCOL.md` | Rules supplied for worker calls |
| `log.md` | Full timestamped responses and diagnostics |
| `brief.md` | Driver's opening requirements brief |
| `state.md` | Latest driver state card: settled points, unresolved points, and next step |
| `summaries.json` | Per-response short cards with speaker and timestamp |
| `rounds/` | Archived transcripts from explicit `round-close` operations |
| `artifacts/` | Location offered for outputs from worker tasks |
| `CONCLUSIONS.md` | Driver's final written conclusion |
| `desktop.json` | Desktop launch selections and process outcome |
| `actions.json` | Extracted action items and completion flags, when requested |
| `attachments/` | Optional copied media supplied to the agents |

Other optional context files hold material selected for that discussion. These are runtime outputs; no example tables or discussion records are bundled in the release.

## Automatic loop

The driver starts by producing a requirements brief and a state card. The worker then responds, and the driver reviews the response and updates the state. Only one agent subprocess is invoked at a time. Later turns receive the brief, current state, the other seat's latest full response, and supplied context rather than replaying the whole transcript.

The driver can end the discussion with a standalone `[[CONCLUDE]]` marker and a nonempty `[[CONCLUSION]]...[[/CONCLUSION]]` block. A final driver turn is also requested when the configured cap is reached, with unresolved matters identified. The CLI defaults to three driver turns; desktop automatic mode uses a ten-turn safety cap, and desktop manual mode accepts 1–100. Automatic mode does not guarantee agreement.

Each response is validated. Failed calls, empty output, or missing required driver blocks receive at most one retry for that turn; persistent failure stops the run and records diagnostics. Successful full responses are saved before derived cards are updated. Existing transcripts and cards support continuing an interrupted engine run with the same topic. The desktop can stop the subprocess and preserves records already written.

## Per-turn summary cards

Agents are asked to start every response with `[[SUMMARY]]...[[/SUMMARY]]`, using a short human-readable account of agreements, disagreements, and new proposals. The engine stores this alongside the full transcript. If the summary block is absent, it falls back to the first 100 characters of the response. The desktop presents the short card with an expandable full response.

These speech summaries differ from the driver's `[[STATE]]...[[/STATE]]` card, which carries working context between turns. The opening driver response also supplies `[[BRIEF]]...[[/BRIEF]]`. Explicit `round-close` is a separate manual operation that archives the current transcript and installs a user-supplied summary for the next round.

## Conclusions and actions

The engine writes the final conclusion to `CONCLUSIONS.md`. The desktop displays it and supports copying or exporting Markdown. Reaching the turn cap is recorded separately from concluding early.

Action extraction is an optional further agent call using the discussion's recorded driver settings and account selection. It supplies the conclusion to a disposable child table, parses checklist lines, and stores the result in `actions.json`. Checking an item updates its completion flag locally. Extraction does not execute the actions and does not rewrite the original discussion transcript.

## Agent boundary and accounts

Presets describe executable discovery, arguments, prompt input through stdin or argv, model and effort flags, attachment handling, and account environment variables. Custom adapters use a JSON argv template containing `{prompt}`. Commands do not pass through a shell.

Agent tools own authentication and model access. DriverSeat provides no accounts. Calls consume the quota of the account active in the invoked tool, including retries and action extraction. Named profiles currently use `CODEX_HOME` for Codex and `CLAUDE_CONFIG_DIR` for Claude Code; other tools retain their existing login environment. Default Codex calls use a disposable configuration directory that reuses the existing login.

The application stores local discussion data, but agent tools may transmit prompts and attachments to their providers and may have permission to use tools. Compatibility depends on installed CLI versions and applicable vendor terms. Offline smoke checks validate local contracts with fake programs; they do not certify provider behavior. Of the bundled presets, only Codex and Antigravity have been live-tested against the real CLIs; the remaining presets (Claude Code, Cursor, GitHub Copilot, Gemini, OpenCode) were added from official documentation and have not yet been live-tested.
