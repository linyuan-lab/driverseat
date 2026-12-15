#!/usr/bin/env python3
"""DriverSeat v2: a local, standard-library-only driver/worker table."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import shutil
import sys
import tempfile
import time


TITLE = "# DriverSeat 对话流水\n\n"
SUMMARY = "## 当前总结卡\n"
FIELDS = ("操作方", "执行方", "当前任务", "状态", "当前轮次")
PREMISE_FILE = "premise.md"
PREMISE_ARCHIVE_DIR = "premises"
PREMISE_SECTIONS = (
    "事项归属",
    "金额/期限/目标",
    "已定结论",
    "未决分歧",
    "已推翻说法",
    "数据时点与来源",
    "待核项",
)
PREMISE_ALIASES = {
    "事项归属": "事项归属",
    "归属": "事项归属",
    "归属与范围": "事项归属",
    "事项归属与边界": "事项归属",
    "谁的事": "事项归属",
    "谁的钱": "事项归属",
    "金额/期限/目标": "金额/期限/目标",
    "金额期限目标": "金额/期限/目标",
    "金额、期限、目标": "金额/期限/目标",
    "预算/期限/目标": "金额/期限/目标",
    "资源/期限/目标": "金额/期限/目标",
    "已定结论": "已定结论",
    "已定": "已定结论",
    "已定事项": "已定结论",
    "已确认": "已定结论",
    "已确认结论": "已定结论",
    "未决分歧": "未决分歧",
    "未定": "未决分歧",
    "未定事项": "未决分歧",
    "未决事项": "未决分歧",
    "待决分歧": "未决分歧",
    "分歧": "未决分歧",
    "已推翻说法": "已推翻说法",
    "被推翻的旧说法": "已推翻说法",
    "已推翻旧说法": "已推翻说法",
    "已推翻": "已推翻说法",
    "已否决说法": "已推翻说法",
    "已修正旧前提": "已推翻说法",
    "数据时点与来源": "数据时点与来源",
    "数据与来源": "数据时点与来源",
    "时点与来源": "数据时点与来源",
    "数据来源": "数据时点与来源",
    "数据时点": "数据时点与来源",
    "待核项": "待核项",
    "待核": "待核项",
    "待核实": "待核项",
    "待核实项": "待核项",
    "待确认": "待核项",
    "待确认项": "待核项",
}
PREMISE_FORMAT_HINT = (
    "[[PREMISE]]…[[/PREMISE]] 必须包含以下 7 个固定栏目（不可删栏，暂无请写“暂无”）：\n"
    "## 事项归属\n## 金额/期限/目标\n## 已定结论\n## 未决分歧\n## 已推翻说法\n## 数据时点与来源\n## 待核项\n"
    "凡未核实内容一律保留在「待核项」并标 [待核]，被证伪的旧说法移入「已推翻说法」。"
)
TRANSFER_TEMPLATES = {
    "general": {
        "key": "general",
        "name": "通用 / 私密",
        "description": "适用于个人长期背景、偏好、家庭或一般事务搬运",
        "prompt": (
            "请把你记住的关于我的长期背景与当前重要事项，严格按以下 7 个固定栏目整理成一份前提底稿输出。"
            "要求：不要评论、不要给建议、不要脑补；凡是不确定、过期或靠推测的内容，一律放到「待核项」并标上 [待核]，不要写成既定事实。\n\n"
            "## 事项归属\n- 说明涉及谁的事、个人独立事项还是与他人/家庭共同事项、边界是什么。\n\n"
            "## 金额/期限/目标\n- 涉及的关键资源/预算、时间节点、核心目标与硬约束（如无写“暂无”）。\n\n"
            "## 已定结论\n- 我明确确认过、长期稳定或已拍板的原则、偏好与决定。\n\n"
            "## 未决分歧\n- 我仍在权衡的选项、尚未拿定的主意或存在的矛盾点。\n\n"
            "## 已推翻说法\n- 之前提过但已被我否决、修正或不再适用的旧前提/旧方案。\n\n"
            "## 数据时点与来源\n- 上述信息对应的大致时间点与来源（例如“对话自述，YYYY-MM”）。\n\n"
            "## 待核项\n- [待核] 列出你不确定是否仍有效、可能已变化或需要我再次确认的内容。"
        ),
    },
    "finance": {
        "key": "finance",
        "name": "财务",
        "description": "适用于资金、投资、预算与仓位讨论，强调资金归属与时点",
        "prompt": (
            "请把你记住的关于当前财务/资金/投资讨论的全部背景前提，严格按以下 7 个固定栏目整理成一份前提底稿输出。"
            "要求：不要给投资建议、不要脑补数字；必须严格区分“谁的钱”以及“单独核算还是合并组合”；"
            "凡是不确定或时点不明的数字，一律放进「待核项」并标 [待核]。\n\n"
            "## 事项归属\n- 明确资金归属（本人自有 / 代管 / 共同资金等）、是否单独核算还是纳入整体组合、涉及的账户或范围边界。\n\n"
            "## 金额/期限/目标\n- 列出本金/预算/仓位金额、投资或使用期限、收益/流动性/风控目标及不可突破的底线。\n\n"
            "## 已定结论\n- 已明确拍板的资金规则、风控红线、排除项或已执行动作。\n\n"
            "## 未决分歧\n- 仍在比较的标的/配置方案、核心顾虑或待拍板的取舍。\n\n"
            "## 已推翻说法\n- 曾被误记、已证伪或已放弃的旧口径/旧假设（例如归属误判、过时方案）。\n\n"
            "## 数据时点与来源\n- 每项关键金额、比例、行情或账单数据的具体日期与来源（如“某年某月自述/账单/公开报价”）。\n\n"
            "## 待核项\n- [待核] 列出缺少时点、金额待复核、归属边界待确认或可能已变动的数据。"
        ),
    },
    "work": {
        "key": "work",
        "name": "工作",
        "description": "适用于项目、业务与技术方案讨论，强调分工归属与口径",
        "prompt": (
            "请把你记住的关于我当前工作/项目/业务讨论的全部背景前提，严格按以下 7 个固定栏目整理成一份前提底稿输出。"
            "要求：不要评论、不要扩展方案、不要编造指标；请隐去不必要的敏感信息；"
            "凡是未确认的假设或可能过期的状态，一律放进「待核项」并标 [待核]。\n\n"
            "## 事项归属\n- 明确项目/任务归属（个人负责 / 团队协作 / 跨方对接）、决策权与协作边界、是独立任务还是组合项目的一部分。\n\n"
            "## 金额/期限/目标\n- 列出资源/预算/人力约束、关键里程碑与截止时间、核心交付目标与验收标准。\n\n"
            "## 已定结论\n- 已确认的需求范围、技术或业务口径、已冻结的方案与前提约束。\n\n"
            "## 未决分歧\n- 尚未收敛的方案分歧、风险争议、待决优先级或外部依赖。\n\n"
            "## 已推翻说法\n- 已被否决的旧思路、证伪的假设或已废弃的约束条件。\n\n"
            "## 数据时点与来源\n- 关键指标、进度、调研结论对应的日期与出处（如“YYYY-MM 复盘/文档/对话自述”）。\n\n"
            "## 待核项\n- [待核] 列出需要再次向相关方核实的状态、数字、权限或假设前提。"
        ),
    },
}
PROTOCOL = """# DriverSeat 执行方协议

