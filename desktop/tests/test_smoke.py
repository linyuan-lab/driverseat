#!/usr/bin/env python3
"""Self-contained offline smoke checks for DriverSeat (presets, accounts, models, premise block)."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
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



STUB_PRESET_PY = '#!/usr/bin/env python3\n"""Portable fake for every v1.3 preset; records the actual argv/stdin contract."""\nimport json\nimport os\nfrom pathlib import Path\nimport sys\n\npreset, *argv = sys.argv[1:]\nif argv == [\'--version\']:\n    print(\'stub-\' + preset + \' 1.3\')\n    raise SystemExit(0)\nstdin = sys.stdin.read()\nif preset in (\'codex\', \'claude\'):\n    assert stdin and not any(\'任务正文：\' in a or \'DriverSeat 讨论协议\' in a for a in argv)\n    prompt = stdin\nelif preset == \'opencode\':\n    assert argv[0] == \'run\'\n    prompt = argv[1]\n    assert not stdin\nelse:\n    flag = \'-p\' if \'-p\' in argv else \'--print\'\n    prompt = argv[argv.index(flag) + 1]\n    assert not stdin\nwith Path(os.environ[\'STUB_CAPTURE\']).open(\'a\', encoding=\'utf-8\') as stream:\n    stream.write(json.dumps({\'preset\': preset, \'argv\': argv, \'stdin\': stdin,\n                             \'prompt\': prompt, \'cwd\': os.getcwd(),\n                             \'codex_home\': os.environ.get(\'CODEX_HOME\'),\n                             \'claude_home\': os.environ.get(\'CLAUDE_CONFIG_DIR\'),\n                             \'pythonutf8\': os.environ.get(\'PYTHONUTF8\'),\n                             \'pythonioencoding\': os.environ.get(\'PYTHONIOENCODING\')}, ensure_ascii=False) + \'\\n\')\nprint(\'[[SUMMARY]]假助手确认收到。[[/SUMMARY]]\')\nprint(\'[[BRIEF]]按输入讨论。[[/BRIEF]]\')\nprint(\'[[STATE]]已定：\\n- 已验证\\n未定：无[[/STATE]]\')\nif \'已到驾驶位轮次上限\' in prompt:\n    print(\'[[CONCLUDE]]\\n[[CONCLUSION]]假助手讨论完成。[[/CONCLUSION]]\')\n\nif \'只把背景资料中的讨论结论拆成行动项\' in prompt:\n    print(\'- [ ] 核对中文账号的行动项\')\n'
STUB_DRIVER_PY = '#!/usr/bin/env python3\n"""Deterministic protocol-compliant driver; never contacts a service."""\nimport sys\n\nif \'--version\' in sys.argv:\n    print(\'DriverSeat stub driver 1.0\')\n    raise SystemExit(0)\nprompt = sys.argv[-1]\nopening = \'人的题目：\' in prompt\nfinal = \'已到驾驶位轮次上限\' in prompt\nprint(\'[[SUMMARY]]同意以可复现测试验证方案；反对凭感觉验收；提出先跑通再收敛。[[/SUMMARY]]\')\nprint(\'测试驾驶员（驾驶位）：已读给定状态，擅长梳理需求；本次仅输出文字，不使用工具。\')\nif opening:\n    print(\'[[BRIEF]]用一场无网络讨论验证桌面后端和结论产物。[[/BRIEF]]\')\nprint(\'我们使用确定性的本地样例，确认每棒摘要保留且原文完整。\')\nif final or not opening:\n    print(\'[[CONCLUDE]]\\n[[CONCLUSION]]\\n# 冒烟讨论结论\\n\\n- 已定：保留原文，同时提供简短摘要。\\n- 已定：使用本地测试验证全链路。\\n- 未解：真实桌面显示需人工验收。\\n[[/CONCLUSION]]\')\n    print(\'[[STATE]]\\n已定：\\n- 摘要与原文并存\\n- 本地全链路验证\\n未定：无\\n下一步：人工检查窗口\\n[[/STATE]]\')\nelse:\n    print(\'[[STATE]]\\n已定：\\n- 使用本地样例\\n未定：\\n- 执行方是否同意\\n下一步：请执行方核对方案\\n[[/STATE]]\')\n'
STUB_MODELS_PY = '"""Three catalog CLI fixtures, routed by the test\'s subprocess adapter."""\nimport json\nimport sys\n\nagent, *args = sys.argv[1:]\nif args == [\'--version\']:\n    print(\'stub-models 1.5\')\nelif agent == \'codex\' and args == [\'debug\', \'models\']:\n    print(json.dumps({\'models\': [\n        {\'slug\': \'gpt-test\', \'display_name\': \'GPT Test\', \'supported_reasoning_levels\': [{\'effort\': \'low\'}, {\'effort\': \'high\'}]},\n        {\'slug\': \'gpt-small\', \'display_name\': \'GPT Small\', \'supported_reasoning_levels\': [{\'effort\': \'medium\'}]}]}))\nelif agent == \'agy\' and args == [\'models\']:\n    print(\'Fetching available models...\\ngemini-test-high\\tGemini Test (High)\\ngemini-test-low\\tGemini Test (Low)\')\nelif agent == \'opencode\' and args == [\'models\']:\n    print(\'provider/one\\nprovider/two\')\nelse:\n    print(\'catalog unavailable\', file=sys.stderr)\n    sys.exit(1)\n'
STUB_PREMISE_PY = '#!/usr/bin/env python3\n"""Deterministic v1.6 premise-block test stub; records every prompt and evolves premise blocks."""\nimport json\nimport os\nfrom pathlib import Path\nimport sys\n\nif \'--version\' in sys.argv:\n    print(\'DriverSeat v1.6 premise stub\')\n    raise SystemExit(0)\n\nagent_tag = sys.argv[1]\nprompt = sys.argv[-1]\ncapture = os.environ.get(\'PREMISE_CAPTURE\')\nif capture:\n    with Path(capture).open(\'a\', encoding=\'utf-8\') as stream:\n        stream.write(json.dumps({\'agent\': agent_tag, \'prompt\': prompt, \'cwd\': os.getcwd()}, ensure_ascii=False) + \'\\n\')\n\nif \'任务正文：\' in prompt:\n    print(\'[[SUMMARY]]已按前提块执行单轮核查并更新待核项。[[/SUMMARY]]\')\n    print(f\'{agent_tag}（执行方）：已读当前前提块。\')\n    print(\'[[PREMISE]]\')\n    print(\'## 事项归属\')\n    print(\'- 独立测试事项，归属单方核算\')\n    print(\'## 金额/期限/目标\')\n    print(\'- 预算 1000 元，期限 3 个月，目标验证归档\')\n    print(\'## 已定结论\')\n    print(\'- 已确认采用单独核算口径\')\n    print(\'## 未决分歧\')\n    print(\'- 暂无\')\n    print(\'## 已推翻说法\')\n    print(\'- 旧说法“合并到总账户”已推翻\')\n    print(\'## 数据时点与来源\')\n    print(\'- 2026-01-15 本地测试记录\')\n    print(\'## 待核项\')\n    print(\'- 暂无\')\n    print(\'[[/PREMISE]]\')\n    raise SystemExit(0)\n\nis_driver = \'（驾驶位）。\' in prompt\nopening = \'人的题目：\' in prompt\nfinal = \'已到驾驶位轮次上限\' in prompt\n\nif not is_driver:\n    print(\'[[SUMMARY]]已读完整前提块，确认归属无误并提出核实数据时点。[[/SUMMARY]]\')\n    print(f\'{agent_tag}（执行方）：已读当前前提块，支持单独核算，建议把回撤阈值确认后移出待核项。\')\n    raise SystemExit(0)\n\nif opening:\n    print(\'[[SUMMARY]]整理开场前提块，确认独立归属并移入已推翻旧说法。[[/SUMMARY]]\')\n    print(f\'{agent_tag}（驾驶位）：已读当前前提块，开启第 1 轮。\')\n    print(\'[[BRIEF]]围绕给定前提块验证多轮更新与归档。[[/BRIEF]]\')\n    print(\'[[PREMISE]]\')\n    print(\'## 事项归属\')\n    print(\'- 独立账户（单独核算，不并入主组合）\')\n    print(\'## 金额/期限/目标\')\n    print(\'- 预算 500 元，期限 6 个月，目标稳健保本\')\n    print(\'## 已定结论\')\n    print(\'- 严禁与主组合混合计算\')\n    print(\'## 未决分歧\')\n    print(\'- 流动性档位尚未最终敲定\')\n    print(\'## 已推翻说法\')\n    print(\'- 旧说法“属于本人主组合仓位”已推翻\')\n    print(\'## 数据时点与来源\')\n    print(\'- 2026-01-15 讨论首轮核对\')\n    print(\'## 待核项\')\n    print(\'- [待核] 最大可接受回撤阈值待确认\')\n    print(\'[[/PREMISE]]\')\n    if final:\n        print(\'[[CONCLUDE]]\')\n        print(\'[[CONCLUSION]]\\n# 首轮收尾结论\\n\\n- 已按独立账户口径收尾。\\n[[/CONCLUSION]]\')\nelse:\n    tag = \'续聊换席位\' if \'换席位\' in prompt or agent_tag in (\'claude\', \'gemini\') else \'第二轮收敛\'\n    print(f\'[[SUMMARY]]{tag}：前提块已更新，分歧收敛并输出最终结论。[[/SUMMARY]]\')\n    print(f\'{agent_tag}（驾驶位）：已读当前前提块与执行方回应，完成 {tag}。\')\n    print(\'[[PREMISE]]\')\n    print(\'## 事项归属\')\n    print(\'- 独立账户（单独核算，不并入主组合）\')\n    print(\'## 金额/期限/目标\')\n    print(\'- 预算 500 元，期限 6 个月，目标稳健保本（回撤上限 1%）\')\n    print(\'## 已定结论\')\n    print(\'- 严禁与主组合混合计算\')\n    print(f\'- {tag}已核实流动性与回撤红线（由 {agent_tag} 确认）\')\n    print(\'## 未决分歧\')\n    print(\'- 暂无\')\n    print(\'## 已推翻说法\')\n    print(\'- 旧说法“属于本人主组合仓位”已推翻\')\n    print(\'## 数据时点与来源\')\n    print(f\'- 2026-01-15 {agent_tag} 核对更新\')\n    print(\'## 待核项\')\n    print(\'- 暂无\')\n    print(\'[[/PREMISE]]\')\n    print(\'[[CONCLUDE]]\')\n    print(f\'[[CONCLUSION]]\\n# {tag}结论\\n\\n- 归属：独立账户。\\n- 由 {agent_tag} 依据完整前提块完成定稿。\\n[[/CONCLUSION]]\')\n'


