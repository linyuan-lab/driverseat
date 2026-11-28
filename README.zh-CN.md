# DriverSeat

[English](README.md) | 简体中文

DriverSeat 是一个本地工具，让两个 agent 命令行工具轮流讨论一个问题，并产出一份书面结论。它包含一个 Python 命令行引擎和一个桌面界面。当前界面和提示词以简体中文为主。

两个席位都可替换：**驾驶位（driver）**负责框定问题、跟踪已定事项、撰写结论；**协作位（worker）**负责回应、质疑假设、补充备选方案。为每个席位各选一个 agent。两个席位也可以用同一个工具，但这并不保证观点相互独立。

## 自备账号

请自行安装各 agent CLI，并通过它们各自的登录流程登录。**DriverSeat 不提供账号、订阅、额度或模型访问权限。每场讨论消耗的，是每个 agent 工具里登录的那个账号的额度。**两个席位用同一个账号时，共用该账号的额度。重试、以及提取行动清单，也都会产生 agent 调用，可能额外消耗额度，或按你的服务商套餐产生费用。

DriverSeat 的界面不接受 API 密钥。CLI 可以管理它自己的凭据。桌面版为 Codex 和 Claude Code 提供具名账号档案；其余预设使用 CLI 已有的登录状态。开始讨论前，先在该工具的终端里完成认证。

把 agent CLI 包进自动循环里调用，可能与某些厂商的条款冲突。使用前请核对适用条款和你的账号权限。收录某个适配器，不代表厂商为自动调用背书或授权。

## 内置 agent 预设

下表是本版收录的适配器，并不保证每个 CLI 版本都能工作：

| Agent | 预期的可执行文件 | 具名账号档案 | 验证状态 |
| --- | --- | --- | --- |
| Codex | `codex` | 是 | 已真机实测 |
| Antigravity | `agy`（适配器别名：`antigravity`） | 否 | 已真机实测 |
| Claude Code | `claude` | 是 | 按官方文档接入；尚未真机实测（包括具名账号档案） |
| Cursor | `cursor-agent` | 否 | 按官方文档接入；尚未真机实测 |
| GitHub Copilot | `copilot` | 否 | 按官方文档接入；尚未真机实测 |
| Gemini | `gemini` | 否 | 按官方文档接入；尚未真机实测 |
| OpenCode | `opencode` | 否 | 按官方文档接入；尚未真机实测 |

只有 Codex 和 Antigravity 对着真实 CLI 实际跑过。其余预设只通过了使用假 CLI 程序的离线冒烟检查；欢迎反馈在真实 CLI 版本上的运行情况。

桌面设置也接受包含 `{prompt}` 的自定义命令模板，包括 JSON 参数数组。命令直接启动，不经过 shell。Agent 的参数、模型和可用的推理强度档位取决于已安装的 CLI 版本。检测功能只查可用性和版本输出，不查登录状态和剩余额度。

## 安装与启动

按文档操作请使用 Python 3.12。命令行引擎只用 Python 标准库。桌面界面需要 `desktop/requirements.txt` 里的依赖，以及带受支持原生 webview 后端的图形桌面环境。Windows 需要 WebView2；macOS 使用其原生 webview；Linux 需要 pywebview 的 GTK 或 Qt 后端所需的系统库。只安装 Python 包本身，可能装不上这些系统库。

在本发布目录的根目录下，创建并激活虚拟环境：

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r desktop/requirements.txt
python desktop/app.py
```

在 Windows PowerShell 里：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r desktop/requirements.txt
python desktop/app.py
```

另行安装至少一个受支持的 agent CLI 并登录。让它的可执行文件在 `PATH` 上可用，重开应用并刷新检测。如有需要，把 `DRIVERSEAT_<AGENT>_BIN` 设为它的可执行文件路径，例如 `DRIVERSEAT_CODEX_BIN`。

选好两个席位，输入问题，即可开始。可选的背景文字、文本文件和附件用于提供上下文。自动模式在驾驶位得出结论时停止，并设有 10 个驾驶位轮次的安全上限。手动模式可设 1–100 个驾驶位轮次的上限。只设 1 轮上限时，只能产出驾驶位的一次回应。用「停止」可以中断一场讨论。

在讨论视图里阅读短卡片，展开卡片可看完整回应。讨论完成后，可查看或导出结论，还可选择提取一份可勾选的行动清单。提取行动清单，是让本场讨论的驾驶位 agent 把结论转成任务；它不会执行这些任务。

### 命令行用法

请显式选用已安装、已认证的 agent。例如：

```sh
python driverseat.py run tables/my-discussion --driver codex --worker claude --topic "Compare two approaches to organizing a small project" --max-rounds 3
python driverseat.py status tables/my-discussion
python driverseat.py read tables/my-discussion --since 0
```

`--max-rounds` 按驾驶位轮次计数；协作位的回应发生在这些轮次之间。单次调用超时默认 1800 秒，可用 `--call-timeout` 设置。要添加文本上下文，重复使用 `--context-file FILE`。其他命令还有 `init`、`call` 和 `round-close`；用 `python driverseat.py COMMAND --help` 查看它们的参数。

## 数据与权限

讨论就是普通的本地目录，里面包含状态、记录、摘要和结论。桌面设置里会显示讨论目录，也可更改。默认值：Linux/macOS 是 `~/driverseat-tables`，Windows 是 `~/DriverSeat/tables`。设置文件使用 `~/.driverseat-desktop.json`。与它同在主目录下，桌面应用还会创建 `~/backgrounds.json`（背景文字）、`~/custom_agents.json`（自定义命令）、`~/accounts.json`（账号元数据）和 `~/agent-homes/`（具名 agent 的配置目录）。`~/agent-homes/` 里可能含有你的具名 agent 账号的登录凭据——不要上传或分享它。

提供给 agent 的文字和附件，可能会发送给它的服务商。本地存储并不意味着模型调用是离线的。部分预设默认启用自动使用工具或跳过权限询问：Claude Code 使用 `--dangerously-skip-permissions`，Cursor 使用 `--force --trust`，GitHub Copilot 使用 `--allow-all-tools`，Codex 使用 `--sandbox workspace-write` 并带 `approval_policy="never"`。Agent 子进程以讨论目录为工作目录。请在 agent 可以访问其中文件的目录里进行讨论，审查自定义命令，并避免提供机密信息。生成的结论可能有误，采取行动前请先核对。

各预设的附件支持不同：Codex 通过 `-i` 接收图片（视频/音频只按路径列出，不承诺能理解），GitHub Copilot 通过 `--attachment` 接收附件，其余预设按工作区路径引用附件；模型是否真的能理解图片、视频或音频内容，不作保证。

## 验证与构建

运行自包含的冒烟检查，不产生模型调用，也不需要 GUI：

```sh
python -B desktop/tests/test_smoke.py
```

这些检查使用临时的假 CLI 程序，覆盖预设、模型与推理强度、自定义 agent、账号路由、UTF-8、结论和行动清单提取。它们不证明与厂商线上服务的兼容性，也不验证原生窗口渲染。

构建 Windows 应用，需要在 Windows 上使用 Python 3.12 并激活环境：

```powershell
python -m pip install -r desktop/requirements.txt
python -m pip install pyinstaller
.\desktop\build-windows.ps1
```

产物是 `dist/DriverSeat/DriverSeat.exe`。分发时请分发整个 `dist/DriverSeat/` 目录。本源码发布包不含预构建的可执行文件。

设计说明见 [SPEC.md](SPEC.md)，发布清单见 [MANIFEST.md](MANIFEST.md)。采用 [MIT License](LICENSE) 授权。