1. 入场先自我介绍：名字、角色、擅长什么、可用工具。
2. 每次发言先报身份：名字（执行方）；操作方负责派活和控制节奏。
3. 轮流动手：同一时刻只许一个 agent 改文件或执行动作；被调用时才工作，完成即交还。
4. 只读增量：只读上次行号之后的新消息，不重读全场、不轮询。
5. 前提块机制：每次派问整包附带结构化前提块（事项归属、金额/期限/目标、已定结论、未决分歧、已推翻说法、数据时点与来源、待核项）；结果回来先更新前提块并归档旧版，再派下一轮。
6. 压缩、换席位或重启后不依赖历史记忆；有前提块或总结卡时先声明已读，不得把待核项当作既定事实。
7. 只执行本次任务。文件产物写入给定的 artifacts/ 绝对路径；不改 seat.md、log.md、premise.md、premises/、rounds/ 或 PROTOCOL.md。
8. 每次回复最前面输出 [[SUMMARY]]…[[/SUMMARY]]，用不超过120字人话说明同意了啥、反对了啥、新提了啥；正文不限字数。
"""


# One source of truth for engine commands, discovery, and seat controls.
AGENT_PRESETS = {
    "codex": {"key": "codex", "name": "Codex", "detect": {"binary": "codex", "local": True, "npm": True},
              "command": ["exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "workspace-write", "--color", "never", "-c", 'approval_policy="never"'],
              "input": "stdin", "model": ["-m", "{model}"], "effort": ["-c", 'model_reasoning_effort="{effort}"'],
              "efforts": ["low", "medium", "high", "xhigh", "max", "ultra"], "images": "-i",
              "account_switch": {"mode": "env", "var": "CODEX_HOME", "login_cmd": ["codex", "login"]}},
    "agy": {"key": "agy", "name": "Antigravity", "detect": {"binary": "agy", "local": True, "npm": True},
            "command": ["-p", "{prompt}", "--print-timeout", "30m"], "input": "argv",
            "model": ["--model", "{model}"], "effort": ["--effort", "{effort}"],
            "efforts": ["low", "medium", "high", "xhigh", "max"], "images": "workspace", "account_switch": {"mode": "none"}},
    "claude": {"key": "claude", "name": "Claude Code", "detect": {"binary": "claude", "local": True, "npm": True},
               "command": ["-p", "--dangerously-skip-permissions"], "input": "stdin",
               "model": ["--model", "{model}"], "effort": ["--effort", "{effort}"],
               "efforts": ["low", "medium", "high"], "images": "workspace",
               "account_switch": {"mode": "env", "var": "CLAUDE_CONFIG_DIR", "login_cmd": ["claude"]}},
    "cursor": {"key": "cursor", "name": "Cursor", "detect": {"binary": "cursor-agent", "local": True, "npm": True},
               "command": ["-p", "{prompt}", "--force", "--trust"], "input": "argv",
               "model": ["--model", "{model}"], "effort": [], "efforts": [], "images": "workspace", "account_switch": {"mode": "none"}},
    "copilot": {"key": "copilot", "name": "GitHub Copilot", "detect": {"binary": "copilot", "local": True, "npm": True},
                "command": ["-p", "{prompt}", "-s", "--allow-all-tools"], "input": "argv",
                "model": ["--model", "{model}"], "effort": [], "efforts": [], "images": "--attachment", "account_switch": {"mode": "none"}},
    "gemini": {"key": "gemini", "name": "Gemini", "detect": {"binary": "gemini", "local": True, "npm": True},
               "command": ["-p", "{prompt}"], "input": "argv",
               "model": ["--model", "{model}"], "effort": [], "efforts": [], "images": "workspace", "account_switch": {"mode": "none"}},
    "opencode": {"key": "opencode", "name": "OpenCode", "detect": {"binary": "opencode", "local": True, "npm": True},
                 "command": ["run", "{prompt}"], "input": "argv",
                 "model": ["--model", "{model}"], "effort": [], "efforts": [], "images": "workspace", "account_switch": {"mode": "none"}},
}


def canonical_agent(agent):
    return "agy" if agent == "antigravity" else agent


def agent_override(agent, suffix, environ=None):
    env = os.environ if environ is None else environ
    value = env.get("DRIVERSEAT_" + agent.upper() + suffix)
    if value is None and canonical_agent(agent) == "agy":
        value = env.get("DRIVERSEAT_" + ("ANTIGRAVITY" if agent == "agy" else "AGY") + suffix)
    return value


@contextmanager
def active_seat(seat):
    previous = os.environ.get("DRIVERSEAT_ACTIVE_SEAT")
    os.environ["DRIVERSEAT_ACTIVE_SEAT"] = seat
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("DRIVERSEAT_ACTIVE_SEAT", None)
        else:
            os.environ["DRIVERSEAT_ACTIVE_SEAT"] = previous


def require(condition, message):
    if not condition:
        raise ValueError(message)


@contextmanager
def table_lock(table):
    """Hold an exclusive directory handle for the lifetime of the operation."""
    fd = None
    try:
        if os.name == "nt":
            try:
                import msvcrt
            except ImportError:
                print("警告：无可用锁实现，本次无锁运行。", file=sys.stderr)
            else:
                # Lock a dedicated file inside the table, never the table
                # directory itself: holding the directory with
                # FILE_SHARE_NONE blocks atomic renames of files inside it
                # (prevents WinError 32 on Windows).
                fd = os.open(table / ".driverseat.lock",
                             os.O_RDWR | os.O_CREAT, 0o644)
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                except OSError:
                    os.close(fd)
                    fd = None
                    raise ValueError("本桌正在动手中，请等待当前命令结束。") from None
        else:
            try:
                import fcntl
            except ImportError:
                print("警告：无可用锁实现，本次无锁运行。", file=sys.stderr)
            else:
                fd = os.open(table, os.O_RDONLY)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ValueError("本桌正在动手中，请等待当前命令结束。") from None
        yield
    finally:
        if fd is not None:
            os.close(fd)


def atomic_write(path, content):
    fd, name = tempfile.mkstemp(prefix=".driverseat-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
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


def check_table(table):
    for name in ("seat.md", "log.md", "PROTOCOL.md"):
        require((table / name).is_file(), f"缺少文件：{table / name}（请先 init）")
    for name in ("rounds", "artifacts"):
        require((table / name).is_dir(), f"缺少目录：{table / name}")


def load_seat(table):
    text = (table / "seat.md").read_text(encoding="utf-8")
    head, marker, summary = text.partition(SUMMARY)
    require(marker, "seat.md 缺少「当前总结卡」字段")
    seat = {}
    for key in FIELDS:
        match = re.search(r"^- " + key + r"[:：][ \t]*(.*)$", head, re.MULTILINE)
        require(match is not None or key == "操作方", f"seat.md 缺少字段：{key}")
        value = match.group(1) if match else ""
        if key == "当前任务":
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                pass
        seat[key] = value
    seat["操作方"] = seat["操作方"].strip() or "Driver"
    require(str(seat["当前轮次"]).isdigit() and int(seat["当前轮次"]) >= 1,
            "seat.md 的当前轮次必须是正整数")
    seat["当前轮次"] = int(seat["当前轮次"])
    seat["当前总结卡"] = summary
    return seat


def save_seat(table, seat):
    lines = ["# DriverSeat 本桌状态", ""]
    for key in FIELDS:
        value = seat[key]
        if key == "当前任务":
            value = json.dumps(value, ensure_ascii=False)
        lines.append(f"- {key}: {value}")
    atomic_write(table / "seat.md", "\n".join(lines) + "\n\n" + SUMMARY + seat["当前总结卡"])
    require((table / "seat.md").is_file(), "自检失败：seat.md 不存在")


def append_log(table, speaker, body):
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    entry = f"## [{stamp}] {speaker}\n\n{body.rstrip()}\n\n"
    path = table / "log.md"
    before = path.stat().st_size
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(entry)
    require(path.is_file() and path.stat().st_size > before, "自检失败：log.md 未追加")


def account_environment(agent):
    """Apply a named account only to this seat's matching assistant subprocess."""
    env = os.environ.copy()
    switch = AGENT_PRESETS.get(canonical_agent(agent), {}).get("account_switch", {})
    homes = json.loads(env.get("DRIVERSEAT_ACCOUNT_HOMES", "{}"))
    selected = homes.get(env.get("DRIVERSEAT_ACTIVE_SEAT", "driver"), {})
    if switch.get("mode") == "env" and selected.get("agent") == canonical_agent(agent):
        env[switch["var"]] = selected["home"]
    return env


