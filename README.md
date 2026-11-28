# DriverSeat

English | [简体中文](README.zh-CN.md)

DriverSeat is a local tool that lets two agent command-line tools take turns discussing a question and produce a written conclusion. It includes a Python command-line engine and a desktop interface. The current interface and prompts are primarily in Simplified Chinese.

The two seats are replaceable: the **driver** frames the question, tracks decisions, and writes the conclusion; the **worker** responds, challenges assumptions, and adds alternatives. Choose an agent for each seat. Both seats can use the same tool, although that does not guarantee independent viewpoints.

## Bring your own accounts

Install the agent CLIs yourself and log in through their own login flows. **DriverSeat provides no accounts, subscriptions, credits, or model access. Each discussion spends the quota of whichever account is logged into each agent tool.** Two seats using the same account share that account's quota. Retries and extracting an action list also make agent calls and may consume additional quota or incur charges under your provider's plan.

DriverSeat does not accept API keys in its interface. A CLI may manage its own credentials. The desktop app offers named account profiles for Codex and Claude Code; other presets use the CLI's existing login. Complete authentication in the tool's terminal before starting a discussion.

Wrapping agent CLIs in an automated loop may conflict with some vendors' terms. Check the applicable terms and your account permissions before using it. Inclusion of an adapter does not imply vendor endorsement or permission for automated use.

## Included agent presets

These are the adapters in this release, rather than a guarantee that every CLI version will work:

| Agent | Expected executable | Named account profiles | Verification status |
| --- | --- | --- | --- |
| Codex | `codex` | Yes | Live-tested |
| Antigravity | `agy` (adapter alias: `antigravity`) | No | Live-tested |
| Claude Code | `claude` | Yes | Added from official documentation; not yet live-tested (including named account profiles) |
| Cursor | `cursor-agent` | No | Added from official documentation; not yet live-tested |
| GitHub Copilot | `copilot` | No | Added from official documentation; not yet live-tested |
| Gemini | `gemini` | No | Added from official documentation; not yet live-tested |
| OpenCode | `opencode` | No | Added from official documentation; not yet live-tested |

Only Codex and Antigravity have been exercised against the real CLIs. The other presets are validated only by the offline smoke checks with fake CLI programs; reports against real CLI versions are welcome.

Desktop settings also accept custom command templates containing `{prompt}`, including JSON argument arrays. Commands launch directly without a shell. Agent flags, models, and available effort levels depend on the installed CLI version. Detection checks availability and version output, not login status or remaining quota.

## Install and launch

Use Python 3.12 for the documented setup. The command-line engine uses only the Python standard library. The desktop interface requires the dependencies in `desktop/requirements.txt` and a graphical desktop with a supported native webview backend. Windows needs WebView2; macOS uses its native webview; Linux needs the system libraries for a pywebview GTK or Qt backend. Installing the Python package alone may not install those system libraries.

From the root of this release directory, create and activate a virtual environment:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r desktop/requirements.txt
python desktop/app.py
```

On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r desktop/requirements.txt
python desktop/app.py
```

Install and log in to at least one supported agent CLI separately. Make its executable available on `PATH`, reopen the app, and refresh detection. If needed, set `DRIVERSEAT_<AGENT>_BIN` to its executable path, for example `DRIVERSEAT_CODEX_BIN`.

Select the two seats, enter a question, and start. Optional background text, text files, and attachments provide context. Automatic mode stops when the driver concludes, with a safety cap of ten driver turns. Manual mode accepts a cap of 1–100 driver turns. A one-turn cap can produce only a driver response. Use Stop to interrupt a discussion.

Read the short cards in the discussion view and expand a card for the full response. After completion, view or export the conclusion and optionally extract a checkable action list. Extracting actions asks the discussion's driver agent to turn the conclusion into tasks; it does not execute those tasks.

### Command-line use

Choose installed, authenticated agents explicitly. For example:

```sh
python driverseat.py run tables/my-discussion --driver codex --worker claude --topic "Compare two approaches to organizing a small project" --max-rounds 3
python driverseat.py status tables/my-discussion
python driverseat.py read tables/my-discussion --since 0
```

`--max-rounds` counts driver turns; worker replies occur between them. The per-call timeout defaults to 1,800 seconds and can be set with `--call-timeout`. To add text context, repeat `--context-file FILE`. Additional commands are `init`, `call`, and `round-close`; use `python driverseat.py COMMAND --help` for their arguments.

## Data and permissions

Discussions are ordinary local directories containing state, transcripts, summaries, and conclusions. Desktop settings show the discussion directory and allow changing it. Defaults are `~/driverseat-tables` on Linux/macOS and `~/DriverSeat/tables` on Windows. Settings use `~/.driverseat-desktop.json`. Alongside it, in the same home directory, the desktop app creates `~/backgrounds.json` (background text), `~/custom_agents.json` (custom commands), `~/accounts.json` (account metadata), and `~/agent-homes/` (named agent configuration directories). `~/agent-homes/` can contain the login credentials of your named agent accounts — do not upload or share it.

Text and attachments supplied to an agent may be sent to its provider. Local storage does not make model calls offline. Some presets enable automatic tool use or skip permission prompts by default: Claude Code uses `--dangerously-skip-permissions`, Cursor uses `--force --trust`, GitHub Copilot uses `--allow-all-tools`, and Codex uses `--sandbox workspace-write` with `approval_policy="never"`. Agent subprocesses run with the discussion directory as their working directory. Run discussions in a directory whose files the agents may access, review custom commands, and avoid supplying secrets. Generated conclusions can be wrong; review them before acting.

Attachment support differs by preset: Codex receives images via `-i` (video/audio are listed by path only, with no promise of understanding), GitHub Copilot receives attachments via `--attachment`, and the other presets reference attachments by workspace path; whether a model actually understands image, video, or audio content is not guaranteed.

## Verify and build

Run the self-contained smoke checks without model calls or a GUI:

```sh
python -B desktop/tests/test_smoke.py
```

The checks use temporary fake CLI programs to exercise presets, models and effort, custom agents, account routing, UTF-8, conclusions, and action extraction. They do not establish compatibility with live vendor services or verify native window rendering.

To build a Windows application, use Windows with Python 3.12 and an activated environment:

```powershell
python -m pip install -r desktop/requirements.txt
python -m pip install pyinstaller
.\desktop\build-windows.ps1
```

The output is `dist/DriverSeat/DriverSeat.exe`. Distribute the entire `dist/DriverSeat/` directory. This source release contains no prebuilt executable.

See [SPEC.md](SPEC.md) for the design and [MANIFEST.md](MANIFEST.md) for the release inventory. Licensed under the [MIT License](LICENSE).
