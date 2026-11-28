"""Find installed agents without login or credential access."""
import glob
import json
import sys
import os
from pathlib import Path
import shutil
import subprocess


def launch_account_login(command, env):
    """Open an interactive terminal with the chosen assistant's account env."""
    if os.name == "nt":
        return subprocess.Popen([env.get("COMSPEC", "cmd.exe"), "/k", *command],
                                env=env, creationflags=subprocess.CREATE_NEW_CONSOLE)
    if sys.platform == "darwin":
        import shlex
        # Terminal.app does not inherit osascript's environment for new shells.
        keys = {preset["account_switch"]["var"] for preset in AGENT_PRESETS.values()
                if preset["account_switch"]["mode"] == "env"}
        keys.update(("PATH", "PYTHONUTF8", "PYTHONIOENCODING", "GODEBUG",
                     "HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "NO_PROXY", "no_proxy"))
        assignments = [key + "=" + env[key] for key in sorted(keys) if key in env]
        script = "tell application \"Terminal\" to do script " + json.dumps(
            shlex.join(["env", *assignments, *command]), ensure_ascii=False)
        return subprocess.Popen(["osascript", "-e", script], env=env)
    for terminal, flag in (("x-terminal-emulator", "-e"), ("gnome-terminal", "--"),
                           ("konsole", "-e"), ("xterm", "-e")):
        executable = shutil.which(terminal, path=env.get("PATH", ""))
        if executable:
            return subprocess.Popen([executable, flag, *command], env=env)
    raise ValueError("未找到可打开的终端，请先安装终端程序后重试。")

# Also works when app.py is launched directly and when bundled by PyInstaller.
try:
    from driverseat import AGENT_PRESETS, canonical_agent, agent_override
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from driverseat import AGENT_PRESETS, canonical_agent, agent_override


def detect_agent(agent, environ=None):
    env = dict(os.environ if environ is None else environ)
    preset = AGENT_PRESETS[canonical_agent(agent)]
    binary = preset["detect"]["binary"]
    result = {"agent": agent, "key": agent, "name": preset["name"], "found": False,
              "path": None, "version": "", "model": bool(preset["model"]),
              "account_switch": preset["account_switch"],
              "efforts": list(preset["efforts"]), "input": preset["input"], "images": preset["images"]}
    custom = agent_override(agent, "_CMD", env)
    if custom is not None:
        try:
            command = json.loads(custom)
            if not (isinstance(command, list) and command and all(isinstance(p, str) for p in command)
                    and any("{prompt}" in p for p in command)):
                raise ValueError("命令必须是含 {prompt} 的 JSON argv 数组")
            result.update(found=True, version="CMD 覆盖", model=False, efforts=[])
        except ValueError as exc:
            result["error"] = str(exc)
        return result
    candidates = []
    override = agent_override(agent, "_BIN", env)
    if override:
        override = os.path.expandvars(os.path.expanduser(override))
        candidates.append(override)
    located = shutil.which(binary, path=env.get("PATH", ""))
    if located:
        candidates.append(located)
    local = env.get("LOCALAPPDATA")
    if agent == "codex":
        if local:
            matches = glob.glob(str(Path(local) / "OpenAI" / "Codex" / "bin" / "*" / "codex.exe"))
            candidates.extend(sorted(matches, key=os.path.getmtime, reverse=True))
        candidates.extend([str(Path.home() / ".local/bin/codex"),
                           "/opt/homebrew/bin/codex"])
    elif canonical_agent(agent) == "agy":
        if local:
            candidates.append(str(Path(local) / "agy/bin/agy.exe"))
        candidates.append(str(Path.home() / ".local/bin/agy"))
    home = Path(env.get("USERPROFILE") or env.get("HOME") or str(Path.home()))
    if preset["detect"].get("local"):
        candidates.append(str(home / ".local/bin" / binary))
    appdata = env.get("APPDATA")
    if appdata:
        candidates.append(str(Path(appdata) / "npm" / f"{binary}.cmd"))
    if preset["detect"].get("npm"):
        prefixes = [home / ".npm-global", home / ".npm", home / ".local", Path("/usr/local"), Path("/opt/homebrew")]
        if env.get("NPM_CONFIG_PREFIX") or env.get("npm_config_prefix"):
            prefixes.insert(0, Path(env.get("NPM_CONFIG_PREFIX") or env["npm_config_prefix"]))
        for prefix in prefixes:
            candidates.extend(str(prefix / folder / (binary + ext))
                              for folder in ("bin", "") for ext in ("", ".cmd", ".exe"))
        candidates.extend(glob.glob(str(home / ".nvm/versions/node/*/bin" / binary)))
    candidates = [candidate for candidate in candidates if candidate == override or Path(candidate).is_file()]
    errors = []
    for candidate in dict.fromkeys(candidates):
        path = Path(candidate)
        if not path.is_file():
            if override:
                errors.append(f"未找到：{candidate}")
            continue
        try:
            version = subprocess.run([str(path), "--version"], capture_output=True,
                                     text=True, encoding="utf-8", errors="replace",
                                     timeout=10, env=env, check=False,
                                     **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
            if version.returncode:
                errors.append(f"{candidate} 版本检查失败：{(version.stderr or version.stdout).strip()[:300]}")
                continue
            result.update(found=True, path=str(path.absolute()),
                          version=(version.stdout or version.stderr).strip()[:300])
            return result
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"{candidate} 无法使用：{exc}")
    result["error"] = "；".join(errors) or "尚未安装，请先安装并登录此助手，再重新检测。"
    return result

def detect_agents(environ=None):
    return [detect_agent(name, environ) for name in AGENT_PRESETS]