def codex_environment(table):
    """Keep named homes intact; reuse the default login in a disposable home."""
    env = account_environment("codex")
    homes = json.loads(env.get("DRIVERSEAT_ACCOUNT_HOMES", "{}"))
    selected = homes.get(env.get("DRIVERSEAT_ACTIVE_SEAT", "driver"), {})
    if selected.get("agent") == "codex":
        return env, None
    source = Path(env.get("CODEX_HOME", str(Path.home() / ".codex"))).expanduser().resolve()
    runtime = Path(tempfile.mkdtemp(prefix="driverseat-codex-"))
    try:
        for name in ("config.toml", "auth.json"):
            target = runtime / name
            if (source / name).is_file() and not target.is_symlink() and not target.exists():
                try:
                    target.symlink_to(source / name)
                except OSError:
                    shutil.copyfile(source / name, target)
        temporary = runtime / "tmp"
        temporary.mkdir()
        env["CODEX_HOME"] = str(runtime)
        env["TMPDIR"] = str(temporary)
        return env, runtime
    except BaseException:
        shutil.rmtree(runtime, ignore_errors=True)
        raise


def init_table(table):
    table.mkdir(parents=True, exist_ok=True)
    with table_lock(table):
        initialize_table(table)
    print(f"已初始化：{table}")


def initialize_table(table):
    names = ("seat.md", "log.md", "PROTOCOL.md", "rounds", "artifacts")
    require(not any((table / name).exists() for name in names),
            "目标目录已有桌面文件；拒绝覆盖，请换一个目录。")
    (table / "rounds").mkdir()
    (table / "artifacts").mkdir()
    (table / "PROTOCOL.md").write_text(PROTOCOL, encoding="utf-8")
    (table / "log.md").write_text(TITLE, encoding="utf-8")
    save_seat(table, {"操作方": "Driver", "执行方": "", "当前任务": "",
                      "状态": "待命", "当前轮次": 1, "当前总结卡": ""})
    check_table(table)


def context_section(paths):
    if not paths:
        return ""
    parts = []
    for value in paths:
        path = Path(value).expanduser().resolve()
        parts.append(f"### {path.name}\n\n{path.read_text(encoding='utf-8').lstrip(chr(0xfeff))}")
    return "\n\n## 背景资料\n\n" + "\n\n".join(parts)


def attachment_details(table):
    types = {
        **dict.fromkeys((".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"), "图片"),
        **dict.fromkeys((".mp4", ".mov", ".webm", ".mkv", ".avi"), "视频"),
        **dict.fromkeys((".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"), "音频"),
    }
    folder = table / "attachments"
    files = [(p.relative_to(table).as_posix(), types.get(p.suffix.lower(), "文件"))
             for p in sorted(folder.iterdir()) if p.is_file()] if folder.is_dir() else []
    section = ""
    if files:
        section = "\n\n## 附件\n\n" + "\n".join(f"- {name}（{kind}）" for name, kind in files)
        section += ("\n可读取以上附件；agy 通过工作区文件引用查看图片/视频/音频；"
                    "Codex 图片由 -i 提供，视频/音频仅列路径，不承诺理解。"
                    "助手对音频细节的描述可能不准，请以原文为准。\n")
    return section, [name for name, kind in files if kind == "图片"]


def _is_premise_placeholder(value):
    clean = re.sub(r"^[\s\-*•]+", "", value).strip()
    return clean in ("", "无", "无。", "暂无", "暂无。", "（无）", "（暂无）", "（待补）", "待补")


def _clean_premise_heading(line):
    stripped = line.strip()
    if not stripped:
        return None, None
    # Strip markdown heading / list / bold wrappers before checking canonical names.
    clean = re.sub(r"^(?:#{1,6}\s+|[-*•]\s+|\d+[.)、]\s+)+", "", stripped)
    clean = clean.replace("**", "").replace("__", "").strip()
    match = re.match(r"^([^:：\n]+?)(?:[:：]\s*(.*))?$", clean)
    if not match:
        return None, None
    key = match.group(1).replace("／", "/").strip()
    canonical = PREMISE_ALIASES.get(key)
    if canonical is None:
        return None, None
    return canonical, (match.group(2) or "").strip()


def has_all_premise_sections(text):
    return all(re.search(r"^##\s+" + re.escape(section) + r"\s*$", text, re.M)
               for section in PREMISE_SECTIONS)


