# Release contents

This directory is the complete source release (v1.6). It contains the 13 files listed below.

| File | Contents |
| --- | --- |
| `driverseat.py` | Discussion engine (Python standard library only), including the v1.6 7-section premise block, 3 transfer templates, immutable premise archiving, and seat-switch resume support. |
| `desktop/app.py` | Desktop backend (pywebview bridge), including premise template/formatting/preview APIs and seat-switch resume. |
| `desktop/detect.py` | Agent executable discovery, model catalog lookup, and interactive login launcher. |
| `desktop/ui.html` | Desktop interface, including the premise draft & template panel, pre-dispatch preview modal, Premise tab, and seat-switch controls. |
| `desktop/requirements.txt` | Desktop Python dependencies. |
| `desktop/build-windows.ps1` | Windows packaging script. |
| `desktop/tests/test_smoke.py` | Self-contained offline smoke checks; uses fake CLI programs, makes no model calls, and needs no GUI. The helper programs it needs are embedded as source strings and created only in a temporary directory at test time. |
| `README.md` | English introduction, account/quota explanation, agent matrix, v1.6 premise block & seat switching guide, setup, run, test, and build instructions. |
| `README.zh-CN.md` | Simplified Chinese equivalent of `README.md`. |
| `SPEC.md` | Design summary: files, 7-section premise block and immutable archives, alternating loop, seat switching, summary cards, conclusions, actions, and account boundaries. |
| `LICENSE` | MIT license, copyright linyuan-lab. |
| `.gitignore` | Exclusions for generated files, local settings, discussions, and credentials. |
| `MANIFEST.md` | This file. |

## Validation

The standalone smoke checks pass using fake CLIs, without model calls or a GUI (covering presets, model catalog lookup, account routing, UTF-8 I/O, v1.6 premise block templates, draft `[待核]` marking, preview confirmation consistency, immutable archiving, seat-switch resume, and legacy read-only compatibility). All shipped Python sources parse successfully. No runtime test output or caches are shipped.

Native GUI rendering, Windows packaging, and live provider compatibility were not tested in this release assembly. Of the agent presets, only Codex and Antigravity have been live-tested; see `README.md` for the per-preset verification status.
