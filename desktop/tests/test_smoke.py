#!/usr/bin/env python3
"""Shared legacy smoke entry point plus v1.3 preset and custom-agent checks."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

desktop = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(desktop))
sys.path.insert(0, str(desktop.parent))
from app import Backend, read_json
from detect import detect_agent, detect_agents
import driverseat


def verify_v13():
    with tempfile.TemporaryDirectory(prefix='driverseat-v13-') as folder:
        root = Path(folder)
        capture = root / 'capture.jsonl'
        env = {'PATH': os.environ.get('PATH', ''), 'STUB_CAPTURE': str(capture),
               'CODEX_HOME': str(root / 'fake-codex')}
        for key in driverseat.AGENT_PRESETS:
            env[f'DRIVERSEAT_{key.upper()}_BIN'] = sys.executable
        real_run = subprocess.run
        current = ['codex']

        def run_stub(command, **kwargs):
            assert command[0] == sys.executable
            return real_run([sys.executable, str(desktop / 'tests/stub_preset.py'),
                             current[0], *command[1:]], **kwargs)

        def records():
            return [json.loads(line) for line in capture.read_text(encoding='utf-8').splitlines()]

        with patch.dict(os.environ, env, clear=True):
            for key, preset in driverseat.AGENT_PRESETS.items():
                current[0] = key
                for selected in (False, True):
                    options = {'model': 'vendor/model with spaces' if selected else '',
                               'effort': preset['efforts'][-1] if selected and preset['efforts'] else ''}
                    os.environ['DRIVERSEAT_SEAT_OPTIONS'] = json.dumps({'driver': options})
                    table = root / f'{key}-{selected}'
                    table.mkdir()
                    driverseat.initialize_table(table)
                    (table / 'attachments').mkdir()
                    (table / 'attachments/photo.png').write_bytes(b'stub image')
                    task = '测试 argv & | < > % " {prompt}，保留原文\n下一行'
                    with patch('driverseat.subprocess.run', side_effect=run_stub), redirect_stdout(io.StringIO()):
                        assert driverseat.call_worker(table, key, task) == 0
                    record = records()[-1]
                    argv = record['argv']
                    assert task in record['prompt'] and record['cwd'] == str(table)
                    assert bool(record['stdin']) == (preset['input'] == 'stdin')
                    assert ('vendor/model with spaces' in argv) == selected
                    assert (('--model' in argv) or ('-m' in argv)) == selected
                    if preset['efforts']:
                        if key == 'codex':
                            assert any(a.startswith('model_reasoning_effort=') for a in argv) == selected
                            assert (f'model_reasoning_effort="{preset["efforts"][-1]}"' in argv) == selected
                        else:
                            assert ('--effort' in argv) == selected
                            if selected:
                                assert argv[argv.index('--effort') + 1] == preset['efforts'][-1]
                    else:
                        assert '--effort' not in argv
                    if key == 'codex':
                        assert argv[argv.index('-i') + 1] == 'attachments/photo.png'
                    elif key == 'copilot':
                        assert argv[argv.index('--attachment') + 1] == 'attachments/photo.png'
                        assert '-s' in argv and '--allow-all-tools' in argv
                    elif key == 'claude':
                        assert '--dangerously-skip-permissions' in argv
                    elif key == 'cursor':
                        assert '--force' in argv and '--trust' in argv
                    else:
                        assert '-i' not in argv and '--attachment' not in argv
                for effort in preset['efforts']:
                    os.environ['DRIVERSEAT_SEAT_OPTIONS'] = json.dumps({'driver': {'effort': effort}})
                    assert effort in ' '.join(driverseat.adapter_command(key, 'short'))
                os.environ['DRIVERSEAT_SEAT_OPTIONS'] = json.dumps({'driver': {'effort': 'unsupported'}})
                try:
                    driverseat.adapter_command(key, 'short')
                    raise AssertionError('Unsupported effort accepted')
                except ValueError:
                    pass
                os.environ.pop('DRIVERSEAT_SEAT_OPTIONS')
                if preset['input'] == 'stdin':
                    assert 'x' * 30001 not in driverseat.adapter_command(key, 'x' * 30001)
                else:
                    try:
                        driverseat.adapter_command(key, 'x' * 30001)
                        raise AssertionError('Missing argv guard')
                    except ValueError:
                        pass
                override = f'DRIVERSEAT_{key.upper()}_CMD'
                os.environ[override] = json.dumps(['custom-command', '{prompt}'])
                assert driverseat.adapter_command(key, 'exact', ['image.png']) == ['custom-command', 'exact']
                del os.environ[override]

            assert driverseat.adapter_command('antigravity', 'alias') == driverseat.adapter_command('agy', 'alias')
            found = detect_agents(os.environ)
            assert all(a['found'] and a['path'] == str(Path(sys.executable).absolute()) for a in found)
            assert all(a['efforts'] == driverseat.AGENT_PRESETS[a['agent']]['efforts'] for a in found)
            # Discovery uses the registry binary name and npm/native fallbacks.
            for key, preset in driverseat.AGENT_PRESETS.items():
                fake = root / 'npm/bin' / preset['detect']['binary']
                fake.parent.mkdir(parents=True, exist_ok=True)
                fake.write_text('fake executable', encoding='utf-8')
                with patch('detect.shutil.which', return_value=None), patch('detect.Path.is_file', lambda path: path == fake), patch('detect.subprocess.run', return_value=subprocess.CompletedProcess([], 0, 'stub 1.3', '')):
                    detected = detect_agent(key, {'PATH': '', 'HOME': str(root / 'empty-home'),
                                                  'NPM_CONFIG_PREFIX': str(root / 'npm')})
                    assert detected['found'] and detected['path'] == str(fake)

            # Same preset in both seats must retain different model/effort values.
            current[0] = 'codex'
            os.environ['DRIVERSEAT_SEAT_OPTIONS'] = json.dumps({
                'driver': {'model': 'driver-model', 'effort': 'high'},
                'worker': {'model': 'worker-model', 'effort': 'low'}})
            before = len(records())
            with patch('driverseat.subprocess.run', side_effect=run_stub), redirect_stdout(io.StringIO()):
                assert driverseat.run_table(root / 'two-seats', 'codex', 'codex', '两座位配置', 2, 10) == 0
            calls = records()[before:]
            assert len(calls) == 3
            assert [r['argv'][r['argv'].index('-m') + 1] for r in calls] == ['driver-model', 'worker-model', 'driver-model']
            assert 'DRIVERSEAT_ACTIVE_SEAT' not in os.environ

        # Backend -> child engine -> stub subprocess, with selected seat metadata.
        launcher = root / 'stub_engine.py'
        launcher.write_text(
            "import sys, subprocess\n"
            f"sys.path.insert(0, {str(desktop.parent)!r})\n"
            "import driverseat\n"
            "real_run = subprocess.run\n"
            "def run_stub(command, **kwargs):\n"
            f"    return real_run([sys.executable, {str(desktop / 'tests/stub_preset.py')!r}, 'codex', *command[1:]], **kwargs)\n"
            "driverseat.subprocess.run = run_stub\n"
            "raise SystemExit(driverseat.main())\n", encoding='utf-8')
        configured = Backend(root=root / 'configured', settings_path=root / 'configured-settings.json', environ=env)
        choices = {'driver': {'model': 'primary/model', 'effort': 'high'},
                   'worker': {'model': 'secondary/model', 'effort': 'low'}}
        before = len(records())
        with patch.object(configured, '_command', side_effect=lambda *args: [sys.executable, str(launcher), *map(str, args)]):
            result = configured.start('codex', 'codex', '从桌面传模型', 2, 'manual', seat_options=choices)
            assert result['ok'], result
            deadline = time.monotonic() + 20
            while configured._process is not None and time.monotonic() < deadline:
                time.sleep(.05)
            assert configured._process is None
        meta = read_json(configured.root / result['table'] / 'desktop.json', {})
        assert meta['returncode'] == 0, meta
        snapshot = configured.snapshot(result['table'])
        for seat in choices:
            assert snapshot['seat_options'][seat]['model'] == choices[seat]['model']
            assert snapshot['seat_options'][seat]['effort'] == choices[seat]['effort']
        calls = records()[before:]
        assert [r['argv'][r['argv'].index('-m') + 1] for r in calls] == ['primary/model', 'secondary/model', 'primary/model']

        backend = Backend(root=root / 'tables', settings_path=root / 'settings.json', environ=env)
        assert not backend.save_custom_agent('Empty', '')['ok']
        assert not backend.save_custom_agent('Missing placeholder', 'binary')['ok']
        template = json.dumps([sys.executable, str(desktop / 'tests/stub_driver.py'), '{prompt}'])
        custom = backend.save_custom_agent('自定义 <测试>', template)
        assert custom['ok'], custom
        key = custom['agent']['agent']
        reloaded = Backend(root=backend.root, settings_path=backend.settings_path, environ=env)
        assert reloaded.custom_agents()['agents'] == backend.custom_agents()['agents']
        with patch('app.detect_agents', return_value=[]):
            found = backend.detect()['agents']
            assert len(found) == 1 and found[0]['custom'] and found[0]['found']
            result = backend.start(key, key, '自定义上座', 1, 'manual')
            assert result['ok'], result
        deadline = time.monotonic() + 20
        while backend._process is not None and time.monotonic() < deadline:
            time.sleep(.05)
        assert backend._process is None
        table = backend.root / result['table']
        meta = read_json(table / 'desktop.json', {})
        assert meta['returncode'] == 0, meta
        assert meta['seat_options']['driver']['name'] == '自定义 <测试>'
        assert backend.snapshot(table.name)['seat_options'] == meta['seat_options']
        assert backend.delete_custom_agent(key)['ok']
        assert not backend.custom_agents()['agents']
        assert backend._env(meta)[f'DRIVERSEAT_{key.upper()}_CMD'] == template
        assert backend.snapshot(table.name)['seat_options']['worker']['agent'] == key
        assert not backend.delete_custom_agent(key)['ok']
        # Reject bad choices before creating a table.
        with patch('app.detect_agents', return_value=[{'agent': 'cursor', 'found': True, 'path': sys.executable, 'model': True, 'efforts': []}]):
            assert not backend.start('cursor', 'cursor', 'invalid', seat_options={'driver': {'effort': 'high'}})['ok']
        assert len(list(backend.root.iterdir())) == 1
    print('V1.3 CHECKS OK: seven presets, flags/defaults, all effort levels, stdin/argv, images, overrides, aliases, detection metadata/npm, per-seat routing, custom CRUD/persistence/launch/history')


def verify_v14():
    import ast
    from app import failure_attribution, read_text, write_json
    from detect import launch_account_login

    # Inspect actual call syntax, including Path methods and fdopen; binary I/O is exempt.
    for source in (desktop.parent / 'driverseat.py', desktop / 'app.py'):
        tree = ast.parse(source.read_text(encoding='utf-8'))
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            func = call.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, 'id', '')
            if (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
                    and func.value.id == 'subprocess' and name in ('run', 'Popen')):
                keywords = {k.arg: k.value for k in call.keywords}
                if 'capture_output' in keywords or 'stdout' in keywords:
                    assert keywords['encoding'].value == 'utf-8', (source, call.lineno)
                    assert keywords['errors'].value == 'replace', (source, call.lineno)
            if name not in ('open', 'fdopen', 'read_text', 'write_text'):
                continue
            if name == 'read_text' and isinstance(func, ast.Name):
                continue  # app's UTF-8 reader, audited separately above
            if name == 'open' and isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == 'os':
                continue  # descriptor-only os.open
            keywords = {k.arg: k.value for k in call.keywords}
            mode = keywords.get('mode')
            if mode is None and name in ('open', 'fdopen'):
                index = 0 if isinstance(func, ast.Attribute) and name == 'open' else 1
                mode = call.args[index] if len(call.args) > index else ast.Constant('r')
            if isinstance(mode, ast.Constant) and isinstance(mode.value, str) and 'b' in mode.value:
                continue
            assert isinstance(keywords.get('encoding'), ast.Constant), (source, call.lineno)
            assert keywords['encoding'].value == 'utf-8', (source, call.lineno)

    for sample in ('server gave HTTP response to HTTPS client', 'loadCodeAssist', 'Eligibility check failed'):
        missing = failure_attribution(sample)
        assert missing == {'summary': '助手连不上网：多半是没填代理。在设置里填上代理地址（如 http://127.0.0.1:2080）再重试。', 'proxy_required': True}
        assert failure_attribution(sample, 'http://127.0.0.1:2080') == {
            'summary': '代理似乎不通：检查代理软件是否开着、地址端口是否对。', 'proxy_required': False}
    assert not failure_attribution('quota exceeded')['proxy_required']

    with tempfile.TemporaryDirectory(prefix='driverseat-v14-') as folder:
        root = Path(folder)
        env = {'PATH': os.environ.get('PATH', ''), 'STUB_CAPTURE': str(root / 'capture.jsonl'),
               'DRIVERSEAT_CODEX_BIN': sys.executable, 'DRIVERSEAT_AGY_BIN': sys.executable,
               'DRIVERSEAT_CLAUDE_BIN': sys.executable}
        backend = Backend(root=root / 'tables', settings_path=root / 'settings.json', environ=env)
        assert backend._env()['PYTHONUTF8'] == '1'
        assert backend._env()['PYTHONIOENCODING'] == 'utf-8'
        assert 'CODEX_HOME' not in backend._env({'seat_options': {'driver': {'agent': 'codex', 'account': ''}}})
        chinese = '中文逐字往返：驾驶位、执行方，额度与代理。\n第二行：你好世界 🐈\n'
        target = root / '中文.md'
        script = ('import sys; from pathlib import Path; import driverseat; '
                  'driverseat.atomic_write(Path(sys.argv[1]), sys.argv[2])')
        subprocess.run([sys.executable, '-c', script, str(target), chinese], check=True,
                       cwd=desktop.parent, env={**os.environ, 'PYTHONUTF8': '0', 'PYTHONIOENCODING': 'utf-8'})
        assert read_text(target) == chinese
        assert target.read_bytes() == chinese.encode('utf-8')

        for name in ('../escape', '', 'CON', 'a/b', ' leading', 'a.'):
            assert not backend.add_account('codex', name)['ok']
        with patch('app.launch_account_login') as login:
            for name in ('账号甲', '账号乙'):
                assert backend.add_account('codex', name)['ok']
                assert login.call_args.args[1]['CODEX_HOME'] == str(root / 'agent-homes/codex' / name)
                assert login.call_args.args[1]['PYTHONUTF8'] == '1'
            assert not backend.add_account('codex', '账号甲')['ok']
        assert backend.accounts()['accounts'] == [{'agent': 'codex', 'name': n} for n in ('账号甲', '账号乙')]
        reloaded = Backend(root=backend.root, settings_path=backend.settings_path, environ=env)
        assert reloaded.accounts() == backend.accounts()
        with patch('app.launch_account_login', side_effect=OSError('terminal unavailable')):
            assert not backend.add_account('codex', '失败账号')['ok']
        assert not (root / 'agent-homes/codex/失败账号').exists()
        assert all(a['name'] != '失败账号' for a in backend.accounts()['accounts'])
        with patch('app.launch_account_login') as login:
            assert backend.add_account('claude', '账号甲')['ok']
            command, login_env = login.call_args.args
            assert command == [sys.executable]
            assert login_env['CLAUDE_CONFIG_DIR'] == str(root / 'agent-homes/claude/账号甲')
            assert 'CODEX_HOME' not in login_env
        stored = read_json(backend.accounts_path, [])
        assert stored == backend.accounts()['accounts']
        assert all(set(a) == {'agent', 'name'} for a in stored)
        assert not backend.add_account('agy', '不支持')['ok']
        assert not backend.add_account('codex', '账号甲'.upper())['ok']
        assert not backend.delete_account('claude', '账号甲', {'worker': {'agent': 'claude', 'account': '账号甲'}}, True)['ok']
        assert not backend.start('agy', 'codex', 'unsupported', seat_options={'driver': {'account': '账号甲'}})['ok']
        assert not backend.start('codex', 'claude', 'invalid', seat_options={'worker': {'account': []}})['ok']
        # Registry truth: only the two specified assistants are enabled.
        for key, preset in driverseat.AGENT_PRESETS.items():
            expected = {'codex': ('CODEX_HOME', ['codex', 'login']),
                        'claude': ('CLAUDE_CONFIG_DIR', ['claude'])}.get(key)
            assert preset['account_switch'] == ({'mode': 'env', 'var': expected[0], 'login_cmd': expected[1]} if expected else {'mode': 'none'})
            assert detect_agent(key, env)['account_switch'] == preset['account_switch']
        selections = {'driver': {'agent': 'codex', 'account': '账号甲'}}
        assert not backend.delete_account('codex', '账号甲', selections, True)['ok']
        assert not backend.delete_account('codex', '账号乙')['ok']
        assert not backend.start('codex', 'codex', 'missing', seat_options={'driver': {'account': '不存在'}})['ok']

        # Validate console launch without opening a real login or accessing credentials.
        with patch('detect.os.name', 'nt'), patch('detect.subprocess.CREATE_NEW_CONSOLE', 16, create=True), patch('detect.subprocess.Popen') as popen:
            launch_account_login(['codex.exe', 'login'], {'CODEX_HOME': 'selected-home'})
            assert popen.call_args.args[0][-2:] == ['codex.exe', 'login']
            assert popen.call_args.kwargs['creationflags'] == 16
            assert popen.call_args.kwargs['env']['CODEX_HOME'] == 'selected-home'
        with patch('detect.os.name', 'posix'), patch('detect.sys.platform', 'linux'), patch('detect.shutil.which', return_value='/usr/bin/xterm'), patch('detect.subprocess.Popen') as popen:
            launch_account_login(['/usr/bin/codex', 'login'], {'CODEX_HOME': 'selected-home'})
            assert popen.call_args.args[0][-2:] == ['/usr/bin/codex', 'login']

        with patch('detect.os.name', 'nt'), patch('detect.subprocess.CREATE_NEW_CONSOLE', 16, create=True), patch('detect.subprocess.Popen') as popen:
            launch_account_login(['claude.exe'], {'CLAUDE_CONFIG_DIR': 'claude-home'})
            assert popen.call_args.args[0] == ['cmd.exe', '/k', 'claude.exe']
            assert popen.call_args.kwargs['env']['CLAUDE_CONFIG_DIR'] == 'claude-home'
        with patch('detect.os.name', 'posix'), patch('detect.sys.platform', 'darwin'), patch('detect.subprocess.Popen') as popen:
            launch_account_login(['/path with spaces/claude'], {'CLAUDE_CONFIG_DIR': '账号 home'})
            script = popen.call_args.args[0][-1]
            assert 'CLAUDE_CONFIG_DIR=' in script and '账号 home' in script

        launcher = root / 'stub_engine.py'
        launcher.write_text(
            'import sys, subprocess\n'
            f'sys.path.insert(0, {str(desktop.parent)!r})\n'
            'import driverseat\n'
            'real_run = subprocess.run\n'
            'def run_stub(command, **kwargs):\n'
            f'    return real_run([sys.executable, {str(desktop / "tests/stub_preset.py")!r}, ("claude" if "--dangerously-skip-permissions" in command else "codex"), *command[1:]], **kwargs)\n'
            'driverseat.subprocess.run = run_stub\n'
            'raise SystemExit(driverseat.main())\n', encoding='utf-8')
        capture = root / 'capture.jsonl'
        def records():
            return [json.loads(line) for line in capture.read_text(encoding='utf-8').splitlines()] if capture.exists() else []
        def start_and_wait(choices, driver='codex', worker='codex'):
            before = len(records())
            with patch.object(backend, '_command', side_effect=lambda *args: [sys.executable, str(launcher), *map(str, args)]):
                result = backend.start(driver, worker, chinese, 2, 'manual', seat_options=choices)
                assert result['ok'], result
                # Active seat guard works even when the caller omits UI selections.
                for seat, key in (('driver', driver), ('worker', worker)):
                    used = choices.get(seat, {}).get('account')
                    if used:
                        assert not backend.delete_account(key, used, {}, True)['ok']
                deadline = time.monotonic() + 20
                while backend._process is not None and time.monotonic() < deadline:
                    time.sleep(.05)
                assert backend._process is None
            table = backend.root / result['table']
            meta = read_json(table / 'desktop.json', {})
            assert meta['returncode'] == 0, meta
            assert backend.snapshot(table.name)['topic'] == chinese.strip()
            assert str(backend.agent_homes) not in json.dumps(meta, ensure_ascii=False)
            return table, records()[before:]

        table, calls = start_and_wait({'driver': {'account': '账号甲'}, 'worker': {'account': '账号乙'}})
        assert [c['codex_home'] for c in calls] == [str(backend.agent_homes / 'codex' / n) for n in ('账号甲', '账号乙', '账号甲')]
        assert all(c['pythonutf8'] == '1' and c['pythonioencoding'] == 'utf-8' for c in calls)
        assert backend.snapshot(table.name)['seat_options']['worker']['account'] == '账号乙'
        assert next(t for t in backend.history()['tables'] if t['name'] == table.name)['seat_options']['driver']['account'] == '账号甲'
        _, calls = start_and_wait({'worker': {'account': '账号乙'}})
        assert calls[1]['codex_home'] == str(backend.agent_homes / 'codex' / '账号乙')
        assert all('driverseat-codex-' in calls[i]['codex_home'] for i in (0, 2))
        _, calls = start_and_wait({})
        assert all('driverseat-codex-' in c['codex_home'] for c in calls)
        # Both enabled presets share the same mechanism; no cross-seat leakage.
        table, calls = start_and_wait({'driver': {'account': '账号甲'}, 'worker': {'account': '账号甲'}}, worker='claude')
        assert [c['preset'] for c in calls] == ['codex', 'claude', 'codex']
        assert calls[1]['claude_home'] == str(backend.agent_homes / 'claude/账号甲')
        assert calls[1]['codex_home'] is None
        assert calls[0]['claude_home'] is None and calls[2]['claude_home'] is None
        assert backend.snapshot(table.name)['seat_options']['worker']['account'] == '账号甲'
        _, calls = start_and_wait({'worker': {'account': '账号甲'}}, 'claude', 'claude')
        assert [c['claude_home'] for c in calls] == [None, str(backend.agent_homes / 'claude/账号甲'), None]
        _, calls = start_and_wait({}, 'claude', 'claude')
        assert all(c['claude_home'] is None and c['codex_home'] is None for c in calls)
        # Historical action extraction uses that discussion's driver account.
        for key in ('claude', 'codex'):
            action_table, _ = start_and_wait({'driver': {'account': '账号甲'}}, key, key)
            with patch.object(backend, '_command', side_effect=lambda *args: [sys.executable, str(launcher), *map(str, args)]):
                actions = backend.split_actions(action_table.name)
            assert actions['ok'], actions
            assert actions['actions'][0]['text'] == '核对中文账号的行动项'
            account_var = 'claude_home' if key == 'claude' else 'codex_home'
            assert records()[-1][account_var] == str(backend.agent_homes / key / '账号甲')
        assert backend.delete_account('claude', '账号甲', {}, True)['ok']
        table, _ = start_and_wait({'driver': {'account': '账号甲'}, 'worker': {'account': '账号乙'}})
        # Defaults still reuse the inherited system login; other assistants retain their environment.
        mixed = backend._env({'seat_options': selections})
        with patch.dict(os.environ, mixed, clear=True), patch('driverseat.subprocess.run', return_value=subprocess.CompletedProcess([], 0, 'ok', '')) as run:
            assert driverseat.invoke_agent(table, 'agy', 'test')[0] == 0
            assert 'CODEX_HOME' not in run.call_args.kwargs['env']
        inherited = Backend(settings_path=root / 'settings.json', environ={**env, 'CODEX_HOME': 'system-home'})
        default_env = inherited._env({'seat_options': selections})
        with patch.dict(os.environ, {**default_env, 'DRIVERSEAT_ACTIVE_SEAT': 'worker'}, clear=True):
            codex_env, runtime = driverseat.codex_environment(table)
            assert runtime is not None and codex_env['CODEX_HOME'] == str(runtime)
            import shutil
            shutil.rmtree(runtime)

        system_codex = root / 'system-codex'
        system_codex.mkdir()
        (system_codex / 'auth.json').write_text('中文默认登录', encoding='utf-8')
        inherited_env = {**env, 'CODEX_HOME': str(system_codex), 'CLAUDE_CONFIG_DIR': 'system-claude'}
        inherited = Backend(settings_path=root / 'settings.json', environ=inherited_env)
        default_env = inherited._env({'seat_options': {}})
        assert default_env['CODEX_HOME'] == str(system_codex)
        assert default_env['CLAUDE_CONFIG_DIR'] == 'system-claude'
        with patch.dict(os.environ, default_env, clear=True):
            assert driverseat.account_environment('claude')['CLAUDE_CONFIG_DIR'] == 'system-claude'
            codex_env, runtime = driverseat.codex_environment(table)
            try:
                assert (runtime / 'auth.json').read_text(encoding='utf-8') == '中文默认登录'
            finally:
                shutil.rmtree(runtime)

        # Classification also reads log-only signatures, not just captured stderr.
        meta = read_json(table / 'desktop.json', {})
        meta.update(returncode=1, output='engine failed')
        write_json(table / 'desktop.json', meta)
        driverseat.append_log(table, '系统', 'Eligibility check failed')
        assert backend.snapshot(table.name)['proxy_required']
        assert backend.snapshot(table.name)['diagnostics'].splitlines()[0].startswith('助手连不上网：')
        backend.proxy = 'http://127.0.0.1:2080'
        assert backend.snapshot(table.name)['error'].startswith('代理似乎不通：')
        assert not backend.snapshot(table.name)['proxy_required']
        assert backend.delete_account('codex', '账号甲', {}, True)['ok']
        assert backend.delete_account('codex', '账号乙', {}, True)['ok']
        assert backend.accounts()['accounts'] == []
        assert not backend.delete_account('codex', '账号甲', {}, True)['ok']
        # Historical account names survive removal; launching with removed accounts fails.
        assert backend.snapshot(table.name)['seat_options']['driver']['account'] == '账号甲'
        assert not backend.start('codex', 'codex', 'removed', seat_options=selections)['ok']
    print('V1.4 CHECKS OK: UTF-8 source audit/Chinese round-trip, proxy mapping/logs, generalized account CRUD/login consoles, Codex/Claude per-seat/default env routing, metadata/history, deletion guards')


def verify_v15():
    real_run = subprocess.run
    with tempfile.TemporaryDirectory(prefix='driverseat-v15-') as folder:
        env = {'PATH': '', 'HTTPS_PROXY': 'http://127.0.0.1:2080'}
        fixture = str(desktop / 'tests/stub_models.py')
        for agent in ('codex', 'agy', 'antigravity', 'opencode'):
            key = driverseat.canonical_agent(agent)
            env[f'DRIVERSEAT_{key.upper()}_BIN'] = sys.executable
            def run_cli(command, **kwargs):
                assert kwargs['env']['HTTPS_PROXY'] == env['HTTPS_PROXY']
                assert kwargs['encoding'] == 'utf-8'
                if command[1:] != ['--version']:
                    assert kwargs['timeout'] == 15
                return real_run([sys.executable, fixture, key, *command[1:]], **kwargs)
            with patch('detect.subprocess.run', side_effect=run_cli):
                found = detect_agent(agent, env)
            assert found['found'] and found['version'] == 'stub-models 1.5'
            assert found['models_source'] == 'live' and len(found['models']) == 2
            if key == 'codex':
                assert found['models'][0] == {'value': 'gpt-test', 'label': 'GPT Test', 'efforts': ['low', 'high']}
                assert found['models'][1]['efforts'] == ['medium']
            elif key == 'agy':
                assert found['models'][0] == {'value': 'gemini-test-high', 'label': 'Gemini Test (High)'}
            else:
                assert found['models'] == [{'value': 'provider/one', 'label': 'provider/one'}, {'value': 'provider/two', 'label': 'provider/two'}]
            def fail_cli(command, **kwargs):
                return real_run([sys.executable, fixture, 'failure', *command[1:]], **kwargs)
            with patch('detect.subprocess.run', side_effect=fail_cli):
                failed = detect_agent(agent, env)
            assert failed['found'] and failed['version'] == 'stub-models 1.5'
            assert failed['models_source'] == 'none' and failed['models'] == [] and failed['models_error']
            def timeout_cli(command, **kwargs):
                if command[1:] == ['--version']:
                    return subprocess.CompletedProcess(command, 0, 'version ok', '')
                raise subprocess.TimeoutExpired(command, 15)
            with patch('detect.subprocess.run', side_effect=timeout_cli):
                failed = detect_agent(agent, env)
            assert failed['found'] and failed['version'] == 'version ok' and failed['models_source'] == 'none'
        from detect import model_catalog
        for key in ('cursor', 'copilot', 'gemini', 'custom_test'):
            if key == 'custom_test':
                continue
            assert model_catalog(key, sys.executable, env) == {'models': [], 'models_source': 'none'}
        assert model_catalog('claude', sys.executable, env) == {'models_source': 'builtin', 'models': [{'value': v, 'label': v} for v in ('sonnet', 'opus', 'haiku')]}
        for output in ('invalid JSON', '{"models": []}', '{"models": [null]}'):
            with patch('detect.subprocess.run', return_value=subprocess.CompletedProcess([], 0, output, '')):
                assert model_catalog('codex', sys.executable, env)['models_source'] == 'none'
        with patch('detect.subprocess.run', return_value=subprocess.CompletedProcess([], 1, '', 'x' * 500)):
            assert len(model_catalog('codex', sys.executable, env)['models_error']) == 200
        for key, output in (('codex', json.dumps({'models': [{'slug': str(n)} for n in range(205)]})), ('agy', '\n'.join(f'{n}\tLabel {n}' for n in range(205))), ('opencode', '\n'.join(f'p/{n}' for n in range(205)))):
            with patch('detect.subprocess.run', return_value=subprocess.CompletedProcess([], 0, output, '')):
                assert len(model_catalog(key, sys.executable, env)['models']) == 200
        backend = Backend(root=Path(folder) / 'tables', environ=env, settings_path=Path(folder) / 'settings.json')
        payload = [found]
        with patch('app.detect_agents', return_value=payload):
            assert backend.detect()['agents'] == payload
        with patch('detect.os.name', 'nt'), patch('detect.subprocess.CREATE_NO_WINDOW', 0x08000000, create=True), patch('detect.subprocess.run', return_value=subprocess.CompletedProcess([], 0, 'provider/one', '')) as command:
            assert model_catalog('opencode', sys.executable, env)['models_source'] == 'live'
            assert command.call_args.kwargs['creationflags'] == 0x08000000
            assert command.call_args.kwargs['timeout'] == 15
        custom_env = {'DRIVERSEAT_CODEX_CMD': json.dumps(['stub', '{prompt}'])}
        result = detect_agent('codex', custom_env)
        assert result['found'] and result['models'] == [] and result['models_source'] == 'none'
    print('V1.5 CHECKS OK: three real CLI catalog fixtures, alias, failure/timeout isolation, UTF-8/proxy, builtin/none, malformed/empty output, 200 limit, error truncation, app passthrough, CMD override')


if __name__ == '__main__':
    runpy.run_path(str(desktop / 'test_smoke.py'), run_name='__main__')
    verify_v13()
    verify_v14()
    verify_v15()