def parse_premise(text):
    sections = {section: [] for section in PREMISE_SECTIONS}
    extra_lines = []
    header_note = ""
    current = None
    for raw_line in text.lstrip("\ufeff").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if current is None and re.match(r"^#\s+前提块", line):
            continue
        if current is None and line.startswith(">"):
            if not header_note:
                header_note = line.lstrip(">").strip()
            continue
        heading, tail = _clean_premise_heading(raw_line)
        if heading is not None:
            current = heading
            if tail and not _is_premise_placeholder(tail):
                sections[current].append(tail)
            continue
        # Legacy STATE blocks often end with a 下一步/待办 section; map to 未决分歧 only if non-empty.
        plain = re.sub(r"^[\s#>*-]+", "", line).replace("**", "").strip()
        if re.match(r"^(?:下一步|待办|行动)[:：]?(.*)$", plain):
            tail = re.sub(r"^(?:下一步|待办|行动)[:：]?", "", plain).strip()
            current = "待核项"
            if tail and not _is_premise_placeholder(tail):
                sections[current].append(tail)
            continue
        item = re.sub(r"^(?:[-*•]|\d+[.)、])\s+", "", line).strip()
        if not item or _is_premise_placeholder(item):
            continue
        if current is not None:
            sections[current].append(item)
        else:
            extra_lines.append(item)
    return sections, extra_lines, header_note


def format_premise(sections, note="", round_num=None):
    title = f"# 前提块（第 {round_num} 轮）" if round_num else "# 前提块"
    lines = [title]
    if note:
        lines.append(f"> {note}")
    lines.append("")
    for section in PREMISE_SECTIONS:
        lines.append(f"## {section}")
        items = [item for item in sections.get(section, []) if item and not _is_premise_placeholder(item)]
        if items:
            for item in items:
                lines.append(f"- {item}")
        else:
            lines.append("- 暂无")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _tag_unverified(item):
    return item if ("待核" in item) else f"[待核] {item}"


def format_premise_draft(raw_text, source_label="外部搬运底稿"):
    sections, extra_lines, _ = parse_premise(raw_text)
    for line in extra_lines:
        sections["待核项"].append(_tag_unverified(line))
    # Pasted text from external sources is a draft, never settled fact before review.
    sections["已定结论"] = [_tag_unverified(item) for item in sections["已定结论"]]
    sections["待核项"] = [_tag_unverified(item) for item in sections["待核项"]]
    if not sections["待核项"]:
        sections["待核项"].append("[待核] 核对以上搬运底稿的事项归属、金额/期限/目标与数据时点（确认前不作既定事实）")
    note = f"底稿状态：待核（来自{source_label}；贴回内容仅作底稿，未核实项标 [待核]，请逐轮核实补齐）"
    return format_premise(sections, note=note)


def build_initial_premise(topic="", premise_draft="", legacy_summary="",
                          background_names=None, material_names=None):
    if premise_draft and premise_draft.strip():
        cleaned = premise_draft.lstrip("\ufeff").strip()
        if has_all_premise_sections(cleaned):
            return cleaned + "\n"
        return format_premise_draft(cleaned)
    sections = {section: [] for section in PREMISE_SECTIONS}
    if legacy_summary and legacy_summary.strip():
        parsed, extra, _ = parse_premise(legacy_summary)
        for section in PREMISE_SECTIONS:
            sections[section].extend(parsed[section])
        for line in extra:
            sections["待核项"].append(_tag_unverified(line))
    if not sections["事项归属"]:
        sections["事项归属"].append("[待核] 尚未明确（请核对谁的事/谁的钱、单独还是组合）")
    if not sections["金额/期限/目标"]:
        sections["金额/期限/目标"].append("[待核] 尚未明确（请核对金额/规模、期限与核心目标）")
    if not sections["未决分歧"] and topic and topic.strip():
        one_line = " ".join(topic.strip().split())
        preview = one_line[:80] + ("…" if len(one_line) > 80 else "")
        sections["未决分歧"].append(f"围绕题目「{preview}」展开讨论并收敛结论")
    if not sections["数据时点与来源"]:
        sections["数据时点与来源"].append("[待核] 暂无明确数据时点与出处（讨论中补齐）")
    if not sections["待核项"]:
        sections["待核项"].append("[待核] 核对事项归属、金额/期限/目标及关键数据来源")
    attached = [name for name in (*(background_names or ()), *(material_names or ())) if name]
    if attached:
        sections["待核项"].append(f"[待核] 已引入参考材料/背景（核对口径与时点）：{'、'.join(attached)}")
    note = "底稿状态：初稿（派问前请扫一眼核对，未核实内容标 [待核] 不作既定事实）"
    return format_premise(sections, note=note)


def merge_premise(base_text, update_text, is_legacy_state=False, round_num=None):
    base_sections, base_extra, _ = parse_premise(base_text or "")
    for line in base_extra:
        base_sections["待核项"].append(_tag_unverified(line))
    new_sections, new_extra, new_note = parse_premise(update_text or "")
    merged = {section: list(base_sections[section]) for section in PREMISE_SECTIONS}
    if is_legacy_state:
        if new_sections["已定结论"]:
            merged["已定结论"] = new_sections["已定结论"]
        if new_sections["未决分歧"]:
            merged["未决分歧"] = new_sections["未决分歧"]
        if new_sections["待核项"]:
            merged["待核项"] = new_sections["待核项"]
        if not (new_sections["已定结论"] or new_sections["未决分歧"]) and new_extra:
            merged["已定结论"] = new_extra
    else:
        for section in PREMISE_SECTIONS:
            if new_sections[section]:
                merged[section] = new_sections[section]
            elif re.search(r"^##\s+" + re.escape(section) + r"\s*$", update_text or "", re.M):
                # Explicitly emitted section with "暂无" clears prior items intentionally.
                merged[section] = []
        for line in new_extra:
            merged["待核项"].append(_tag_unverified(line))
    return format_premise(merged, note=new_note, round_num=round_num)


def premise_stats(text):
    sections, extra, _ = parse_premise(text or "")
    filled = sum(1 for section in PREMISE_SECTIONS if sections[section])
    unverified = 0
    for section in PREMISE_SECTIONS:
        for item in sections[section]:
            if section == "待核项" or "待核" in item:
                unverified += 1
    unverified += len(extra)
    return {
        "sections_filled": filled,
        "sections_total": len(PREMISE_SECTIONS),
        "unverified_count": unverified,
        "has_unverified": unverified > 0,
        "chars": len(text or ""),
    }


