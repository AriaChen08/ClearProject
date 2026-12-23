"""Collaboration CLI; reads and actions share the workbench's core."""
import json
import shutil
import sys
from pathlib import Path
from .agent_link import tool_argv
from .service import act
from .workspace import Workspace


def install_skill(destination):
    local = Path(__file__).resolve().parents[2] / 'skill/clearproject'
    source = local if local.is_dir() else Path(sys.prefix) / 'share/clearproject/skill/clearproject'
    if not (source / 'SKILL.md').is_file():
        raise ValueError('安装包未包含 Skill，请使用完整发布包')
    target = Path(destination).expanduser().resolve() / 'clearproject'
    if target.exists():
        raise ValueError('Skill 目录已存在，不覆盖已有定制：' + str(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target)
    # Keep the unpacked tool usable from another project even without a PATH entry.
    (target / 'local-install.json').write_text(
        json.dumps({'argv': tool_argv()}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Skill 已复制到：' + str(target))
    print('请在支持 Skill 的助手中载入；这不会自动修改任何项目指令。')


def connection_prompt(root):
    argv = [*tool_argv(), 'context', '--root', str(Path(root).resolve())]
    command = json.dumps(argv, ensure_ascii=False)
    return (
        '请用 ClearProject 完成我的项目需求。读取项目的 .clearproject/AGENT.md（如已接入助手），并按其中流程执行。'
        '在本机终端按下面的参数数组读取当前任务。参数是独立项，请按当前 shell 正确引用。\n'
        + command + '\n'
        '如果你没有本地文件或终端权限，请告诉我需要手动提供哪些材料。'
    )


def run(args):
    if args.command == 'serve':
        from .server import serve
        serve(args.root, args.port, args.open, as_json=args.json)
        return 0
    if args.command == 'demo':
        from .demo import create_demo
        root = create_demo(args.root, ready=args.open)
        print('已创建体验项目：' + str(root))
        if args.open:
            from .server import serve
            serve(root, args.port, True)
        else:
            print('接下来：clearproject serve --root "' + str(root) + '" --open')
        return 0
    if args.command == 'install-skill':
        install_skill(args.dest)
        return 0
    ws = Workspace(args.root)
    if args.command == 'workbench':
        from .server import ensure_workbench
        if not (ws.meta / 'project.json').is_file():
            raise ValueError('请先接入 ClearProject 项目')
        print(json.dumps(ensure_workbench(ws.root), ensure_ascii=False))
        return 0
    if args.command == 'connect':
        print(connection_prompt(ws.root))
        return 0
    if args.command in ('link-agent', 'link-codex'):
        view = ws.view()
        if not view['configured']:
            raise ValueError('请先用工作台或 act --action init 接入项目')
        assistant = 'codex' if args.command == 'link-codex' else args.assistant
        result = ws.link_agent(view['token'], assistant)
        print('已配置 ' + result['assistants'][assistant]['file'] + '。在同一目录重新打开助手会话。')
        return 0
    if args.command == 'status':
        result = ws.view()
    elif args.command == 'context':
        result = ws.context(path=args.path, intent=args.intent, confirmed=args.confirmed)
        if args.language:
            ws.set_language(args.language)
    elif args.command == 'history':
        result = ws.history()
    elif args.command == 'diff':
        result = ws.file(args.path, args.ref or None, args.to or None)
    elif args.command == 'proposal':
        result = ws.proposal(args.proposal_id)
    else:
        if not args.action or not args.payload:
            raise ValueError('act 需要 --action 和 --payload（JSON、@文件或 - 读取标准输入）')
        if args.payload == '-':
            text = sys.stdin.buffer.read().decode('utf-8-sig')
        elif args.payload.startswith('@'):
            text = Path(args.payload[1:]).read_text(encoding='utf-8-sig')
        else:
            text = args.payload
        payload = json.loads(text)
        result = act(args.root, args.action, payload, local=True)
        if args.action == 'progress' and payload.get('phase') == 'ready':
            from .server import ensure_workbench
            try:
                links = ensure_workbench(ws.root)
                result['workbench'] = links
                # A ready response can contain long diffs. Keep a directly usable link at the top.
                english = ws.language() == 'en'
                label = 'View project agreement and files' if english else '查看项目协议与目录'
                link = f"[{label}]({links['url']})"
                result = {'reply_link': link, **result}
                result['instructions'] = ('Include reply_link in the final answer after checking workbench.project.'
                                          if english else '核对 workbench.project 后，在最终回复附上 reply_link 链接。')
            except (OSError, ValueError) as exc:
                result['workbench'] = {'error': str(exc)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
