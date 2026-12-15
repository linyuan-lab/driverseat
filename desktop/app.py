#!/usr/bin/env python3
"""DriverSeat desktop shell. Importing this module never opens a window."""
from datetime import datetime, timezone
from functools import wraps
import inspect
import json
import os
from pathlib import Path
import re
import signal
import shlex
import subprocess
import sys
import threading
import time
import tempfile
import shutil
import traceback
import uuid

from detect import detect_agents, launch_account_login, AGENT_PRESETS

ENGINE = (Path(sys._MEIPASS) if getattr(sys, "frozen", False)
          else Path(__file__).resolve().parent.parent) / "driverseat.py"
try:
    from driverseat import (
        PREMISE_SECTIONS,
        TRANSFER_TEMPLATES,
        build_initial_premise,
        format_premise_draft,
        list_premise_archives,
        premise_stats,
        read_premise,
    )
except ModuleNotFoundError:
    sys.path.insert(0, str(ENGINE.parent))
    from driverseat import (
        PREMISE_SECTIONS,
        TRANSFER_TEMPLATES,
        build_initial_premise,
        format_premise_draft,
        list_premise_archives,
        premise_stats,
        read_premise,
    )
MEDIA_TYPES = {
    **dict.fromkeys((".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"), "图片"),
    **dict.fromkeys((".mp4", ".mov", ".webm", ".mkv", ".avi"), "视频"),
    **dict.fromkeys((".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"), "音频"),
}


def assemble_material(material, files):
    parts = [material] if material else []
    names = []
    for filename in files:
        path = Path(filename)
        if path.suffix.lower() not in (".txt", ".md"):
            raise ValueError("文本材料只支持 .txt / .md。")
        content = path.read_text(encoding="utf-8").lstrip("\ufeff")
        names.append({"name": path.name, "chars": len(content)})
        parts.append(f"# {path.name}\n\n{content}")
    text = "\n\n".join(parts)
    if len(text) > 20000:
        raise ValueError(f"补充材料共 {len(text)} 字，超过 20,000 字上限，请删减后再开始。")
    return text, names


ENTRY = re.compile(r"^## \[([^\]\n]+)\] ([^\n]+)\n\n", re.M)


def read_text(path):
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def read_json(path, default):
    try:
        value = json.loads(read_text(path))
        return value if type(value) is type(default) else default
    except (ValueError, OSError):
        return default


