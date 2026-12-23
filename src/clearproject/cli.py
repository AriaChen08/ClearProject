"""Local-only governance. No dependencies, mutations limited to .clearproject."""
import argparse
import fnmatch
import hashlib
import json
import os
import stat
import re
import subprocess
import sys
import tempfile
from pathlib import Path, PureWindowsPath

META = '.clearproject'
DEFAULT_IGNORE = ['.git', '.clearproject', '.venv', 'venv', 'node_modules', '__pycache__', '.DS_Store']
ROLES = ('source', 'work', 'output', 'config', 'temporary')
RULES = '''# ClearProject 统一协作协议

1. 开始前读取 project.json 与 NAVIGATION.md，检查已有结构、入口和引用。
2. 先定位现有实现，再修改；新增文件需说明用途、位置与必要性。
3. 当前有效实现保持明确，不用 v1/v2/final2 保存不明用途的平行版本。
4. 合理的发布版本、实验方案可以并存，但需明确用途和入口。
5. 来源材料和受保护文件未经明确授权不覆盖；不要自动删除用途不明的文件。
6. 移动、替换、删除前检查引用、构建、动态加载和数据用途；同步地图与导航。
7. 临时产物放在声明位置；生成结果应记录工作文件或生成命令的依据。
8. 协作流程用 review 记录已确认的起点；旧静态流程用 snapshot。完成后 check，验证命令需先审核再执行。
9. 交付：完成内容、修改文件及原因、验证结果、未完成事项。历史由版本控制维护。
10. 快照只保存哈希，不是备份。恢复依赖 Git 或其他备份；不能声称快照可恢复文件。
'''


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def is_redirect(path):
    if path.is_symlink():
        return True
    if os.name == 'nt':
        try:
            return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        except FileNotFoundError:
            return False
    return False


def matches_ignore(relative, name, patterns):
    return any(fnmatch.fnmatch(relative, pattern[1:]) if pattern.startswith('/')
               else fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(name, pattern)
               for pattern in patterns)


def ignored_path(value, patterns):
    parts = value.split('/')
    return any(matches_ignore('/'.join(parts[:i+1]), name, patterns)
               for i, name in enumerate(parts))


def files(root, ignored):
    # Never follow links or hash external files.
    def walk(folder):
        for p in sorted(folder.iterdir()):
            rel = p.relative_to(root).as_posix()
            if is_redirect(p) or matches_ignore(rel, p.name, ignored):
                continue
            if p.is_dir():
                yield from walk(p)
            elif p.is_file():
                yield p
    return list(walk(root))


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def safe_path(root, value):
    if not isinstance(value, str) or not value or Path(value).is_absolute():
        raise ValueError('路径必须是非空的项目内相对路径')
    if '\\' in value or any(x.casefold() in ('', '.', '..', META) for x in value.split('/')):
        raise ValueError('路径不能包含上级路径、管理目录或反斜杠')
    if os.name == 'nt' and any(
        ':' in part or part != part.rstrip(' .') or PureWindowsPath(part).is_reserved()
        for part in value.split('/')
    ):
        raise ValueError('路径包含 Windows 保留名称或非标准路径写法')
    p = root / value
    cursor = root
    for part in Path(value).parts:
        cursor = cursor / part
        if is_redirect(cursor):
            raise ValueError('项目路径不能经过符号链接')
    if not p.resolve().is_relative_to(root.resolve()):
        raise ValueError('路径越出项目边界: ' + value)
    return p


def load(root):
    c = json.loads((root / META / 'project.json').read_text(encoding='utf-8'))
    return validate_config(root, c)


def validate_config(root, c):
    if not isinstance(c, dict):
        raise ValueError('配置必须是 JSON 对象')
    if not isinstance(c.get('name'), str) or not c['name'].strip():
        raise ValueError('name 必须是非空字符串')
    if not isinstance(c.get('reviewed'), bool):
        raise ValueError('reviewed 必须是布尔值')
    if not isinstance(c.get('protected', []), list):
        raise ValueError('protected 必须是路径列表')
    if c.get('schema') != 1 or not isinstance(c.get('entries'), list):
        raise ValueError('无效配置：需要 schema=1 和 entries 列表')
    if not isinstance(c.get('ignore'), list) or not all(isinstance(x, str) for x in c['ignore']):
        raise ValueError('ignore 必须是字符串列表')
    for e in c['entries']:
        if not isinstance(e, dict) or not isinstance(e.get('derived_from', []), list):
            raise ValueError('entries 必须包含入口对象，derived_from 必须是路径列表')
        safe_path(root, e['path'])
        if e.get('role') not in ROLES or not isinstance(e.get('purpose'), str):
            raise ValueError('每个入口需要有效 role 和 purpose')
        if not isinstance(e.get('generation', ''), str):
            raise ValueError('generation 生成方法必须是文本说明')
        for s in e.get('derived_from', []):
            safe_path(root, s)
    for p in c.get('protected', []):
        safe_path(root, p)
    if not isinstance(c.get('verify', []), list):
        raise ValueError('verify 必须是参数列表的列表')
    for cmd in c.get('verify', []):
        if not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) for x in cmd):
            raise ValueError('每条验证命令必须是非空字符串参数列表')
    return c