def _write_stub(folder, name, source):
    path = Path(folder) / name
    path.write_text(source, encoding="utf-8")
    return str(path)


def verify_v13():
    with tempfile.TemporaryDirectory(prefix='driverseat-v13-') as folder:
        root = Path(folder)
        capture = root / 'capture.jsonl'
        stub_preset_path = _write_stub(root, 'stub_preset.py', STUB_PRESET_PY)
        stub_driver_path = _write_stub(root, 'stub_driver.py', STUB_DRIVER_PY)
        env = {'PATH': os.environ.get('PATH', ''), 'STUB_CAPTURE': str(capture),
               'CODEX_HOME': str(root / 'fake-codex')}
        for key in driverseat.AGENT_PRESETS:
            env[f'DRIVERSEAT_{key.upper()}_BIN'] = sys.executable
        real_run = subprocess.run
        current = ['codex']

        def run_stub(command, **kwargs):
            assert command[0] == sys.executable
            return real_run([sys.executable, stub_preset_path,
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
            f"    return real_run([sys.executable, {stub_preset_path!r}, 'codex', *command[1:]], **kwargs)\n"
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
        template = json.dumps([sys.executable, stub_driver_path, '{prompt}'])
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
        stub_preset_path = _write_stub(root, 'stub_preset.py', STUB_PRESET_PY)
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
            f'    return real_run([sys.executable, {stub_preset_path!r}, ("claude" if "--dangerously-skip-permissions" in command else "codex"), *command[1:]], **kwargs)\n'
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
        fixture = _write_stub(folder, 'stub_models.py', STUB_MODELS_PY)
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


def verify_v16():
    with tempfile.TemporaryDirectory(prefix='driverseat-v16-') as folder:
        root = Path(folder)
        capture = root / 'premise-capture.jsonl'
        stub = _write_stub(root, 'stub_premise.py', STUB_PREMISE_PY)
        env = {'PATH': os.environ.get('PATH', ''), 'PREMISE_CAPTURE': str(capture)}
        for key in ('codex', 'agy', 'claude', 'gemini'):
            env[f'DRIVERSEAT_{key.upper()}_BIN'] = sys.executable
            env[f'DRIVERSEAT_{key.upper()}_CMD'] = json.dumps([sys.executable, stub, key, '{prompt}'])
        backend = Backend(root=root / 'tables', settings_path=root / 'settings.json', environ=env)

        def records():
            return [json.loads(line) for line in capture.read_text(encoding='utf-8').splitlines()] if capture.exists() else []

        def wait_done():
            deadline = time.monotonic() + 20
            while backend._process is not None and time.monotonic() < deadline:
                time.sleep(.05)
            assert backend._process is None

        # 1. Three built-in transfer prompt templates & fixed 7 sections.
        tpl_resp = backend.premise_templates()
        assert tpl_resp['ok']
        assert tpl_resp['sections'] == list(driverseat.PREMISE_SECTIONS)
        tpl_by_key = {t['key']: t for t in tpl_resp['templates']}
        assert set(tpl_by_key) == {'general', 'finance', 'work'}
        for tpl in tpl_by_key.values():
            for sec in driverseat.PREMISE_SECTIONS:
                assert f'## {sec}' in tpl['prompt'], (tpl['key'], sec)
            assert '待核' in tpl['prompt']

        # 2. Pasting external AI text -> structured draft marked unverified (never settled fact).
        unstructured = backend.format_premise('这是一段从别家 AI 粘贴回来的未结构化记忆：预算大约 500 元，可能是独立账户。')
        assert unstructured['ok']
        for sec in driverseat.PREMISE_SECTIONS:
            assert f'## {sec}' in unstructured['premise']
        assert '[待核]' in unstructured['premise']
        assert unstructured['stats']['has_unverified']
        assert '预算大约 500 元' in unstructured['premise'].split('## 待核项', 1)[1]

        structured_paste = backend.format_premise(
            '## 事项归属\n- 本人主组合仓\n## 金额/期限/目标\n- 500 元，6 个月\n## 已定结论\n- 买高波动标的\n'
        )
        assert structured_paste['ok']
        settled_section = structured_paste['premise'].split('## 已定结论', 1)[1].split('## 未决分歧', 1)[0]
        assert '[待核] 买高波动标的' in settled_section, 'Pasted settled claims must be tagged unverified'

        # File import -> premise draft (UTF-8 BOM supported, bad ext rejected).
        import_md = root / 'pasted-memory.md'
        import_md.write_text('\ufeff## 事项归属\n- 待核独立账户\n', encoding='utf-8')
        with patch.object(backend, '_choose_files', return_value=[str(import_md)]):
            imported = backend.import_premise_file()
            assert imported['ok'] and imported['filename'] == 'pasted-memory.md'
            assert '[待核]' in imported['premise'] and '待核独立账户' in imported['premise']
        bad_file = root / 'bad.json'
        bad_file.write_text('{}', encoding='utf-8')
        with patch.object(backend, '_choose_files', return_value=[str(bad_file)]):
            assert not backend.import_premise_file()['ok']

        # 3. Pre-dispatch preview consistency (verbatim match + user edit preserved) + --context-file.
        bg = backend.save_background(None, '理财背景', '背景参考材料文本')['background']
        ctx_file = root / 'extra.md'
        ctx_file.write_text('附加参考文件正文', encoding='utf-8')
        preview = backend.preview_premise(
            '500 元独立账户如何配置？',
            structured_paste['premise'],
            [bg['id']],
            '补充材料正文',
            [str(ctx_file)],
        )
        assert preview['ok'], preview
        # Simulate user spotting wrong ownership in preview and fixing it before confirming!
        edited_preview = preview['premise'].replace(
            '- 本人主组合仓',
            '- 独立代管账户（单独核算，不并入本人组合仓）',
        ).replace(
            '## 已推翻说法\n- 暂无',
            '## 已推翻说法\n- 旧底稿误写为“本人主组合仓”，已修正',
        )
        before = len(records())
        started = backend.start(
            'codex', 'agy', '500 元独立账户如何配置？', 3, 'manual',
            [bg['id']], '补充材料正文', [str(ctx_file)], None, None, edited_preview,
        )
        assert started['ok'], started
        wait_done()
        table_name = started['table']
        table = backend.root / table_name
        meta = read_json(table / 'desktop.json', {})
        assert meta['returncode'] == 0, meta
        calls = records()[before:]
        assert len(calls) == 3  # Driver R1 -> Worker R1 -> Driver R2 (concludes)

        # Preview content consistency: Turn 1 prompt AND archive v1 match the exact confirmed preview!
        assert '## 当前前提块（整包）' in calls[0]['prompt']
        assert edited_preview.strip() in calls[0]['prompt'], 'Turn 1 prompt must carry exact confirmed preview'
        assert '背景参考材料文本' in calls[0]['prompt'] and '附加参考文件正文' in calls[0]['prompt']
        assert '## 当前前提块（整包）' in calls[1]['prompt']
        assert '独立账户（单独核算，不并入主组合）' in calls[1]['prompt'], 'Worker must receive Round 1 updated premise'
        assert '旧说法“属于本人主组合仓位”已推翻' in calls[1]['prompt']
        assert '## 当前前提块（整包）' in calls[2]['prompt']

        # 4. Premise update + immutable version archiving + snapshot visibility.
        final_premise = (table / 'premise.md').read_text(encoding='utf-8')
        assert '第二轮收敛已核实流动性与回撤红线' in final_premise
        for sec in driverseat.PREMISE_SECTIONS:
            assert f'## {sec}' in final_premise
        archives = driverseat.list_premise_archives(table)
        assert len(archives) == 2, f'Expected 2 archived premise versions, got {len(archives)}'
        assert archives[0]['file'] == 'premise-v001.md' and archives[0]['text'] == edited_preview
        assert archives[1]['file'] == 'premise-v002.md' and '讨论首轮核对' in archives[1]['text']
        snap = backend.snapshot(table_name)
        assert snap['ok'] and snap['premise'] == final_premise
        assert len(snap['premise_archives']) == 2
        assert any(c['kind'] == 'round' and c.get('is_premise') and '已定' in c['changes'] for c in snap['cards'])

        # 5. Seat switch on existing table (resume_table): completely new agents receive full premise!
        resume_preview = backend.preview_premise(table_name=table_name)
        assert resume_preview['ok'] and resume_preview['premise'] == final_premise
        before_resume = len(records())
        resumed = backend.resume_table(
            table_name, 'claude', 'gemini', 1, 'manual', None, resume_preview['premise'],
        )
        assert resumed['ok'], resumed
        wait_done()
        resume_meta = read_json(table / 'desktop.json', {})
        assert resume_meta['returncode'] == 0, resume_meta
        resume_calls = records()[before_resume:]
        assert [c['agent'] for c in resume_calls] == ['gemini', 'claude']
        for call in resume_calls:
            assert '## 当前前提块（整包）' in call['prompt']
            assert '独立账户（单独核算，不并入主组合）' in call['prompt']
            assert '旧说法“属于本人主组合仓位”已推翻' in call['prompt']
            assert '背景参考材料文本' in call['prompt'], 'Context files preserved across seat switch'
        assert resume_preview['premise'].strip() in resume_calls[0]['prompt']
        updated_after_resume = (table / 'premise.md').read_text(encoding='utf-8')
        assert '由 claude 确认' in updated_after_resume
        archives_after = driverseat.list_premise_archives(table)
        assert len(archives_after) == 3 and archives_after[2]['text'] == final_premise
        snap_after = backend.snapshot(table_name)
        assert len(snap_after['seat_history']) == 2
        assert snap_after['seat_history'][1]['driver'] == 'claude' and snap_after['seat_history'][1]['worker'] == 'gemini'

        # 6. New conversation carrying Premise Block with new seats (zero seat memory needed).
        before_new = len(records())
        new_table_res = backend.start(
            'gemini', 'claude', '带着上一桌前提开启新讨论', 1, 'manual',
            None, '', None, None, None, updated_after_resume,
        )
        assert new_table_res['ok'], new_table_res
        wait_done()
        new_calls = records()[before_new:]
        assert new_calls[0]['agent'] == 'gemini'
        assert updated_after_resume.strip() in new_calls[0]['prompt']

        # 7. CLI call --premise-file, round-close --premise, and legacy table read-only compatibility.
        cli_table = root / 'cli-premise-table'
        driverseat.init_table(cli_table)
        pfile = root / 'cli-p.md'
        pfile.write_text(edited_preview, encoding='utf-8')
        with patch.dict(os.environ, env, clear=False), redirect_stdout(io.StringIO()):
            assert driverseat.call_worker(cli_table, 'claude', '单轮验证前提更新', premise_file=pfile) == 0
        assert '已确认采用单独核算口径' in (cli_table / 'premise.md').read_text(encoding='utf-8')
        assert len(driverseat.list_premise_archives(cli_table)) == 1
        assert driverseat.list_premise_archives(cli_table)[0]['text'] == edited_preview

        next_p = root / 'round-close-p.md'
        next_p.write_text(updated_after_resume, encoding='utf-8')
        with redirect_stdout(io.StringIO()):
            driverseat.close_round(cli_table, premise_file=next_p)
        assert len(driverseat.list_premise_archives(cli_table)) == 2
        assert (cli_table / 'premise.md').read_text(encoding='utf-8') == updated_after_resume

        # Legacy table without premise.md: read-only preview & snapshot must not modify table.
        legacy_dir = backend.root / 'legacy-v15'
        driverseat.init_table(legacy_dir)
        seat = driverseat.load_seat(legacy_dir)
        seat.update({'当前任务': '旧桌题目', '状态': '已完成', '当前总结卡': '已定：\n- 旧结论\n未定：\n- 旧分歧\n'})
        driverseat.save_seat(legacy_dir, seat)
        legacy_snap = backend.snapshot('legacy-v15')
        assert legacy_snap['ok'] and legacy_snap['premise'] == '' and not (legacy_dir / 'premise.md').exists()
        legacy_preview = backend.preview_premise(table_name='legacy-v15')
        assert legacy_preview['ok'] and '旧结论' in legacy_preview['premise'] and '旧分歧' in legacy_preview['premise']
        assert not (legacy_dir / 'premise.md').exists(), 'Preview must remain read-only on legacy tables'
    print('V1.6 CHECKS OK: 3 templates, draft unverified marking, preview verbatim/edit consistency, round update & immutable archives, seat-switch resume & new table resend, CLI call/round-close, legacy read-only compatibility')


if __name__ == '__main__':
    verify_v13()
    verify_v14()
    verify_v15()
    verify_v16()