def write_json(path, value):
    fd, name = tempfile.mkstemp(prefix=".driverseat-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(value, ensure_ascii=False, indent=2))
        for attempt in range(9):
            try:
                os.replace(name, path)
                break
            except PermissionError:
                if attempt == 8:
                    raise
                time.sleep(.03)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def state_counts(text):
    """Count list entries in 已定(结论)/未定(分歧) sections; never invent a quality score."""
    counts = {"已定": 0, "未定": 0}
    section = None
    seen = False
    for line in text.splitlines():
        clean = re.sub(r"^[\s#>*-]+", "", line).replace("**", "").strip()
        heading = re.match(r"^(已定(?:事项|结论)?|未定(?:事项)?|未决分歧)\s*[:：]?(.*)$", clean)
        if heading:
            section = "已定" if heading[1].startswith("已定") else "未定"
            seen = True
            tail = heading[2].strip()
            if tail and tail not in ("无", "无。", "暂无", "暂无。", "0", "（无）", "（暂无）"):
                counts[section] += 1
        elif re.match(r"^(下一步|待办|行动|事项归属|金额/期限/目标|已推翻说法|数据时点与来源|待核项)", clean):
            section = None
        elif section and re.match(r"^\s*(?:[-*•]|\d+[.)、])\s*\S", line):
            if clean not in ("无", "无。", "暂无", "暂无。", "（无）", "（暂无）"):
                counts[section] += 1
    return counts if seen else None


def parse_actions(text):
    actions = []
    for line in text.splitlines():
        match = re.fullmatch(r"\s*- \[([ xX])\]\s+(.+?)\s*", line)
        if match:
            actions.append({"text": match[2], "done": match[1].lower() == "x"})
    if not actions:
        raise ValueError("助手没有返回有效行动项，请重新拆分。")
    return actions


def failure_attribution(text, proxy=""):
    if any(marker in text.lower() for marker in (
            "http response to https client", "loadcodeassist", "eligibility check failed")):
        if proxy.strip():
            return {"summary": "代理似乎不通：检查代理软件是否开着、地址端口是否对。", "proxy_required": False}
        return {"summary": "助手连不上网：多半是没填代理。在设置里填上代理地址（如 http://127.0.0.1:2080）再重试。",
                "proxy_required": True}
    return {"summary": "讨论未能完成，请查看下方错误摘要与运行详情。", "proxy_required": False}


def api_method(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except ValueError as exc:
            return {"ok": False, "error": str(exc), "detail": ""}
        except Exception:
            return {"ok": False, "error": "操作未能完成", "detail": traceback.format_exc(limit=6)}
    # pywebview introspects positional names to generate its JavaScript bridge.
    wrapped.__signature__ = inspect.signature(method)
    return wrapped


class Backend:
    def __init__(self, root=None, environ=None, settings_path=None):
        self.environ = dict(os.environ if environ is None else environ)
        self.settings_path = Path(settings_path or Path.home() / ".driverseat-desktop.json")
        saved = read_json(self.settings_path, {})
        default = (Path(self.environ.get("USERPROFILE", str(Path.home()))) / "DriverSeat/tables"
                   if os.name == "nt" else Path.home() / "driverseat-tables")
        self.root = Path(root or saved.get("root") or default).expanduser().resolve()
        self.proxy = saved.get("proxy", "")
        self.agents = []
        self._process = None
        self.active_table = None
        self._window = None
        self._mutex = threading.RLock()
        self._cache = {}
        self._thread = None
        self._last_meta_error = ""
        self.backgrounds_path = self.settings_path.parent / "backgrounds.json"
        self._action_jobs = set()
        self.custom_agents_path = self.settings_path.parent / "custom_agents.json"
        self.accounts_path = self.settings_path.parent / "accounts.json"
        self.agent_homes = self.settings_path.parent / "agent-homes"

    def _command(self, *args):
        entry = [] if getattr(sys, "frozen", False) else [str(Path(__file__).resolve())]
        return [sys.executable, *entry, "--engine", *map(str, args)]

    def _env(self, meta=None):
        env = self.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        for agent in self.agents:
            if agent["found"] and agent.get("path"):
                env[f"DRIVERSEAT_{agent['agent'].upper()}_BIN"] = agent["path"]
        for agent in self._custom_agents():
            env[f"DRIVERSEAT_{agent['agent'].upper()}_CMD"] = json.dumps(agent["command"])
        if meta:
            env["DRIVERSEAT_SEAT_OPTIONS"] = json.dumps(meta.get("seat_options", {}))
            env["DRIVERSEAT_ACTIVE_SEAT"] = "driver"
            for key, command in meta.get("agent_commands", {}).items():
                env[f"DRIVERSEAT_{key.upper()}_CMD"] = json.dumps(command)
            homes = {}
            for seat, choice in meta.get("seat_options", {}).items():
                if choice.get("account"):
                    agent, name = choice["agent"], choice["account"]
                    self._account_switch(agent)
                    path = self._account_path(agent, name)
                    if {"agent": agent, "name": name} not in self._accounts() or not path.is_dir():
                        raise ValueError("所选助手账号已不存在，请重新添加并登录。")
                    homes[seat] = {"agent": agent, "home": str(path)}
            # Never set account variables on the engine itself: seats may share a preset.
            env["DRIVERSEAT_ACCOUNT_HOMES"] = json.dumps(homes)
        if self.proxy.strip():
            for key in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
                env[key] = self.proxy.strip()
            # agy（Go 客户端）经 HTTP 代理连接时需关 HTTP/2，否则握手可能失败。
            env.setdefault("GODEBUG", "http2client=0")
        return env

    def _account_switch(self, agent):
        switch = AGENT_PRESETS.get(agent, {}).get("account_switch", {})
        if switch.get("mode") != "env":
            raise ValueError("此助手仅支持系统登录。")
        return switch

    def _account_path(self, agent, name):
        self._account_switch(agent)
        if (not isinstance(name, str) or not re.fullmatch(r"[\w -]{1,64}", name)
                or name != name.strip() or name.upper() in
                {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                 *(f"LPT{i}" for i in range(1, 10))}):
            raise ValueError("账号名请用 1–64 个文字、数字、空格、下划线或短横线，避免系统保留名称。")
        home = self.agent_homes / agent
        path = home / name
        if (self.agent_homes.is_symlink() or home.is_symlink() or path.is_symlink()
                or path.resolve().parent != home.resolve()):
            raise ValueError("账号目录无效。")
        return path

    def _accounts(self):
        return read_json(self.accounts_path, [])

    @api_method
    def accounts(self):
        return {"ok": True, "accounts": self._accounts(),
                "assistants": [{"agent": key, "name": preset["name"],
                                "account_switch": preset["account_switch"]}
                               for key, preset in AGENT_PRESETS.items()]}

    @api_method
    def add_account(self, agent, name):
        with self._mutex:
            if self._process is not None or self._action_jobs:
                raise ValueError("请等待讨论或清单拆分结束，再修改账号。")
            switch = self._account_switch(agent)
            path = self._account_path(agent, name)
            accounts = self._accounts()
            if path.exists() or any(a["agent"] == agent and a["name"].casefold() == name.casefold() for a in accounts):
                raise ValueError("账号名已存在。")
            detected = next((a for a in detect_agents(self.environ)
                             if a["agent"] == agent and a["found"] and a.get("path")), None)
            if not detected:
                raise ValueError("请先安装此助手 CLI，再新增账号。")
            path.mkdir(parents=True)
            env = self._env()
            env[switch["var"]] = str(path.resolve())
            try:
                launch_account_login([detected["path"], *switch["login_cmd"][1:]], env)
                write_json(self.accounts_path, [*accounts, {"agent": agent, "name": name}])
            except Exception:
                shutil.rmtree(path)
                raise
            return {"ok": True, "account": {"agent": agent, "name": name}}

    @api_method
    def delete_account(self, agent, name, selections=None, confirmed=False):
        with self._mutex:
            path = self._account_path(agent, name)
            if confirmed is not True:
                raise ValueError("删除账号会移除该账号的本地登录，请先确认。")
            choices = list((selections or {}).values())
            if self.active_table:
                choices.extend(read_json(self.active_table / "desktop.json", {}).get("seat_options", {}).values())
            if self._action_jobs or any(c.get("agent") == agent and c.get("account") == name for c in choices):
                raise ValueError("账号正在被座位选用，请先切换账号再删除。")
            accounts = self._accounts()
            entry = {"agent": agent, "name": name}
            if entry not in accounts:
                raise ValueError("账号已不存在。")
            if path.exists():
                shutil.rmtree(path)
            write_json(self.accounts_path, [a for a in accounts if a != entry])
            return {"ok": True}

    def _custom_agents(self):
        return read_json(self.custom_agents_path, [])

    def _detect_agents(self):
        agents = detect_agents(self.environ)
        agents.extend({"agent": a["agent"], "key": a["agent"], "name": a["name"], "found": True,
                       "path": None, "version": "自定义", "custom": True, "model": False,
                       "models": [], "models_source": "none",
                       "efforts": [], "input": "argv", "images": "workspace", "account_switch": {"mode": "none"}}
                      for a in self._custom_agents())
        return sorted(agents, key=lambda a: not a["found"])

    @api_method
    def custom_agents(self):
        return {"ok": True, "agents": self._custom_agents()}

    @api_method
    def save_custom_agent(self, name, command):
        with self._mutex:
            if self._process is not None or self._action_jobs:
                raise ValueError("请等待讨论或清单拆分结束，再修改自定义助手。")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("请填写助手名称。")
            if isinstance(command, str):
                if not command.strip():
                    raise ValueError("命令模板不能为空。")
                try:
                    command = json.loads(command) if command.lstrip().startswith("[") else shlex.split(command)
                except ValueError as exc:
                    raise ValueError(f"命令模板格式无效：{exc}") from None
            if not (isinstance(command, list) and command and all(isinstance(p, str) for p in command)
                    and command[0].strip() and any("{prompt}" in p for p in command)):
                raise ValueError("命令模板必须含 {prompt}，可填写命令行或 JSON argv 数组。")
            agents = self._custom_agents()
            item = {"agent": "custom_" + uuid.uuid4().hex, "name": name.strip(), "command": command}
            agents.append(item)
            self.custom_agents_path.parent.mkdir(parents=True, exist_ok=True)
            write_json(self.custom_agents_path, agents)
            return {"ok": True, "agent": item}

    @api_method
    def delete_custom_agent(self, key):
        with self._mutex:
            if self._process is not None or self._action_jobs:
                raise ValueError("请等待讨论或清单拆分结束，再修改自定义助手。")
            agents = self._custom_agents()
            if not any(a["agent"] == key for a in agents):
                raise ValueError("自定义助手已不存在。")
            write_json(self.custom_agents_path, [a for a in agents if a["agent"] != key])
            return {"ok": True}

    def _seat_options(self, selections, driver, worker):
        if selections is None:
            selections = {}
        if not isinstance(selections, dict):
            raise ValueError("座位选项格式无效。")
        agents = {a["agent"]: a for a in self.agents}
        result = {}
        for seat, key in (("driver", driver), ("worker", worker)):
            choice = selections.get(seat, {})
            if not isinstance(choice, dict):
                raise ValueError("座位选项格式无效。")
            model, effort = choice.get("model", ""), choice.get("effort", "")
            if not isinstance(model, str) or not isinstance(effort, str):
                raise ValueError("模型和强度必须是文本。")
            model, effort = model.strip(), effort.strip()
            agent = agents[key]
            if effort and effort not in agent.get("efforts", []):
                raise ValueError("所选助手不支持此强度。")
            if model and not agent.get("model", False):
                raise ValueError("此命令模板不支持模型参数。")
            result[seat] = {"agent": key, "name": agent.get("name", key), "model": model, "effort": effort}
            account = choice.get("account", "")
            if not isinstance(account, str):
                raise ValueError("账号名必须是文本。")
            if account:
                path = self._account_path(key, account)
                if {"agent": key, "name": account} not in self._accounts() or not path.is_dir():
                    raise ValueError("所选助手账号已不存在，请重新选择。")
            result[seat]["account"] = account
        return result

    def _table(self, name):
        path = (self.root / name).resolve()
        if path.parent != self.root or not (path / "seat.md").is_file():
            raise ValueError("找不到这场讨论。")
        return path

    def _run_command(self, *args):
        result = subprocess.run(self._command(*args), env=self._env(), capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=30,
                                **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "讨论操作未能完成。")
        return result.stdout

    @api_method
    def configuration(self):
        return {"ok": True, "root": str(self.root), "proxy": self.proxy}

    @api_method
    def detect(self):
        self.agents = self._detect_agents()
        return {"ok": True, "agents": self.agents, "root": str(self.root), "proxy": self.proxy}

    @api_method
    def settings(self, root, proxy):
        with self._mutex:
            if self._process is not None or self._action_jobs:
                raise ValueError("请等待讨论或清单拆分结束，再修改设置。")
            if not root.strip():
                raise ValueError("请填写讨论记录目录。")
            if proxy.strip() and not re.match(r"^(https?|socks5h?)://\S+$", proxy.strip()):
                raise ValueError("代理地址请填写 http://、https://、socks5:// 或 socks5h:// 开头的完整地址。")
            path = Path(root.strip()).expanduser().resolve()
            path.mkdir(parents=True, exist_ok=True)
            write_json(self.settings_path, {"root": str(path), "proxy": proxy.strip()})
            self.root, self.proxy = path, proxy.strip()
            return {"ok": True}

    @api_method
    def backgrounds(self):
        return {"ok": True, "backgrounds": read_json(self.backgrounds_path, [])}

    @api_method
    def save_background(self, identifier, name, content):
        if not name.strip() or not content.strip():
            raise ValueError("请填写背景名称和内容。")
        with self._mutex:
            items = read_json(self.backgrounds_path, [])
            if identifier and not any(item["id"] == identifier for item in items):
                raise ValueError("这份背景已不存在，请刷新后重试。")
            item = {"id": identifier or uuid.uuid4().hex, "name": name.strip(), "content": content}
            items = [item if old["id"] == item["id"] else old for old in items]
            if not identifier:
                items.append(item)
            self.backgrounds_path.parent.mkdir(parents=True, exist_ok=True)
            write_json(self.backgrounds_path, items)
        return {"ok": True, "background": item}

    @api_method
    def delete_background(self, identifier):
        with self._mutex:
            write_json(self.backgrounds_path, [item for item in read_json(self.backgrounds_path, [])
                                               if item["id"] != identifier])
        return {"ok": True}

    def _choose_files(self, file_types, multiple=True):
        if self._window is None:
            raise ValueError("请在应用窗口中选择文件。")
        import webview
        paths = self._window.create_file_dialog(
            getattr(getattr(webview, "FileDialog", None), "OPEN", getattr(webview, "OPEN_DIALOG", 10)),
            allow_multiple=multiple, file_types=file_types)
        return [paths] if isinstance(paths, str) else list(paths or [])

    @api_method
    def import_background(self):
        paths = self._choose_files(("文本 (*.txt;*.md)",), False)
        if not paths:
            return {"ok": True, "cancelled": True}
        path = Path(paths[0])
        if path.suffix.lower() not in (".txt", ".md"):
            raise ValueError("背景导入只支持 .txt / .md。")
        return self.save_background(None, path.stem, path.read_text(encoding="utf-8").lstrip("\ufeff"))

    @api_method
    def choose_materials(self):
        paths = self._choose_files(("文本 (*.txt;*.md)",))
        _, files = assemble_material("", paths)
        return {"ok": True, "paths": paths, "files": files}

    @api_method
    def preview_material(self, material, files):
        text, names = assemble_material(material, files)
        return {"ok": True, "chars": len(text), "files": names}

    @api_method
    def choose_attachments(self):
        paths = self._choose_files(("多媒体 (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp;*.mp4;*.mov;*.webm;*.mkv;*.avi;*.mp3;*.wav;*.m4a;*.aac;*.ogg;*.flac)",))
        files = []
        for filename in paths:
            path = Path(filename)
            kind = MEDIA_TYPES.get(path.suffix.lower())
            if not kind or not path.is_file():
                raise ValueError(f"不支持的附件：{path.name}")
            files.append({"path": str(path), "name": path.name, "type": kind})
        return {"ok": True, "files": files}

    @api_method
    def premise_templates(self):
        return {
            "ok": True,
            "templates": list(TRANSFER_TEMPLATES.values()),
            "sections": list(PREMISE_SECTIONS),
        }

    @api_method
    def format_premise(self, raw_text, source_label="外部搬运底稿"):
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise ValueError("请先粘贴或输入前提内容。")
        draft = format_premise_draft(raw_text, source_label=source_label or "外部搬运底稿")
        return {"ok": True, "premise": draft, "stats": premise_stats(draft)}

    @api_method
    def import_premise_file(self):
        paths = self._choose_files(("文本 (*.txt;*.md)",), False)
        if not paths:
            return {"ok": True, "cancelled": True}
        path = Path(paths[0])
        if path.suffix.lower() not in (".txt", ".md"):
            raise ValueError("前提导入只支持 .txt / .md。")
        content = path.read_text(encoding="utf-8").lstrip("\ufeff")
        if not content.strip():
            raise ValueError("所选前提文件为空。")
        draft = format_premise_draft(content, source_label=f"导入文件 {path.name}")
        return {"ok": True, "premise": draft, "filename": path.name, "stats": premise_stats(draft)}

    def _legacy_seat_summary(self, table):
        text = read_text(table / "seat.md")
        _, marker, summary = text.partition("## 当前总结卡\n")
        return summary if marker else ""

    @api_method
    def preview_premise(self, topic="", premise_draft="", background_ids=None,
                        material="", material_files=None, table_name=None):
        if table_name:
            table = self._table(table_name)
            info = self._seat(table)
            if premise_draft and premise_draft.strip():
                premise = build_initial_premise(topic=info["topic"], premise_draft=premise_draft)
            else:
                existing = read_premise(table)
                if existing.strip():
                    premise = existing
                else:
                    premise = build_initial_premise(
                        topic=info["topic"],
                        legacy_summary=self._legacy_seat_summary(table),
                    )
            return {
                "ok": True,
                "premise": premise,
                "stats": premise_stats(premise),
                "topic": info["topic"],
                "source": "table",
            }
        if not isinstance(topic, str) or not topic.strip():
            raise ValueError("请先填写讨论题目。")
        _, material_names = assemble_material(material or "", material_files or [])
        saved_backgrounds = {item["id"]: item for item in read_json(self.backgrounds_path, [])}
        selected_backgrounds = []
        for identifier in dict.fromkeys(background_ids or []):
            if identifier not in saved_backgrounds:
                raise ValueError("所选背景已不存在，请重新选择。")
            selected_backgrounds.append(saved_backgrounds[identifier])
        mat_labels = [m["name"] for m in material_names]
        if material and material.strip():
            mat_labels.append("粘贴补充材料")
        premise = build_initial_premise(
            topic=topic.strip(),
            premise_draft=premise_draft or "",
            background_names=[b["name"] for b in selected_backgrounds],
            material_names=mat_labels,
        )
        return {
            "ok": True,
            "premise": premise,
            "stats": premise_stats(premise),
            "topic": topic.strip(),
            "source": "draft" if (premise_draft and premise_draft.strip()) else "generated",
        }

    @api_method
    def start(self, driver, worker, topic, max_rounds=None, round_mode=None, background_ids=None,
              material="", material_files=None, attachments=None, seat_options=None, premise_text=None):
        with self._mutex:
            if self._process is not None or self._action_jobs:
                raise ValueError("已有讨论或清单拆分正在进行。")
            if not topic.strip():
                raise ValueError("请先填写讨论题目。")
            # Positional callers retain their explicit limit; omitted limits default to auto.
            mode = round_mode or ("auto" if max_rounds is None else "manual")
            if mode not in ("auto", "manual"):
                raise ValueError("请选择自动或手动轮次。")
            if mode == "auto":
                max_rounds = 10
            material_text, material_names = assemble_material(material, material_files or [])
            saved_backgrounds = {item["id"]: item for item in read_json(self.backgrounds_path, [])}
            selected_backgrounds = []
            for identifier in dict.fromkeys(background_ids or []):
                if identifier not in saved_backgrounds:
                    raise ValueError("所选背景已不存在，请重新选择。")
                selected_backgrounds.append(saved_backgrounds[identifier])
            media = []
            for filename in attachments or []:
                path = Path(filename).expanduser().resolve()
                kind = MEDIA_TYPES.get(path.suffix.lower())
                if not kind or not path.is_file():
                    raise ValueError(f"不支持或找不到附件：{path.name}")
                media.append((path, kind))
            if isinstance(max_rounds, bool) or not isinstance(max_rounds, (int, float)) or not 1 <= max_rounds <= 100 or int(max_rounds) != max_rounds:
                raise ValueError("轮次上限请填写 1 到 100 的整数。")
            rounds = int(max_rounds)
            self.agents = self._detect_agents()
            available = {a["agent"] for a in self.agents if a["found"]}
            if driver not in available or worker not in available:
                raise ValueError("所选助手暂不可用，请重新检测或安装后再试。")
            choices = self._seat_options(seat_options, driver, worker)
            mat_labels = [m["name"] for m in material_names]
            if material and material.strip():
                mat_labels.append("粘贴补充材料")
            initial_premise = build_initial_premise(
                topic=topic.strip(),
                premise_draft=premise_text or "",
                background_names=[b["name"] for b in selected_backgrounds],
                material_names=mat_labels,
            )
            self.root.mkdir(parents=True, exist_ok=True)
            name = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
            table = self.root / name
            table.mkdir()
            try:
                context_files = []
                (table / "context").mkdir()
                premise_path = table / "context" / "premise-initial.md"
                premise_path.write_text(initial_premise, encoding="utf-8")
                for index, item in enumerate(selected_backgrounds, 1):
                    path = table / "context" / f"background-{index}.md"
                    path.write_text(f"# {item['name']}\n\n{item['content']}", encoding="utf-8")
                    context_files.extend(["--context-file", str(path)])
                if material_text:
                    path = table / "context/material.md"
                    path.write_text(material_text, encoding="utf-8")
                    context_files.extend(["--context-file", str(path)])
                media_info = []
                if media:
                    (table / "attachments").mkdir()
                for index, (source, kind) in enumerate(media, 1):
                    target = table / "attachments" / f"{index}-{source.name}"
                    shutil.copy2(source, target)
                    media_info.append({"path": target.relative_to(table).as_posix(), "type": kind})
                created = datetime.now(timezone.utc).isoformat()
                meta = {"topic": topic.strip(), "created": created,
                        "driver": driver, "worker": worker, "timings": [], "stopped": False,
                        "returncode": None, "output": "", "max_rounds": rounds, "round_mode": mode,
                        "backgrounds": [{"id": b["id"], "name": b["name"]} for b in selected_backgrounds],
                        "materials": material_names, "attachments": media_info,
                        "seat_options": choices,
                        "seat_history": [{"ts": created, "driver": driver, "worker": worker,
                                          "seat_options": choices, "action": "start"}],
                        "agent_commands": {a["agent"]: a["command"] for a in self._custom_agents()
                                           if a["agent"] in (driver, worker)}}
                write_json(table / "desktop.json", meta)
                options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
                started = time.monotonic()
                process = subprocess.Popen(self._command("run", table, "--driver", driver, "--worker", worker,
                                           f"--topic={topic.strip()}", "--max-rounds", rounds,
                                           "--premise-file", str(premise_path), *context_files),
                                           env=self._env(meta), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           text=True, encoding="utf-8", errors="replace", **options)
            except BaseException:
                shutil.rmtree(table, ignore_errors=True)
                raise
            self._process, self.active_table = process, table
            self._thread = threading.Thread(target=self._watch, args=(process, table, meta, started), daemon=True)
            self._thread.start()
            return {"ok": True, "table": name}

    @api_method
    def resume_table(self, name, driver, worker, extra_rounds=None, round_mode=None,
                     seat_options=None, premise_text=None):
        with self._mutex:
            if self._process is not None or self._action_jobs:
                raise ValueError("已有讨论或清单拆分正在进行。")
            table = self._table(name)
            info = self._seat(table)
            mode = round_mode or ("auto" if extra_rounds is None else "manual")
            if mode not in ("auto", "manual"):
                raise ValueError("请选择自动或手动轮次。")
            if mode == "auto":
                add_rounds = 10
            else:
                if (isinstance(extra_rounds, bool) or not isinstance(extra_rounds, (int, float))
                        or not 1 <= extra_rounds <= 100 or int(extra_rounds) != extra_rounds):
                    raise ValueError("续聊轮次请填写 1 到 100 的整数。")
                add_rounds = int(extra_rounds)
            self.agents = self._detect_agents()
            available = {a["agent"] for a in self.agents if a["found"]}
            if driver not in available or worker not in available:
                raise ValueError("所选助手暂不可用，请重新检测或安装后再试。")
            choices = self._seat_options(seat_options, driver, worker)
            topic = info["topic"]
            if not topic.strip():
                raise ValueError("原讨论题目为空，无法续聊。")
            log_text = read_text(table / "log.md")
            completed_drivers = sum(1 for m in ENTRY.finditer(log_text) if m[2].endswith("（驾驶位）"))
            target_max_rounds = completed_drivers + add_rounds
            if premise_text and premise_text.strip():
                resume_premise = build_initial_premise(topic=topic, premise_draft=premise_text)
            else:
                existing = read_premise(table)
                resume_premise = existing if existing.strip() else build_initial_premise(
                    topic=topic, legacy_summary=self._legacy_seat_summary(table)
                )
            context_dir = table / "context"
            context_dir.mkdir(exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
            premise_path = context_dir / f"premise-resume-{stamp}.md"
            premise_path.write_text(resume_premise, encoding="utf-8")
            context_files = []
            for path in sorted(context_dir.glob("background-*.md")):
                context_files.extend(["--context-file", str(path)])
            if (context_dir / "material.md").is_file():
                context_files.extend(["--context-file", str(context_dir / "material.md")])
            meta = read_json(table / "desktop.json", {})
            now = datetime.now(timezone.utc).isoformat()
            history = list(meta.get("seat_history", []))
            if not history and meta.get("driver"):
                history.append({"ts": meta.get("created", ""), "driver": meta.get("driver"),
                                "worker": meta.get("worker"), "seat_options": meta.get("seat_options", {}),
                                "action": "start"})
            history.append({"ts": now, "driver": driver, "worker": worker,
                            "seat_options": choices, "action": "resume"})
            agent_commands = dict(meta.get("agent_commands", {}))
            for custom in self._custom_agents():
                if custom["agent"] in (driver, worker):
                    agent_commands[custom["agent"]] = custom["command"]
            meta.update({
                "topic": topic,
                "created": meta.get("created") or now,
                "driver": driver,
                "worker": worker,
                "timings": list(meta.get("timings", [])),
                "stopped": False,
                "returncode": None,
                "output": "",
                "max_rounds": target_max_rounds,
                "round_mode": mode,
                "seat_options": choices,
                "seat_history": history,
                "agent_commands": agent_commands,
            })
            write_json(table / "desktop.json", meta)
            options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
            started = time.monotonic()
            process = subprocess.Popen(
                self._command("run", table, "--driver", driver, "--worker", worker,
                              f"--topic={topic}", "--max-rounds", target_max_rounds,
                              "--premise-file", str(premise_path), "--continue-discussion", *context_files),
                env=self._env(meta), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", **options,
            )
            self._process, self.active_table = process, table
            self._thread = threading.Thread(target=self._watch, args=(process, table, meta, started), daemon=True)
            self._thread.start()
            return {"ok": True, "table": name}

    def _watch(self, process, table, meta, started):
        last = started
        try:
            for line in process.stdout:
                meta["output"] = (meta["output"] + line)[-50000:]
                if re.match(r"第 \d+ 棒：", line):
                    now = time.monotonic()
                    meta["timings"].append(round(now - last, 3))
                    last = now
                with self._mutex:
                    # stop() sets this flag separately while the watcher owns timings.
                    meta["stopped"] = read_json(table / "desktop.json", {}).get("stopped", False)
                    try:
                        write_json(table / "desktop.json", meta)
                    except Exception:
                        self._last_meta_error = traceback.format_exc(limit=6)
            code = process.wait()
            with self._mutex:
                meta["stopped"] = read_json(table / "desktop.json", {}).get("stopped", False)
                meta["returncode"] = code
                try:
                    write_json(table / "desktop.json", meta)
                except Exception:
                    self._last_meta_error = traceback.format_exc(limit=6)
        finally:
            process.stdout.close()
            with self._mutex:
                if self._process is process:
                    self._process = None
                    self.active_table = None

    @api_method
    def stop(self):
        with self._mutex:
            process, table = self._process, self.active_table
            if process is None or process.poll() is not None:
                return {"ok": True}
            meta = read_json(table / "desktop.json", {})
            meta["stopped"] = True
            write_json(table / "desktop.json", meta)
            if os.name == "nt":
                result = subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                        capture_output=True, text=True, encoding="utf-8", errors="replace",
                                        timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
                if result.returncode and process.poll() is None:
                    raise RuntimeError("未能停止讨论，请稍后重试。")
            else:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        # Kill the entire session, including grandchildren that ignore TERM.
        if os.name != "nt":
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if self._thread:
            self._thread.join(timeout=5)
        return {"ok": True}

    @api_method
    def status(self, name):
        return {"ok": True, "text": self._run_command("status", self._table(name))}

    def _seat(self, table):
        text = read_text(table / "seat.md")
        fields = dict(re.findall(r"^- ([^:：\n]+)[:：]\s*(.*)$", text, re.M))
        topic = fields.get("当前任务", "")
        try:
            topic = json.loads(topic)
        except ValueError:
            pass
        meta = read_json(table / "desktop.json", {})
        active = self._process is not None and self.active_table == table
        status = fields.get("状态", "未知")
        if not active and meta.get("stopped") and not (status.startswith("已完成") and (table / "CONCLUSIONS.md").is_file()):
            status = "已停止"
        elif not active and status == "执行中":
            status = "已中断" if meta.get("returncode") is None else "失败"
        if status == "已完成（达上限）":
            status = "已达轮次上限，未完全达成一致"
        return {"name": table.name, "topic": topic or meta.get("topic") or table.name,
                "status": status, "time": meta.get("created") or datetime.fromtimestamp((table / "seat.md").stat().st_mtime, timezone.utc).isoformat(),
                "active": active, "round_mode": meta.get("round_mode", "manual"),
                "max_rounds": meta.get("max_rounds", 3), "rounds": fields.get("当前轮次", "?"),
                "seat_options": meta.get("seat_options", {})}

    @api_method
    def history(self):
        items = []
        if self.root.is_dir():
            for table in self.root.iterdir():
                if table.is_dir() and table.resolve().parent == self.root and (table / "seat.md").is_file():
                    try:
                        items.append(self._seat(table))
                    except OSError:
                        continue
        return {"ok": True, "tables": sorted(items, key=lambda item: item["time"], reverse=True),
                "active": self.active_table.name if self.active_table else None}

    def _log(self, table):
        path = table / "log.md"
        stat = path.stat()
        key = str(table)
        cache = self._cache.get(key)
        if cache and cache[0] == stat.st_mtime_ns and cache[1] == stat.st_size:
            return cache[2]
        # Append-only log: fetch only new bytes. Reset if round-close replaced it.
        if cache and stat.st_size > cache[1] and stat.st_ino == cache[3]:
            with path.open("rb") as stream:
                stream.seek(cache[1])
                data = cache[2] + stream.read()
        else:
            data = path.read_bytes()
        self._cache[key] = (stat.st_mtime_ns, len(data), data, stat.st_ino)
        return data

    @api_method
    def snapshot(self, name):
        table = self._table(name)
        text = self._log(table).decode("utf-8", errors="replace")
        matches = list(ENTRY.finditer(text))
        summaries = read_json(table / "summaries.json", [])
        meta = read_json(table / "desktop.json", {})
        cards, summary_index, previous, stagnant = [], 0, None, 0
        speech_count = 0
        for index, match in enumerate(matches):
            body = text[match.end():matches[index + 1].start() if index + 1 < len(matches) else len(text)].rstrip()
            speaker = match[2]
            if not speaker.endswith(("（驾驶位）", "（执行方）")):
                cards.append({"kind": "notice", "speaker": "讨论提示", "text": body})
                continue
            found = re.findall(r"\[\[SUMMARY\]\](.*?)\[\[/SUMMARY\]\]", body, re.S)
            if found:
                summary = found[-1].strip()
            else:
                saved = summaries[summary_index] if summary_index < len(summaries) else {}
                summary = saved.get("summary", "") if isinstance(saved, dict) else ""
                summary = summary or body[:100]
            summary_index += 1
            timings = meta.get("timings", [])
            cards.append({"kind": "speech", "speaker": speaker, "time": match[1], "chars": len(body),
                          "seconds": timings[speech_count] if speech_count < len(timings) else None,
                          "summary": summary, "text": body})
            speech_count += 1
            premise_match = re.findall(r"\[\[PREMISE\]\](.*?)\[\[/PREMISE\]\]", body, re.S)
            state_match = re.findall(r"\[\[STATE\]\](.*?)\[\[/STATE\]\]", body, re.S)
            card_text = premise_match[-1] if premise_match else (state_match[-1] if state_match else None)
            if card_text is not None:
                counts = state_counts(card_text)
                changes = []
                if counts:
                    for label in ("已定", "未定"):
                        changes.append(f"{label} {previous[label] if previous else 0}→{counts[label]}")
                    if previous and counts["未定"] >= previous["未定"] and counts["已定"] <= previous["已定"]:
                        stagnant += 1
                    else:
                        stagnant = 0
                    previous = counts
                cards.append({"kind": "round", "is_premise": bool(premise_match),
                              "text": card_text.strip(), "changes": " · ".join(changes),
                              "warning": stagnant >= 1})
        info = self._seat(table)
        premise_text = read_premise(table)
        info.update(ok=True, cards=cards, actions=read_json(table / "actions.json", []),
                    actions_busy=name in self._action_jobs, conclusion=read_text(table / "CONCLUSIONS.md"),
                    premise=premise_text,
                    premise_stats=premise_stats(premise_text) if premise_text else None,
                    premise_archives=list_premise_archives(table),
                    seat_history=meta.get("seat_history", []),
                    thinking="正在思考" if info["active"] else "",
                    progress={"round": speech_count // 2 + 1, "total": meta.get("max_rounds", 3),
                              "seat": "驾驶位" if speech_count % 2 == 0 else "执行方",
                              "started": meta.get("created", "")}, active_table=self.active_table.name if self.active_table else None,
                    error="讨论未能完成，请查看下方错误摘要与运行详情。" if meta.get("returncode") not in (None, 0) and not meta.get("stopped") else "",
                    diagnostics=meta.get("output", "") if meta.get("returncode") not in (None, 0) else "")
        if info["error"]:
            diagnosis = failure_attribution(meta.get("output", "") + "\n" + text, self.proxy)
            info["error"] = diagnosis["summary"]
            info["proxy_required"] = diagnosis["proxy_required"]
            info["diagnostics"] = diagnosis["summary"] + "\n\n" + info["diagnostics"]
        return info

    @api_method
    def split_actions(self, name, overwrite=False):
        with self._mutex:
            table = self._table(name)
            info = self._seat(table)
            if info["active"] or info["status"] not in ("已完成", "已达轮次上限，未完全达成一致"):
                raise ValueError("请等讨论完成后再拆分。")
            conclusion = table / "CONCLUSIONS.md"
            if not read_text(conclusion).strip():
                raise ValueError("结论还未产生。")
            if name in self._action_jobs:
                raise ValueError("这场讨论正在拆分，请稍候。")
            if (table / "actions.json").exists() and not overwrite:
                raise ValueError("重新拆分会覆盖现有清单，请先确认。")
            discussion_meta = read_json(table / "desktop.json", {})
            driver = discussion_meta.get("driver")
            if not driver:
                raise ValueError("这场旧讨论没有驾驶位记录，无法自动拆分。")
            self._action_jobs.add(name)
        try:
            # call changes seat/log by design. Use a disposable child table so that
            # extraction never changes this discussion's status, topic or speeches.
            with tempfile.TemporaryDirectory(prefix=".actions-", dir=table) as folder:
                workspace = Path(folder)
                self._run_command("init", workspace)
                task = ("只把背景资料中的讨论结论拆成行动项。不要执行行动，不要写文件。"
                        "输出格式严格为每行一条 - [ ] 动作（负责人/时限如有）。"
                        "不要身份介绍、摘要、代码围栏或其他文字；不要编造负责人和时限。")
                result = subprocess.run(self._command("call", workspace, driver, task,
                                                     "--context-file", conclusion),
                                        env=self._env(discussion_meta), capture_output=True, text=True,
                                        encoding="utf-8", errors="replace", timeout=1800,
                                        **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
                if result.returncode:
                    raise RuntimeError(result.stderr.strip() or "行动清单拆分失败。")
                actions = parse_actions(result.stdout)
            with self._mutex:
                write_json(table / "actions.json", actions)
            return {"ok": True, "actions": actions}
        finally:
            with self._mutex:
                self._action_jobs.discard(name)

    @api_method
    def set_action(self, name, index, done):
        with self._mutex:
            if name in self._action_jobs:
                raise ValueError("正在重新拆分，请稍后勾选。")
            table = self._table(name)
            actions = read_json(table / "actions.json", [])
            if type(index) is not int or not 0 <= index < len(actions) or type(done) is not bool:
                raise ValueError("无效的行动项。")
            actions[index]["done"] = done
            write_json(table / "actions.json", actions)
            return {"ok": True, "actions": actions}

    @api_method
    def export_conclusion(self, name):
        text = read_text(self._table(name) / "CONCLUSIONS.md")
        if not text:
            raise ValueError("结论还未产生。")
        if self._window is None:
            raise RuntimeError("请在应用窗口中导出结论。")
        import webview
        paths = self._window.create_file_dialog(getattr(getattr(webview, "FileDialog", None), "SAVE", getattr(webview, "SAVE_DIALOG", 30)), save_filename="讨论结论.md", file_types=("Markdown (*.md)",))
        if not paths:
            return {"ok": True, "cancelled": True}
        target = Path(paths if isinstance(paths, str) else paths[0])
        target.write_text(text, encoding="utf-8")
        return {"ok": True}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--engine":
        sys.path.insert(0, str(Path(sys._MEIPASS) if getattr(sys, "frozen", False) else ENGINE.parent))
        import driverseat
        sys.argv = [str(ENGINE)] + sys.argv[2:]
        sys.exit(driverseat.main())
    try:
        import webview
    except ImportError:
        raise SystemExit("请先安装桌面依赖：python3 -m pip install -r desktop/requirements.txt")
    backend = Backend()
    ui = (Path(sys._MEIPASS) if getattr(sys, "frozen", False)
          else Path(__file__).resolve().parent) / "ui.html"
    window = webview.create_window("DriverSeat · 双助手讨论", str(ui.resolve()),
                                   js_api=backend, width=1180, height=820, min_size=(820, 600))
    backend._window = window
    window.events.closing += lambda: backend.stop()
    webview.start()


if __name__ == "__main__":
    main()
