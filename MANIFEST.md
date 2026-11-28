# Release contents

This directory is the complete source release. It contains the 12 files listed below.

| File | Contents |
| --- | --- |
| `driverseat.py` | Discussion engine (Python standard library only). |
| `desktop/app.py` | Desktop backend (pywebview bridge). |
| `desktop/detect.py` | Agent executable discovery and login launcher. |
| `desktop/ui.html` | Desktop interface. |
| `desktop/requirements.txt` | Desktop Python dependencies. |
| `desktop/build-windows.ps1` | Windows packaging script. |
| `desktop/tests/test_smoke.py` | Self-contained offline smoke checks; uses fake CLI programs, makes no model calls, and needs no GUI. The helper programs it needs are embedded as source strings and created only in a temporary directory at test time. |
| `README.md` | Introduction, account/quota explanation, agent matrix, setup, run, test, and build instructions. |
| `SPEC.md` | Design summary: files, alternating calls, summary cards, conclusions, actions, and account boundaries. |
| `LICENSE` | MIT license, copyright linyuan-lab. |
| `.gitignore` | Exclusions for generated files, local settings, discussions, and credentials. |
| `MANIFEST.md` | This file. |

## Validation

The standalone smoke checks pass using fake CLIs, without model calls or a GUI. All shipped Python sources parse successfully. No runtime test output or caches are shipped.

Native GUI rendering, Windows packaging, and live provider compatibility were not tested in this release assembly. Of the agent presets, only Codex and Antigravity have been live-tested; see `README.md` for the per-preset verification status.