def state(root, c):
    return {p.relative_to(root).as_posix(): digest(p) for p in files(root, DEFAULT_IGNORE + c['ignore'])}


def covered(path, entry):
    if os.name == 'nt':
        path, entry = path.casefold(), entry.casefold()
    return path == entry or path.startswith(entry.rstrip('/') + '/')


def init(root):
    m = root / META
    if not root.is_dir():
        raise ValueError('项目目录不存在')
    if m.exists():
        raise ValueError('.clearproject 已存在；保留现有配置，不覆盖')
    entries = []
    for p in sorted(root.iterdir()):
        if p.name.startswith('.') or is_redirect(p) or p.name in DEFAULT_IGNORE:
            continue
        entries.append({'path': p.name, 'role': 'work', 'purpose': '待确认：请描述用途'})
    c = {'schema': 1, 'name': root.name, 'reviewed': False, 'ignore': [], 'protected': [], 'entries': entries, 'verify': []}
    m.mkdir()
    write_json(m / 'project.json', c)
    (m / 'RULES.md').write_text(RULES, encoding='utf-8')
    nav(root, c)
    print('已生成地图草案。请确认职责、保护路径、生成依据和验证命令，设置 reviewed=true，再执行 snapshot。')


def render_nav(c):
    lines = ['# ' + c['name'] + ' · 项目导航', '', '> 从 project.json 生成；修改配置后执行 map 刷新。', '', '| 入口 | 职责 | 用途 | 生成依据 |', '|---|---|---|---|']
    for e in c['entries']:
        # Project paths remain relative; spaces and Chinese work in Markdown targets.
        path = e['path']
        purpose = e['purpose'].replace('|', '\\|').replace('\n', ' ')
        lines.append(f"| [{path}](<../{path}>) | {e['role']} | {purpose} | {', '.join(e.get('derived_from', []))} |")
    lines += ['', '## 使用流程', '', '阅读规则并确认地图。协作流程用 review 确认起点，旧静态流程用 snapshot。执行后更新项目导航、运行 check 及已审核的验证，再按需交付。', '', '旧 snapshot 只记录哈希。需要完整历史时使用版本控制或备份。', '', '## 验证命令（执行前审核）', '']
    lines += ['- `' + repr(cmd) + '`' for cmd in c.get('verify', [])]
    return '\n'.join(lines) + '\n'


def nav(root, c):
    (root / META / 'NAVIGATION.md').write_text(render_nav(c), encoding='utf-8')


def check(root, c):
    findings = []
    def add(level, code, path, message):
        findings.append(dict(level=level, code=code, path=path, message=message))
    if not c.get('reviewed'):
        add('error', 'UNREVIEWED', META + '/project.json', '地图仍是草案，需要确认职责')
    current = state(root, c)
    baseline_path = root / META / 'baseline.json'
    before = json.loads(baseline_path.read_text(encoding='utf-8')) if baseline_path.exists() else None
    changes = {k: [] for k in ('added', 'modified', 'deleted')}
    if before is None:
        add('warning', 'NO_BASELINE', '', '尚未保存基线，无法判断受保护文件和本次变更')
    else:
        old = before['files']
        changes = {'added': sorted(current.keys() - old.keys()), 'modified': sorted(p for p in current.keys() & old.keys() if current[p] != old[p]), 'deleted': sorted(old.keys() - current.keys())}
        # Preserve previous protection so removing a declaration cannot hide a modification.
        protected = set(c.get('protected', []) + before.get('protected', []))
        for p in changes['modified'] + changes['deleted']:
            if any(covered(p, x) for x in protected):
                add('error', 'PROTECTED_CHANGE', p, '受保护内容已修改或删除，请核实授权')
    for e in c['entries']:
        if not safe_path(root, e['path']).exists():
            add('error', 'MISSING_ENTRY', e['path'], '导航入口不存在')
        if '待确认' in e['purpose'] or not e['purpose'].strip():
            add('error', 'MISSING_PURPOSE', e['path'], '入口用途未确认')
        if e['role'] == 'output' and not e.get('derived_from'):
            add('warning', 'NO_PROVENANCE', e['path'], '生成结果未声明来源或工作入口')
        for p in e.get('derived_from', []):
            if not safe_path(root, p).exists():
                add('error', 'MISSING_SOURCE', p, '生成依据不存在')
    groups = {}
    for p, h in current.items():
        if not any(covered(p, e['path']) for e in c['entries']):
            add('warning', 'UNMAPPED', p, '文件未被项目地图覆盖')
        role = next((e['role'] for e in sorted(c['entries'], key=lambda e: len(e['path']), reverse=True) if covered(p, e['path'])), None)
        if re.search(r'(?i)(?:^|[_ .-])(?:v\d+|final\d*|backup|copy)(?:[_ .-]|$)', Path(p).stem) and role != 'output':
            add('warning', 'PARALLEL_NAME', p, '疑似平行版本；合法用途请在地图中说明')
        if (Path(p).suffix.lower() in ('.tmp', '.bak', '.log') or Path(p).name.startswith('~$')) and role != 'temporary':
            add('warning', 'TEMP_LOCATION', p, '疑似临时文件不在 temporary 入口下')
        if (root / p).stat().st_size:
            groups.setdefault(h, []).append(p)
    for paths in groups.values():
        if len(paths) > 1:
            add('warning', 'IDENTICAL_FILES', ', '.join(paths), '文件字节相同，需确认是否有必要分别保留')
    expected = root / META / 'NAVIGATION.md'
    saved = expected.read_text(encoding='utf-8') if expected.exists() else ''
    if saved != render_nav(c):
        add('error', 'STALE_NAVIGATION', META + '/NAVIGATION.md', '导航未同步，执行 map 更新')
    return {'findings': findings, 'changes': changes, 'passed': not any(f['level'] == 'error' for f in findings)}