def read_premise(table):
    path = table / PREMISE_FILE
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def list_premise_archives(table):
    folder = table / PREMISE_ARCHIVE_DIR
    if not folder.is_dir():
        return []
    index_map = {}
    index_path = folder / "index.json"
    if index_path.is_file():
        try:
            raw = json.loads(index_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                index_map = {item["file"]: item for item in raw if isinstance(item, dict) and "file" in item}
        except (ValueError, OSError):
            index_map = {}
    archives = []
    for path in folder.iterdir():
        if not path.is_file():
            continue
        match = re.fullmatch(r"premise-v(\d+)\.md", path.name)
        if not match:
            continue
        version = int(match.group(1))
        meta = index_map.get(path.name, {})
        archives.append({
            "version": version,
            "file": path.name,
            "ts": meta.get("ts", ""),
            "round": meta.get("round"),
            "speaker": meta.get("speaker", ""),
            "reason": meta.get("reason", ""),
            "text": path.read_text(encoding="utf-8"),
        })
    return sorted(archives, key=lambda item: item["version"])


def save_premise(table, content, round_num=None, speaker="", reason="update", archive_existing=True):
    normalized = content.rstrip() + "\n"
    path = table / PREMISE_FILE
    archived = None
    if archive_existing and path.is_file():
        old_bytes = path.read_bytes()
        old_text = old_bytes.decode("utf-8", errors="replace")
        if old_bytes and (old_text != normalized or reason.startswith(("round-", "worker-round-", "call-update", "round-close"))):
            folder = table / PREMISE_ARCHIVE_DIR
            folder.mkdir(exist_ok=True)
            versions = [
                int(m.group(1))
                for p in folder.iterdir()
                if p.is_file()
                for m in (re.fullmatch(r"premise-v(\d+)\.md", p.name),)
                if m
            ]
            next_version = max(versions, default=0) + 1
            archive = folder / f"premise-v{next_version:03d}.md"
            require(not archive.exists(), f"前提块归档编号冲突，拒绝覆盖：{archive}")
            with archive.open("xb") as stream:
                stream.write(old_bytes)
            require(archive.is_file() and archive.read_bytes() == old_bytes,
                    "自检失败：前提块归档不存在或内容不符")
            index_path = folder / "index.json"
            records = []
            if index_path.is_file():
                try:
                    loaded = json.loads(index_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, list):
                        records = loaded
                except (ValueError, OSError):
                    records = []
            records.append({
                "version": next_version,
                "file": archive.name,
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "round": round_num,
                "speaker": speaker,
                "reason": reason,
            })
            atomic_write(index_path, json.dumps(records, ensure_ascii=False, indent=2) + "\n")
            archived = archive
    atomic_write(path, normalized)
    require(path.is_file(), "自检失败：premise.md 不存在")
    return archived


def call_worker(table, agent, task, context_files=None, premise_file=None):
    adapter_command(agent, "")
    supplemental = context_section(context_files) + attachment_details(table)[0]
    label = agent_label(agent)
    check_table(table)
    with table_lock(table):
        seat = load_seat(table)
        if premise_file is not None:
            raw_premise = Path(premise_file).expanduser().resolve().read_text(encoding="utf-8").lstrip("\ufeff")
            premise_text = build_initial_premise(topic=task, premise_draft=raw_premise)
            save_premise(table, premise_text, round_num=seat["当前轮次"],
                         speaker=f"{seat['操作方']}（操作方）", reason="call-premise")
            seat["当前总结卡"] = premise_text
        else:
            premise_text = read_premise(table)
        prompt = f"{seat['操作方']}（操作方）\n\n"
        if premise_text.strip():
            prompt += "## 当前前提块（整包）\n\n" + premise_text.rstrip() + "\n\n"
        elif seat["当前总结卡"].strip():
            prompt += "上一轮总结卡：\n" + seat["当前总结卡"].rstrip() + "\n\n"
        prompt += ("本次是新的非交互执行会话，不依赖历史记忆。先自我介绍名字、执行方角色、擅长事项和可用工具；"
                   "若附有前提块或总结卡，先声明已读并遵守其中约束（不得把待核项当作既定事实）。每条发言先报身份（名字＋执行方）。\n"
                   + PROTOCOL + "\n任务正文：\n" + task + "\n\n"
                   f"产物要求：任务要求写文件时，只写进 {table / 'artifacts'}（绝对路径）。\n"
                   "只可在本桌目录内工作，不修改桌面状态和流水。"
                   "只根据给定前提块或总结卡回答的任务，不读取历史流水、归档或其他文件。\n")
        prompt += supplemental
        before = (table / "log.md").stat().st_size
        append_log(table, f"{seat['操作方']}（操作方）", prompt)
        seat.update({"执行方": agent, "当前任务": task, "状态": "执行中"})
        save_seat(table, seat)
        code, output, diagnostics = invoke_agent(table, agent, prompt)
        body = output.rstrip() or "（无标准输出）"
        if diagnostics and (agent == "codex" or code):
            body += f"\n\n### {label} 执行诊断（stderr 原文）\n\n" + diagnostics.rstrip()
        if code:
            body += f"\n\n调用失败：{label} 退出码 {code}。"
        append_log(table, f"{label}（执行方）", body)
        if not code:
            new_premise = block(output, "PREMISE")
            if new_premise:
                updated = merge_premise(premise_text, new_premise, round_num=seat["当前轮次"])
                save_premise(table, updated, round_num=seat["当前轮次"],
                             speaker=f"{label}（执行方）", reason="call-update")
                seat["当前总结卡"] = updated
        seat["状态"] = "失败" if code else "已完成"
        save_seat(table, seat)
        check_table(table)
        require((table / "log.md").stat().st_size > before, "自检失败：log.md 未追加")
        if output:
            print(output, end="" if output.endswith("\n") else "\n")
        if diagnostics:
            print(diagnostics, file=sys.stderr, end="" if diagnostics.endswith("\n") else "\n")
        if code:
            print(f"错误：{label} 调用失败（退出码 {code}），已记入 log.md 和 seat.md。", file=sys.stderr)
        return code if 0 <= code <= 255 else 1


DISCUSSION_PROTOCOL = """DriverSeat 讨论协议：
发言先报身份（名字＋驾驶位/执行方），每次都是独立会话，不依赖历史记忆；先声明已读当前前提块。
双方平等参与、亮自己的立场；不为讨论而讨论、目标是解决问题；有分歧处摆事实讲理由。
严格遵守前提块中的事项归属、金额/期限/目标与已推翻说法，不得把「待核项」当作既定事实；发现前提错误立即指出。
驾驶位整理需求、实质表态并推进：卡住换角度、聊偏拉回、逐题收敛，每棒必须更新完整 [[PREMISE]]…[[/PREMISE]] 前提块，结论如实标注未解事项。
执行方实质回应，可赞同、反驳、反问、挑前提漏洞。双方不写文件、不动桌面文件、不读取历史或其他文件；只依据给定上下文发言。
"""


def agent_label(agent):
    return AGENT_PRESETS.get(canonical_agent(agent), {}).get("name", agent)


def adapter_command(agent, prompt, images=None):
    require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", agent), "适配器名字格式无效")
    key = "DRIVERSEAT_" + agent.upper()
    custom = agent_override(agent, "_CMD")
    preset = AGENT_PRESETS.get(canonical_agent(agent))
    if custom is not None:
        try:
            template = json.loads(custom)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{key}_CMD 必须是 JSON argv 数组：{exc}") from None
        require(isinstance(template, list) and template and
                all(isinstance(part, str) for part in template) and
                any("{prompt}" in part for part in template),
                f"{key}_CMD 必须是含 {{prompt}} 的非空字符串数组")
    else:
        require(preset is not None, f"不支持适配器 {agent!r}：请设置 {key}_CMD")
        binary = agent_override(agent, "_BIN") or shutil.which(preset["detect"]["binary"])
        require(binary, f"找不到 {agent}：请设置 {key}_BIN 或加入 PATH")
        template = [os.path.expanduser(binary), *preset["command"]]
        try:
            seats = json.loads(os.environ.get("DRIVERSEAT_SEAT_OPTIONS", "{}"))
            options = seats.get(os.environ.get("DRIVERSEAT_ACTIVE_SEAT", "driver"), {})
            require(isinstance(options, dict), "座位选项必须是对象")
            model, effort = options.get("model", ""), options.get("effort", "")
            require(isinstance(model, str) and isinstance(effort, str), "模型和强度必须是文本")
        except (json.JSONDecodeError, AttributeError):
            raise ValueError("座位选项格式无效") from None
        if model:
            template.extend(part.replace("{model}", model) for part in preset["model"])
        if effort:
            require(effort in preset["efforts"], f"{agent} 不支持强度 {effort!r}")
            template.extend(part.replace("{effort}", effort) for part in preset["effort"])
    via_stdin = custom is None and preset["input"] == "stdin"
    if not via_stdin and len(prompt) > 30000:
        raise ValueError("发言材料过长，超出该助手的单次调用上限")
    command = [part.replace("{prompt}", prompt) for part in template]
    if custom is None and preset["images"] != "workspace":
        for filename in images or []:
            command.extend([preset["images"], str(filename)])
    return command


def invoke_agent(table, agent, prompt, timeout=None):
    runtime = None
    try:
        images = attachment_details(table)[1]
        command = adapter_command(agent, prompt, images) if images else adapter_command(agent, prompt)
        env = account_environment(agent)
        if canonical_agent(agent) == "codex":
            env, runtime = codex_environment(table)
        via_stdin = (agent_override(agent, "_CMD") is None and
                     AGENT_PRESETS.get(canonical_agent(agent), {}).get("input") == "stdin")
        result = subprocess.run(
            command, cwd=table, env=env,
            **({"input": prompt} if via_stdin else {"stdin": subprocess.DEVNULL}),
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            check=False, timeout=timeout,
            **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired as exc:
        def decoded(value):
            return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value or ""
        return 124, decoded(exc.stdout), decoded(exc.stderr) + f"\n调用超时（{timeout} 秒）。"
    except OSError as exc:
        return 1, "", f"无法启动 {agent_label(agent)}：{exc}"
    except KeyboardInterrupt:
        return 130, "", f"操作方中断了 {agent_label(agent)} 调用。"

    finally:
        if runtime is not None:
            shutil.rmtree(runtime, ignore_errors=True)


def concludes(output):
    return bool(re.search(r"^[ \t]*\[\[CONCLUDE\]\][ \t]*\r?$", output, re.M))


def block(output, name):
    matches = re.findall(r"\[\[" + name + r"\]\](.*?)\[\[/" + name + r"\]\]",
                      output, re.DOTALL)
    return matches[-1].strip() if matches else ""


def discussion_entries(table):
    # Only the runner reads the log. No historical log goes into agent prompts.
    text = (table / "log.md").read_text(encoding="utf-8")
    pattern = r"^## \[\d{4}-\d\d-\d\dT[^\]\n]+\] ([^\n]+)\n\n"
    matches = list(re.finditer(pattern, text, re.MULTILINE))
    entries = []
    for index, match in enumerate(matches):
        speaker = match.group(1)
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        if speaker.endswith(("（驾驶位）", "（执行方）")):
            entries.append((speaker, text[match.end():end].rstrip()))
    return entries


def discussion_prompt(agent, role, brief, state, latest, opening, topic, final, premise=""):
    prompt = DISCUSSION_PROTOCOL + f"\n你是 {agent_label(agent)}（{role}）。\n"
    prompt += ("每次回复最前面必须输出 [[SUMMARY]]…[[/SUMMARY]] 摘要块："
               "不超过120字人话，写清同意了啥／反对了啥／新提了啥。正文不设字数限制，自由充分发挥。\n")
    if premise and premise.strip():
        prompt += f"\n## 当前前提块（整包）\n\n{premise.strip()}\n\n"
    if opening:
        prompt += (f"人的题目：\n{topic}\n\n整理需求简报，用 [[BRIEF]]…[[/BRIEF]] 包裹；"
                   "亮自己的开场立场并给执行方第一段发言；"
                   f"末尾必须输出更新后的完整前提块：\n{PREMISE_FORMAT_HINT}\n")
    else:
        prompt += f"\n需求简报：\n{brief}\n\n"
        if state.strip() and state.strip() != (premise or "").strip():
            prompt += f"最新状态卡：\n{state}\n\n"
        prompt += f"对方最新发言全文：\n{latest}\n\n"
        if role == "驾驶位":
            prompt += ("实质表态并推进讨论，末尾必须输出更新后的完整前提块：\n"
                       f"{PREMISE_FORMAT_HINT}\n"
                       "若达成结论，给独占一行的 [[CONCLUDE]] 标记与 [[CONCLUSION]]…[[/CONCLUSION]] 结论全文。\n")
        else:
            prompt += ("先报身份、声明已读当前前提块、亮自己立场、实质回应（如发现前提块中事项归属/金额/时点/待核项有误请明确指出），"
                       "不写文件、不动桌面文件。\n")
    if final:
        prompt += ("已到驾驶位轮次上限，本棒必须综合给出最终结论，标注尚未解决事项；"
                   "输出独占一行的 [[CONCLUDE]] 及 [[CONCLUSION]]…[[/CONCLUSION]]，末尾保留完整前提块。\n")
    return prompt


def run_table(table, driver, worker, topic, max_rounds, timeout,
              context_files=None, premise_file=None, continue_discussion=False):
    require(topic.strip(), "题目不能为空")
    supplemental = context_section(context_files) + attachment_details(table)[0]
    adapter_command(driver, "")
    with active_seat("worker"):
        adapter_command(worker, "")
    table.mkdir(parents=True, exist_ok=True)
    with table_lock(table):
        if not (table / "seat.md").exists():
            initialize_table(table)
            print(f"已初始化：{table}", flush=True)
        check_table(table)
        seat = load_seat(table)
        entries = discussion_entries(table)
        # A v1 table may have worker entries but no automatic discussion yet.
        first_driver = next((i for i, (speaker, _) in enumerate(entries)
                             if speaker.endswith("（驾驶位）")), len(entries))
        entries = entries[first_driver:]
        require(not entries or seat["当前任务"] == topic,
                "续跑题目与桌面当前任务不一致，请使用原题目或新建桌子")
        brief_path, state_path = table / "brief.md", table / "state.md"
        brief = brief_path.read_text(encoding="utf-8") if brief_path.exists() else ""
        state = state_path.read_text(encoding="utf-8") if state_path.exists() else ""
        premise = read_premise(table)
        drivers = [body for speaker, body in entries if speaker.endswith("（驾驶位）")]
        # Recover cards if interrupted after append_log but before atomic_write.
        if drivers:
            brief = block(drivers[0], "BRIEF") or brief
            state = block(drivers[-1], "STATE") or state
            recovered_premise = block(drivers[-1], "PREMISE")
            if recovered_premise and (not premise.strip() or len(drivers) > seat["当前轮次"]):
                premise = merge_premise(premise, recovered_premise, round_num=len(drivers))
                save_premise(table, premise, round_num=len(drivers),
                             speaker="System（系统）", reason="recover",
                             archive_existing=bool(read_premise(table).strip()))
            if supplemental and supplemental not in brief:
                brief += supplemental
            if brief:
                atomic_write(brief_path, brief + "\n")
            if state:
                atomic_write(state_path, state + "\n")
        if premise_file is not None:
            raw_premise = Path(premise_file).expanduser().resolve().read_text(encoding="utf-8").lstrip("\ufeff")
            new_premise = build_initial_premise(topic=topic, premise_draft=raw_premise)
            save_premise(table, new_premise, round_num=len(drivers) + 1,
                         speaker="用户", reason="resume-premise" if entries else "init")
            premise = new_premise
        elif not premise.strip():
            context_names = [Path(p).name for p in (context_files or ())]
            premise = build_initial_premise(topic=topic, legacy_summary=seat["当前总结卡"],
                                            background_names=context_names)
            save_premise(table, premise, round_num=len(drivers) + 1,
                         speaker="System（系统）", reason="init", archive_existing=False)
        prior_driver, prior_worker = seat["操作方"], seat["执行方"]
        seat_switched = bool(entries) and (prior_driver != driver or prior_worker != worker)
        if entries and (seat_switched or continue_discussion):
            append_log(table, "System（系统）",
                       f"续聊/换席位开始：驾驶位 {agent_label(driver)}，执行方 {agent_label(worker)}；"
                       "已整包重发当前前提块，不依赖席位历史记忆。")
        seat.update({"操作方": driver, "执行方": worker, "当前任务": topic, "状态": "执行中"})
        save_seat(table, seat)

        def finish(output, capped):
            conclusion = block(output, "CONCLUSION")
            require(conclusion, "驾驶位结论块为空")
            atomic_write(table / "CONCLUSIONS.md", conclusion + "\n")
            seat["状态"] = "已完成（达上限）" if capped else "已完成"
            seat["当前总结卡"] = (premise or state).rstrip() + "\n"
            save_seat(table, seat)
            print(f"讨论结束：{seat['状态']}；结论：{table / 'CONCLUSIONS.md'}", flush=True)
            return 0

        if drivers and concludes(drivers[-1]) and block(drivers[-1], "CONCLUSION") and not continue_discussion:
            return finish(drivers[-1], seat["当前轮次"] >= max_rounds)
        rounds = len(drivers)
        if continue_discussion:
            require(max_rounds > rounds, "续聊轮次上限必须大于已完成轮次")
        driver_turn = not entries or entries[-1][0].endswith("（执行方）")
        while True:
            # If a previous run stopped at its cap without a conclusion, synthesize now.
            if rounds >= max_rounds:
                driver_turn = True
            role = "驾驶位" if driver_turn else "执行方"
            agent = driver if driver_turn else worker
            opening = driver_turn and rounds == 0
            final = driver_turn and rounds + 1 >= max_rounds
            opposite = "（执行方）" if driver_turn else "（驾驶位）"
            latest = next((body for speaker, body in reversed(entries)
                           if speaker.endswith(opposite)), "")
            prompt = discussion_prompt(agent, role, brief, state, latest, opening, topic, final, premise=premise)
            if supplemental and supplemental not in prompt:
                prompt += supplemental
            for attempt in range(2):
                with active_seat("driver" if driver_turn else "worker"):
                    code, output, diagnostics = invoke_agent(table, agent, prompt, timeout)
                error = ""
                if code:
                    error = f"退出码 {code}"
                elif not output.strip():
                    error = "空输出"
                elif driver_turn:
                    if not (block(output, "PREMISE") or block(output, "STATE")):
                        error = "缺少非空 STATE 块"
                    elif opening and not block(output, "BRIEF"):
                        error = "缺少非空 BRIEF 块"
                    elif (final or concludes(output)) and not block(output, "CONCLUSION"):
                        error = "缺少非空 CONCLUSION 块"
                    elif final and not concludes(output):
                        error = "上限收尾缺少 CONCLUDE 标记"
                if not error:
                    break
                if error == "缺少非空 STATE 块":
                    prompt += "\n上一条发言缺少 [[STATE]]…[[/STATE]] 块（建议输出完整 [[PREMISE]]…[[/PREMISE]] 前提块），请补齐后重新发言。\n"
                elif error.startswith("缺少非空 "):
                    missing = error.split()[1]
                    prompt += f"\n上一条发言缺少 [[{missing}]]…[[/{missing}]] 块，请补齐后重新发言。\n"
                elif error == "上限收尾缺少 CONCLUDE 标记":
                    prompt += "\n上一条发言缺少独占一行的 [[CONCLUDE]] 标记，请补齐后重新发言。\n"
                body = (output.rstrip() or "（无标准输出）") + f"\n\n调用失败：{agent_label(agent)}（{role}），{error}。"
                if diagnostics:
                    body += "\n\n### 执行诊断（stderr 原文）\n\n" + diagnostics.rstrip()
                body += "\n" + ("同一棒重试 1 次。" if attempt == 0 and code != 130 else "停止运行。")
                append_log(table, "System（系统）", body)
                if attempt == 1 or code == 130:
                    seat["状态"] = "失败"
                    save_seat(table, seat)
                    print(f"错误：{agent_label(agent)}（{role}）调用失败：{error}，已记入 log.md。", file=sys.stderr)
                    return code if 0 < code <= 255 else 1
            # Persist the full successful speech before updating any cards or calling again.
            append_log(table, f"{agent_label(agent)}（{role}）", output)
            summaries_path = table / "summaries.json"
            summaries = json.loads(summaries_path.read_text(encoding="utf-8")) if summaries_path.exists() else []
            summaries.append({"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                              "speaker": f"{agent_label(agent)}（{role}）",
                              "summary": block(output, "SUMMARY") or output.strip()[:100]})
            atomic_write(summaries_path, json.dumps(summaries, ensure_ascii=False, indent=2) + "\n")
            entries.append((f"{agent_label(agent)}（{role}）", output))
            print(f"第 {len(entries)} 棒：{role} {agent_label(agent)} 已发言（{len(output)} 字）", flush=True)
            if driver_turn:
                rounds += 1
                if opening:
                    brief = block(output, "BRIEF")
                    if supplemental and supplemental not in brief:
                        brief += supplemental
                    atomic_write(brief_path, brief + "\n")
                new_premise_raw = block(output, "PREMISE")
                new_state_raw = block(output, "STATE")
                updated_premise = merge_premise(
                    premise,
                    new_premise_raw or new_state_raw,
                    is_legacy_state=not bool(new_premise_raw),
                    round_num=rounds,
                )
                save_premise(table, updated_premise, round_num=rounds,
                             speaker=f"{agent_label(agent)}（{role}）", reason=f"round-{rounds}")
                premise = updated_premise
                state = new_state_raw or updated_premise.strip()
                atomic_write(state_path, state + "\n")
                seat.update({"当前轮次": rounds, "当前总结卡": updated_premise})
                save_seat(table, seat)
                if concludes(output):
                    return finish(output, final)
            else:
                worker_premise = block(output, "PREMISE")
                if worker_premise:
                    updated_premise = merge_premise(premise, worker_premise,
                                                    is_legacy_state=False, round_num=rounds)
                    save_premise(table, updated_premise, round_num=rounds,
                                 speaker=f"{agent_label(agent)}（{role}）", reason=f"worker-round-{rounds}")
                    premise = updated_premise
                    seat["当前总结卡"] = updated_premise
                    save_seat(table, seat)
            driver_turn = not driver_turn


def positive(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("必须是正整数")
    return number


def read_log(table, since):
    check_table(table)
    with table_lock(table):
        lines = (table / "log.md").read_text(encoding="utf-8").splitlines(keepends=True)
        print("".join(lines[since:]), end="")
        print(f"\n[log.md 当前总行数：{len(lines)}；下次可用 --since {len(lines)}]")
        check_table(table)


def close_round(table, summary_file=None, premise_file=None):
    check_table(table)
    require(summary_file is not None or premise_file is not None,
            "请提供 --summary 或 --premise 文件")
    summary = summary_file.read_text(encoding="utf-8") if summary_file is not None else ""
    premise_raw = premise_file.read_text(encoding="utf-8") if premise_file is not None else ""
    if summary_file is not None:
        require(summary.strip(), "总结卡文件为空，不能关闭本轮")
    if premise_file is not None:
        require(premise_raw.strip(), "前提块文件为空，不能关闭本轮")
    with table_lock(table):
        seat = load_seat(table)
        archives = [p for p in (table / "rounds").iterdir()
                    if p.is_file() and re.fullmatch(r"round-\d+\.md", p.name)]
        archive = table / "rounds" / f"round-{len(archives) + 1}.md"
        require(not archive.exists(), f"归档编号冲突，拒绝覆盖：{archive}")
        old_log = (table / "log.md").read_bytes()
        with archive.open("xb") as stream:
            stream.write(old_log)
        require(archive.is_file() and archive.read_bytes() == old_log, "自检失败：归档不存在或内容不符")
        existing_premise = read_premise(table)
        if premise_file is not None:
            updated_premise = build_initial_premise(premise_draft=premise_raw)
            save_premise(table, updated_premise, round_num=seat["当前轮次"],
                         speaker=seat["操作方"], reason="round-close")
            seat["当前总结卡"] = summary if summary_file is not None else updated_premise
            source_desc = str(premise_file)
        else:
            if existing_premise.strip():
                updated_premise = merge_premise(existing_premise, summary,
                                                is_legacy_state=not has_all_premise_sections(summary),
                                                round_num=seat["当前轮次"])
                save_premise(table, updated_premise, round_num=seat["当前轮次"],
                             speaker=seat["操作方"], reason="round-close")
            seat["当前总结卡"] = summary
            source_desc = str(summary_file)
        seat["当前轮次"] += 1
        seat["当前任务"] = ""
        seat["状态"] = "待命"
        save_seat(table, seat)
        atomic_write(table / "log.md", TITLE)
        append_log(table, "System（系统）",
                   f"新一轮开始：第 {seat['当前轮次']} 轮。前提块/总结卡来源：{source_desc}；上一轮归档：{archive.name}。")
        check_table(table)
        require(archive.is_file(), "自检失败：归档不存在")
    print(f"已归档：{archive}；当前轮次：{seat['当前轮次']}")


def nonnegative(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("行号必须大于或等于 0")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "call", "read", "status", "round-close", "run", "premise"):
        command = commands.add_parser(name)
        command.add_argument("dir", type=Path)
        if name in ("run", "call"):
            command.add_argument("--context-file", type=Path, action="append", default=[])
            command.add_argument("--premise-file", type=Path, default=None)
        if name == "call":
            command.add_argument("agent")
            command.add_argument("task")
        elif name == "run":
            command.add_argument("--driver", default="agy")
            command.add_argument("--worker", default="codex")
            command.add_argument("--topic", required=True)
            command.add_argument("--max-rounds", type=positive, default=3)
            command.add_argument("--call-timeout", type=positive, default=1800)
            command.add_argument("--continue-discussion", action="store_true")
        elif name == "read":
            command.add_argument("--since", type=nonnegative, default=0)
        elif name == "round-close":
            command.add_argument("--summary", type=Path, default=None)
            command.add_argument("--premise", type=Path, default=None)
    args = parser.parse_args()
    table = args.dir.expanduser().resolve()
    try:
        if args.command == "init":
            init_table(table)
        elif args.command == "call":
            return call_worker(table, args.agent, args.task, args.context_file, args.premise_file)
        elif args.command == "run":
            return run_table(table, args.driver, args.worker, args.topic,
                             args.max_rounds, args.call_timeout, args.context_file,
                             args.premise_file, args.continue_discussion)
        elif args.command == "read":
            read_log(table, args.since)
        elif args.command == "status":
            check_table(table)
            with table_lock(table):
                print((table / "seat.md").read_text(encoding="utf-8"), end="")
                check_table(table)
        elif args.command == "premise":
            check_table(table)
            with table_lock(table):
                text = read_premise(table)
                if not text.strip():
                    seat = load_seat(table)
                    text = build_initial_premise(topic=seat["当前任务"], legacy_summary=seat["当前总结卡"])
                print(text, end="")
        else:
            close_round(
                table,
                args.summary.expanduser().resolve() if args.summary else None,
                args.premise.expanduser().resolve() if args.premise else None,
            )
    except (OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