def main(argv=None):
    if os.name == 'nt':
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, 'reconfigure') and not stream.isatty():
                stream.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='ClearProject：跨项目的地图、维护与监督')
    parser.add_argument('command', choices=['init', 'map', 'snapshot', 'check', 'verify', 'hub', 'handoff',
                                          'serve', 'workbench', 'demo', 'status', 'context', 'act', 'history', 'diff', 'proposal', 'connect', 'link-codex', 'link-agent', 'install-skill'])
    parser.add_argument('--root', help='项目目录；demo 未指定时创建独立练习目录')
    parser.add_argument('--language', choices=('zh', 'en'), help='context: sync the conversation language with the workbench')
    parser.add_argument('--intent', choices=('routine', 'plan', 'destructive', 'external', 'unclear'),
                        default='routine', help='context: classify the requested operation')
    parser.add_argument('--confirmed', action='store_true', help='context: user already approved this exact scope')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--note', default='', help='本次任务与变更原因')
    parser.add_argument('--accept', action='store_true', help='明确更新检查基线')
    parser.add_argument('--allow-exec', action='store_true', help='确认执行已审核配置中的验证命令')
    parser.add_argument('--port', type=int, default=18765)
    parser.add_argument('--open', action='store_true', help='打开本机浏览器')
    parser.add_argument('--dest', default='~/.agents/skills', help='Skill 安装目录')
    parser.add_argument('--action', default='')
    parser.add_argument('--assistant', choices=('agents', 'codex', 'claude', 'gemini'), default='agents')
    parser.add_argument('--payload', default='', help='JSON 参数或 @JSON文件')
    parser.add_argument('--path', default='')
    parser.add_argument('--ref', default='')
    parser.add_argument('--to', default='', help='比较的目标历史版本，省略时使用当前文件')
    parser.add_argument('--proposal-id', default='')
    args = parser.parse_args(argv)
    try:
        if args.root is None:
            args.root = tempfile.mkdtemp(prefix='ClearProject-practice-') if args.command == 'demo' else '.'
        root = Path(args.root).resolve()
        if args.command in ('serve', 'workbench', 'demo', 'status', 'context', 'act', 'history', 'diff', 'proposal', 'connect', 'link-codex', 'link-agent', 'install-skill'):
            from .commands import run
            return run(args)
        if args.command == 'init':
            init(root)
            return 0
        c = load(root)
        if args.command in ('hub', 'handoff'):
            from .hub import save
            if args.command == 'handoff' and not args.note.strip():
                raise ValueError('handoff 需要 --note 说明任务与变更原因')
            report = save(root, c, args.note, args.command == 'handoff')
            print('入口：' + str(root / META / 'INDEX.html'))
            return 0 if report['passed'] else 1
        if args.command == 'map':
            nav(root, c)
            print('已更新 .clearproject/NAVIGATION.md')
        elif args.command == 'snapshot':
            if not c.get('reviewed'):
                raise ValueError('请先确认地图并设置 reviewed=true')
            if (root / META / 'baseline.json').exists() and not args.accept:
                raise ValueError('基线已存在；完成审核后用 --accept 明确更新')
            write_json(root / META / 'baseline.json', {'files': state(root, c), 'protected': c.get('protected', [])})
            print('已保存哈希基线；此文件不是备份。')
        elif args.command == 'verify':
            if not c.get('reviewed') or not args.allow_exec:
                raise ValueError('先审核 verify 命令及地图，再用 --allow-exec 执行')
            if not c['verify']:
                raise ValueError('尚未配置验证命令')
            from .verification import execute
            results = execute(c['verify'], root)
            for result in results['results']:
                print(result['output'], end='')
                if result['error']:
                    print(result['error'], file=sys.stderr)
            if not results['passed']:
                return 1
        else:
            report = check(root, c)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                for f in report['findings']:
                    print(f"[{f['level']}] {f['code']} {f['path']}: {f['message']}")
                for k, paths in report['changes'].items():
                    print(k + ': ' + (', '.join(paths) or '无'))
                print('检查通过' if report['passed'] else '检查未通过')
            return 0 if report['passed'] else 1
        return 0
    except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as exc:
        print('错误: ' + str(exc), file=sys.stderr)
        return 2
