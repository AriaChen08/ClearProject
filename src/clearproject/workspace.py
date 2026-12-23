"""Human/AI collaboration, review tokens and guarded text proposals."""
import copy
import difflib
import json
import stat
import uuid
from pathlib import Path
from . import cli, agent_link
from .storage import (Conflict, MAX_TEXT, atomic, change_set, changed, fingerprint, hashes,
                      json_read, json_write, locked, now, read_snapshot, scan,
                      snapshot_text, store_snapshot, text_bytes)

ACTORS = ('human', 'ai', 'unknown')
AGREEMENT_KINDS = ('goal', 'plan', 'boundary', 'acceptance')


def active_decisions(state):
    # Existing projects have no replacement links. Never infer them from similar text.
    replaced = {item.get('supersedes') for item in state['decisions']}
    return [item for item in state['decisions'] if item['id'] not in replaced]


def next_action(state, config, accepted, path, intent, confirmed):
    """The assistant supplies scope from the dialogue. Disk constraints take precedence."""
    task = state['task'] or {}
    if path and any(cli.covered(path, p) for p in state.get('holds', [])):
        return {'action': 'wait', 'reason': 'human_editing', 'path': path}
    protected = config['protected'] + (accepted['config']['protected'] if accepted else [])
    if path and (any(cli.covered(path, p) for p in protected) or any(
            e['role'] == 'source' and cli.covered(path, e['path']) for e in config['entries'])):
        return {'action': 'communicate', 'reason': 'protected', 'path': path}
    if intent == 'unclear' or (intent != 'routine' and not confirmed):
        return {'action': 'communicate', 'reason': intent}
    if any(x['status'] == 'open' and x.get('task') in (None, task.get('id'))
           for x in state.get('issues', [])):
        return {'action': 'communicate', 'reason': 'open_issue'}
    if task.get('status') == 'blocked':
        return {'action': 'wait', 'reason': 'blocked'}
    if not config['reviewed'] or not state['accepted']:
        return {'action': 'communicate', 'reason': 'setup'}
    if task.get('status') not in ('planned', 'active') and not confirmed:
        return {'action': 'communicate', 'reason': 'scope'}
    return {'action': 'act', 'reason': 'confirmed' if confirmed else 'routine'}


class Workspace:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.meta = self.root / cli.META
        if not self.root.is_dir() or cli.is_redirect(self.meta):
            raise ValueError('项目目录不存在或管理目录不是普通目录')

    def _state(self):
        return json_read(self.meta / 'collaboration.json', {
            'schema': 1, 'revision': 0, 'accepted': None, 'task': None,
            'decisions': [], 'proposals': [], 'events': [], 'verification': None, 'handoffs': []})

    def _save(self, s, action, actor, note, **extra):
        if actor not in ACTORS:
            raise ValueError('actor 必须是 human、ai 或 unknown')
        s['revision'] += 1
        s['events'].append({'at': now(), 'action': action, 'actor': actor, 'note': note, **extra})
        json_write(self.meta / 'collaboration.json', s)

    def _capture(self):
        config, records = scan(self.root)
        s = self._state()
        token = fingerprint({'revision': s['revision'], 'config': config, 'files': hashes(records)})
        return s, config, records, token

    def _expect(self, expected, token):
        if not expected or expected != token:
            raise Conflict('文件或协作状态已改变；请刷新、重新审阅后再操作')

    def _reference(self, s):
        return read_snapshot(self.root, s['accepted']) if s['accepted'] else None

    def _report(self, config, records, accepted):
        report = cli.check(self.root, config)
        # The collaboration reference is independent from legacy hash snapshots.
        if accepted:
            prior = accepted['files']
            delta = change_set(hashes(prior), hashes(records))
            report['changes'] = delta
            report['findings'] = [f for f in report['findings'] if f['code'] not in ('NO_BASELINE', 'PROTECTED_CHANGE')]
            for path in delta['modified'] + delta['deleted']:
                protected = set(config['protected'] + accepted['config']['protected'])
                if any(cli.covered(path, p) for p in protected):
                    report['findings'].append({'level': 'error', 'code': 'PROTECTED_CHANGE', 'path': path,
                                              'message': '受保护内容已变化，需人工核实授权'})
        report['passed'] = not any(f['level'] == 'error' for f in report['findings'])
        return report

    def view(self):
        if not (self.meta / 'project.json').exists():
            return {'configured': False, 'root': str(self.root), 'name': self.root.name,
                    'draft_entries': [{'path': p.name, 'role': 'work', 'purpose': ''}
                                      for p in sorted(self.root.iterdir())
                                      if not p.name.startswith('.') and not cli.is_redirect(p)
                                      and p.name not in cli.DEFAULT_IGNORE]}
        s, c, records, token = self._capture()
        accepted = self._reference(s)
        report = self._report(c, records, accepted)
        start = read_snapshot(self.root, s['task']['start']) if s['task'] and s['task'].get('start') else accepted
        task_changes = change_set(hashes(start['files']), hashes(records)) if start else report['changes']
        public_files = []
        for path, info in records.items():
            entry = next((e for e in sorted(c['entries'], key=lambda e: len(e['path']), reverse=True)
                          if cli.covered(path, e['path'])), {})
            public_files.append({'path': path, 'hash': info['hash'], 'size': info['size'],
                                 'text_available': info['text_available'], 'role': entry.get('role', 'unmapped')})
        verify = s['verification']
        file_basis = fingerprint({'config': c, 'files': hashes(records)})
        verification_current = bool(verify and verify['fingerprint'] == file_basis)
        progress = s.get('progress')
        current_progress = None
        if progress and progress['task_basis'] == self._task_basis(s):
            current_progress = {**progress, 'files_changed': progress['file_basis'] != file_basis}
        live = active_decisions(s)
        # A round and the assistant's operating rules are not project commitments.
        agreement = {kind: [d for d in live if d.get('kind') == kind] for kind in AGREEMENT_KINDS}
        return {'configured': True, 'root': str(self.root), 'assistants': {key: {'file': agent_link.guide_name(self.root, key),
                                            'ready': agent_link.link_ready(self.root, key)}
                                   for key in agent_link.ASSISTANTS}, 'config': c, 'state': s, 'token': token,
                'mapped_directories': [
                    {'path': e['path'], 'ignored': cli.ignored_path(e['path'], cli.DEFAULT_IGNORE + c['ignore'])}
                    for e in c['entries'] if cli.safe_path(self.root, e['path']).is_dir()],
                'active_decisions': live, 'agreement': agreement,
                'files': public_files, 'report': report, 'task_changes': task_changes,
                'configuration_changed': bool(accepted and c != accepted['config']),
                'verification_current': verification_current, 'current_progress': current_progress,
                'pending': [{**p, 'goal_changed': 'task_basis' in p and p['task_basis'] != self._task_basis(s),
                             'file_changed': p['current_hash'] != records.get(p['path'], {}).get('hash')}
                            for p in s['proposals'] if p['status'] == 'pending']}

    def initialize(self):
        with locked(self.root):
            if (self.meta / 'project.json').exists():
                raise ValueError('项目已经接入，不覆盖现有配置')
            if any(p.name != 'write.lock' for p in self.meta.iterdir()):
                raise ValueError('管理目录含有现有内容，请先核实用途')
            entries = self.view()['draft_entries']
            config = {'schema': 1, 'name': self.root.name, 'reviewed': False, 'entries': entries,
                      'protected': [], 'ignore': [], 'verify': []}
            json_write(self.meta / 'project.json', config)
            atomic(self.meta / 'RULES.md', cli.RULES.encode())
            cli.nav(self.root, config)
        return self.view()

    def link_codex(self, expected):
        return self.link_agent(expected, assistant='codex')

    def link_agent(self, expected, assistant='agents'):
        with locked(self.root):
            state, config, records, token = self._capture()
            self._expect(expected, token)
            name = agent_link.guide_name(self.root, assistant)
            guide = cli.safe_path(self.root, name)
            settings = self.meta / 'assistant.json'
            shared = self.meta / 'AGENT.md'
            if cli.is_redirect(settings) or cli.is_redirect(shared):
                raise ValueError('助手接入文件不能经过链接')
            accepted = self._reference(state)
            protected = config['protected'] + (accepted['config']['protected'] if accepted else [])
            if any(cli.covered(name, entry) for entry in protected):
                raise ValueError(name + ' 受保护，请由项目维护者手动接入')
            raw = guide.read_bytes() if guide.exists() else b''
            if len(raw) > MAX_TEXT:
                raise ValueError(name + ' 太大，请由项目维护者手动接入')
            previous = raw.decode('utf-8')
            new = agent_link.linked_guide(previous).encode()
            if new != raw:
                if (guide.read_bytes() if guide.exists() else b'') != raw:
                    raise Conflict(name + ' 已变化，请刷新后重新接入')
                atomic(guide, new)
            if not cli.ignored_path(name, cli.DEFAULT_IGNORE + config['ignore']) and not any(
                    cli.covered(name, entry['path']) for entry in config['entries']):
                config['entries'].append({'path': name, 'role': 'config', 'purpose': '项目内的 AI 协作指令'})
                json_write(self.meta / 'project.json', config)
                cli.nav(self.root, config)
            guide_bytes = agent_link.GUIDE.encode()
            if (not agent_link.link_ready(self.root, assistant) or new != raw or
                    shared.read_bytes() != guide_bytes):
                atomic(shared, guide_bytes)
                json_write(settings, {'argv': agent_link.tool_argv()})
                self._save(state, 'link_agent', 'human', '接入项目助手：' + name)
        return self.view()

    def configure(self, config, expected):
        with locked(self.root):
            s, old, records, token = self._capture()
            self._expect(expected, token)
            c = cli.validate_config(self.root, copy.deepcopy(config))
            seen = [e['path'] for e in c['entries']]
            if len(seen) != len(set(seen)):
                raise ValueError('项目入口不能重复')
            json_write(self.meta / 'project.json', c)
            cli.nav(self.root, c)
            self._save(s, 'configure', 'human', '人工更新项目地图与验证命令')
        return self.view()

    def file(self, path, ref=None, to=None):
        cli.safe_path(self.root, path)
        s, _, records, token = self._capture()
        accepted = read_snapshot(self.root, ref) if ref else (None if to else self._reference(s))
        if to:
            target = read_snapshot(self.root, to)
            records = {name: {**info, 'text': snapshot_text(self.root, info)}
                       for name, info in target['files'].items()}
        return self._file_details(path, records, accepted, token)

    def _file_details(self, path, records, accepted, token):
        current = records.get(path)
        before = accepted['files'].get(path) if accepted else None
        if current is None and before is None:
            raise ValueError('文件未被扫描或不存在')
        old = snapshot_text(self.root, before) if before else ''
        new = current['text'] if current else ''
        diff = None
        if old is not None and new is not None:
            diff = ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                              fromfile='已确认/' + path, tofile='当前/' + path))[:200000]
        return {'path': path, 'token': token, 'hash': current['hash'] if current else None,
                'current': new, 'previous': old, 'diff': diff, 'deleted': current is None,
                'text_available': new is not None, 'reference': accepted['id'] if accepted else None}

    def review(self, expected, note, actor='human', allow_protected=False, acknowledge=False):
        if not note.strip():
            raise ValueError('请说明此次确认的内容或理由')
        with locked(self.root):
            s, c, records, token = self._capture()
            self._expect(expected, token)
            report = self._report(c, records, self._reference(s))
            errors = [f for f in report['findings'] if f['level'] == 'error'
                      and not (allow_protected and f['code'] == 'PROTECTED_CHANGE')]
            if errors:
                raise ValueError('先处理检查错误：' + ', '.join(f['code'] for f in errors))
            if report['findings'] and not acknowledge:
                raise ValueError('存在检查提示；审阅后显式确认 acknowledge=true')
            if any(p['status'] == 'pending' for p in s['proposals']):
                raise ValueError('请先处理待确认的修改提案')
            ref = store_snapshot(self.root, c, records, actor, note)
            # Recheck after copying content; an external editor is not locked.
            _, c2, records2, token2 = self._capture()
            self._expect(token, token2)
            s['accepted'] = ref['id']
            self._save(s, 'review', actor, note, reference=ref['id'], changes=report['changes'])
            cli.write_json(self.meta / 'baseline.json', {'files': hashes(records), 'protected': c['protected']})
        return self.view()

    def _checkpoint(self, state, config, records, token, note, actor, kind, checks=''):
        # A review during the first round can already include files just created.
        # Preserve the task's starting point until there is a real checkpoint.
        start = (state.get('task') or {}).get('start') if kind == 'round' else None
        parent = state.get('latest_checkpoint') or start or state['accepted']
        previous = read_snapshot(self.root, parent) if parent else None
        ref = store_snapshot(self.root, config, records, actor, note, kind=kind, parent=parent,
                             sequence=state['revision'] + 1,
                             task=copy.deepcopy(state['task']), checks=checks,
                             decisions=[d['id'] for d in active_decisions(state)],
                             changes=change_set(hashes(previous['files']) if previous else {}, hashes(records)))
        # An external editor can write while the snapshot is being saved.
        self._expect(token, self._capture()[3])
        state['latest_checkpoint'] = ref['id']
        return ref

    def checkpoint(self, expected, note, actor='human'):
        if actor not in ACTORS or not note.strip():
            raise ValueError('请填写保存说明和有效的记录者')
        with locked(self.root):
            state, config, records, token = self._capture()
            self._expect(expected, token)
            ref = self._checkpoint(state, config, records, token, note.strip(), actor, 'manual')
            self._save(state, 'checkpoint', actor, note.strip(), reference=ref['id'])
        return self.view()

    def _initial_agreement(self, state, agreement, required, actor, task_id):
        live = active_decisions(state)
        kinds = {item.get('kind') for item in live}
        additions = []
        if agreement is not None:
            if not agreement or any(k not in AGREEMENT_KINDS for k in agreement):
                raise ValueError('agreement 只接受 goal、plan、boundary、acceptance')
            if kinds.intersection(agreement):
                raise Conflict('已有该类项目协议，沿用原条目；变更用 decision 和 supersedes')
            for kind, values in agreement.items():
                if isinstance(values, str):
                    values = [values]
                if (not isinstance(values, list) or not values or (kind == 'goal' and len(values) != 1)
                        or not all(isinstance(v, str) and v.strip() for v in values)):
                    raise ValueError('项目目标须唯一，协议内容请逐条填写非空文本，未知项省略')
                for text in dict.fromkeys(v.strip() for v in values):
                    additions.append({'id': uuid.uuid4().hex, 'at': now(), 'actor': actor,
                                      'task': task_id, 'kind': kind, 'text': text})
            kinds.update(agreement)
        if (required and not state['task'] and (self.meta / 'assistant.json').is_file()
                and not {'goal', 'plan'}.issubset(kinds)):
            raise ValueError('首次接入的助手请在 task 中补齐已确认的项目协议 agreement，'
                             '例如 {"goal":"项目总目标","plan":["已确认的方案"],'
                             '"boundary":["明确限制"],"acceptance":["验收标准"]}。'
                             '已有类别沿用，后两项未知时省略，不用让用户重复填写。')
        if additions:
            state['decisions'].extend(additions)
            state['decision_revision'] = additions[-1]['id']

    def task(self, expected, title, goal, criteria, actor='human', agreement=None,
             confirmation=None, *, require_agreement=False):
        if not title.strip() or not goal.strip() or not criteria or not all(isinstance(x, str) and x.strip() for x in criteria):
            raise ValueError('任务需要标题、目标和至少一条完成标准')
        with locked(self.root):
            s, c, records, token = self._capture()
            self._expect(expected, token)
            if s['task'] and s['task']['status'] == 'active':
                raise ValueError('先完成或阻塞当前任务，避免覆盖进行中的目标')
            if confirmation is not None and confirmation not in ('approved', 'delegated', 'existing'):
                raise ValueError('无效的方案确认类型')
            if require_agreement and not s['task'] and (self.meta / 'assistant.json').is_file() and not confirmation:
                raise ValueError('首次开发请先给用户方案并停下等待答复。仅提出需求不等于批准。'
                                 '已收到完整方案确认才在 task 传 confirmation="approved"，'
                                 '明确委托直接执行用 delegated，已确认方案内小修用 existing。')
            task_id = uuid.uuid4().hex
            self._initial_agreement(s, agreement, require_agreement, actor, task_id)
            start = s['accepted']
            if start:
                accepted = self._reference(s)
                if c != accepted['config'] or hashes(records) != hashes(accepted['files']):
                    start = store_snapshot(self.root, c, records, actor, '记录创建任务时的文件')['id']
            s['task'] = {'id': task_id, 'title': title, 'goal': goal, 'criteria': criteria,
                         'status': 'planned', 'start': start, 'actor': actor, 'at': now()}
            s['verification'] = None
            if confirmation:
                s['task']['confirmation'] = confirmation
            self._save(s, 'task', actor, title, task=copy.deepcopy(s['task']))
        return self.view()

    def begin(self, expected, actor='ai'):
        with locked(self.root):
            s, c, records, token = self._capture()
            self._expect(expected, token)
            if not c['reviewed'] or not s['accepted']:
                raise ValueError('先审核地图并确认初始内容')
            if not s['task'] or s['task']['status'] not in ('planned', 'blocked'):
                raise ValueError('先创建任务，或从阻塞任务重新开始')
            if changed(change_set(hashes(self._reference(s)['files']), hashes(records))) or c != self._reference(s)['config']:
                raise ValueError('发现未确认的外部修改，先审阅；不得跳过人的直接修改')
            s['task'].update(status='active', start=s['task']['start'] or s['accepted'], actor=actor)
            self._save(s, 'begin', actor, s['task']['title'])
        return self.context()

    def progress(self, expected, phase, summary, checks='', next_step='', actor='ai', *,
                 agreement_checked=False, require_agreement_check=False):
        if phase not in ('working', 'ready', 'blocked') or not summary.strip():
            raise ValueError('请填写进度说明并选择执行中、本轮已完成或待处理')
        if actor not in ACTORS:
            raise ValueError('actor 必须是 human、ai 或 unknown')
        with locked(self.root):
            state, config, records, token = self._capture()
            self._expect(expected, token)
            task = state['task']
            if not task or task['status'] == 'done':
                raise ValueError('请先建立当前任务')
            if phase == 'working' and task['status'] != 'active':
                if not config['reviewed'] or not state['accepted']:
                    raise ValueError('先完成一次项目设置和起点确认')
                # A work checkpoint records the observed files. It does not accept external edits.
                if not task['start']:
                    ref = store_snapshot(self.root, config, records, actor, '记录本次工作的起点')
                    task['start'] = ref['id']
                task['status'] = 'active'
            if task['status'] != 'active':
                raise ValueError('记录结果前请先记录执行进度')
            reference = None
            if phase == 'ready':
                prior = state.get('progress') or {}
                file_basis = fingerprint({'config': config, 'files': hashes(records)})
                # Retrying the same completion receipt must not create another round.
                if (prior.get('phase') == 'ready' and prior.get('reference')
                        and prior.get('file_basis') == file_basis
                        and prior.get('task_basis') == self._task_basis(state)
                        and prior.get('summary') == summary.strip()
                        and prior.get('checks') == checks.strip()
                        and prior.get('next_step') == next_step.strip()):
                    return self.view()
                # An assistant's attestation, not a second approval from the user.
                if (require_agreement_check and task.get('confirmation') and not agreement_checked
                        and any(e.get('phase') == 'ready' and e.get('task') == task['id']
                                for e in state['events'])):
                    raise ValueError('接续交付前请助手自行核对 context.agreement 与本轮要求。'
                                     '已改变的目标、方案和验收逐项用 decision + supersedes 更新，'
                                     '下次才做的约定用 kind=plan 写全参数、起点、顺序和条件，标注待实现。'
                                     '保留有效边界，确认新对话能独立执行后，在 ready 中传 agreement_checked=true。'
                                     '无需用户再次确认。')
                ref = self._checkpoint(state, config, records, token, summary.strip(), actor,
                                       'round', checks.strip())
                reference = ref['id']
            state['progress'] = {
                'phase': phase, 'summary': summary.strip(), 'checks': checks.strip(), 'reference': reference,
                'next_step': next_step.strip(), 'at': now(), 'actor': actor,
                'task_basis': self._task_basis(state),
                'file_basis': fingerprint({'config': config, 'files': hashes(records)}),
            }
            self._save(state, 'progress', actor, summary.strip(), phase=phase, task=task['id'], reference=reference)
        return self.view()

    def decision(self, expected, text, actor='human', supersedes=None, kind=None):
        if not text.strip():
            raise ValueError('决定或待办不能为空')
        with locked(self.root):
            s, c, records, token = self._capture()
            self._expect(expected, token)
            item = {'id': uuid.uuid4().hex, 'at': now(), 'text': text.strip(), 'actor': actor,
                    'task': s['task']['id'] if s['task'] else None}
            live = active_decisions(s)
            if supersedes is not None:
                prior = next((x for x in live if x['id'] == supersedes), None)
                if not prior:
                    raise Conflict('只能更新当前生效的决定，请重新读取')
                if 'kind' in prior:
                    if kind is not None and kind != prior['kind']:
                        raise ValueError('不能将一项项目协议替换为其他类别')
                    kind = prior['kind']
                item['supersedes'] = supersedes
            if kind is not None:
                if kind not in AGREEMENT_KINDS:
                    raise ValueError('未知的项目协议类别')
                if kind == 'goal' and any(d.get('kind') == kind and d['id'] != supersedes for d in live):
                    raise Conflict('已有项目目标，请更新原目标')
                item['kind'] = kind
            for proposal in s['proposals']:
                if proposal['status'] == 'pending':
                    proposal.setdefault('task_basis', self._task_basis(s))
            s['decisions'].append(item)
            s['decision_revision'] = item['id']
            s['verification'] = None
            self._save(s, 'decision', actor, item['text'], decision=item['id'])
        return self.view()

    def hold(self, expected, path, release=False, actor='ai'):
        """Persist an explicit user request to leave a file or directory alone."""
        with locked(self.root):
            s, c, records, token = self._capture()
            self._expect(expected, token)
            target = cli.safe_path(self.root, path)
            holds = s.setdefault('holds', [])
            if release:
                if path not in holds:
                    raise ValueError('该路径没有暂停编辑')
                holds.remove(path)
            elif path not in holds:
                if path not in records and not (target.is_dir() and any(
                        cli.covered(name, path) for name in records)):
                    raise ValueError('请选择已纳入项目的文件或目录')
                holds.append(path)
            else:
                return self.view()
            self._save(s, 'release' if release else 'hold', actor, path)
        return self.view()

    def language(self):
        # UI preferences must not invalidate review tokens or become project history.
        path = self.meta / 'language.json'
        if cli.is_redirect(path) or not path.is_file():
            return None
        try:
            value = json_read(path)
        except (OSError, ValueError):
            return None
        return value if value in ('zh', 'en') else None

    def set_language(self, language):
        if language not in ('zh', 'en') or not (self.meta / 'project.json').is_file():
            raise ValueError('Expected an initialized project and zh or en')
        if self.language() != language:
            json_write(self.meta / 'language.json', language)

    def context(self, path='', intent='routine', confirmed=False):
        view = self.view()
        if not view['configured']:
            raise ValueError('先接入项目')
        state, config, records, token = self._capture()
        self._expect(view['token'], token)
        accepted = self._reference(state)
        if path:
            cli.safe_path(self.root, path)
        advice = next_action(state, config, accepted, path, intent, confirmed)
        changes = view['report']['changes']
        paths = changes['added'] + changes['modified'] + changes['deleted']
        diffs = []
        for path in paths[:30]:
            if not accepted and path not in records:
                # A legacy hash baseline can identify deletions but has no text to diff.
                diffs.append({'path': path, 'diff': None, 'truncated': False})
                continue
            details = self._file_details(path, records, accepted, token)
            diff = details['diff']
            diffs.append({'path': path, 'diff': diff[:4000] if diff is not None else None,
                          'truncated': diff is not None and len(diff) > 4000})
        latest = state['handoffs'][-1] if state['handoffs'] else None
        return {'project': view['config'], 'task': state['task'], 'token': token,
                'accepted': state['accepted'], 'decisions': view['active_decisions'],
                'agreement': view['agreement'],
                'holds': state.get('holds', []), 'next_action': advice,
                'target': {'path': path, 'hash': records.get(path, {}).get('hash')} if path else None,
                'progress': view['current_progress'],
                'unreviewed_changes': changes, 'task_changes': view['task_changes'], 'diffs': diffs,
                'diffs_truncated': len(paths) > 30,
                'recent_reviews': [e for e in state['events'] if e['action'] == 'review'][-5:],
                'latest_handoff': {k: latest[k] for k in ('status', 'note', 'todos', 'changes')} if latest else None,
                'pending': [{k: v for k, v in p.items() if k != 'content'} for p in view['pending']],
                'rule_findings': view['report']['findings'], 'issues': state.get('issues', []),
                'instructions': ('agreement 是该项目的长期协议，task 只描述本轮工作。'
                                 '已确认的首轮方案随 task.agreement 保存。后续约定用 decision 按类别记录。'
                                 '“下次再做”也要现在写入 plan，标明待实现，并记全参数、顺序、范围和条件。'
                                 '交付前检查协议能否独立还原需求，不能只在 next_step 留下功能名。'
                                 'decisions 仅含生效决定，未分类记录不自动视为长期协议。更新时用 supersedes 指向原 id。'
                                 '按 next_action 处理对应工作，避开 holds。修改已有文本用 act --action edit，'
                                 '提交读取时的 expected、path、source_hash、唯一原文 old 和替换内容 new。'
                                 '冲突时重读并保留外部编辑，不要直接覆盖。')}

    def _proposal_target(self, path, config, records):
        target = cli.safe_path(self.root, path)
        if cli.ignored_path(path, cli.DEFAULT_IGNORE + config['ignore']):
            raise ValueError('提案不能写入已忽略的文件或目录')
        if path not in records and target.exists():
            raise ValueError('磁盘上已有该路径，扫描中未找到同名文件；请核对目录或文件名大小写')
        return target

    def edit(self, expected, path, source_hash, old, new):
        """Apply a unique, local text edit based on the assistant's actual read."""
        with locked(self.root):
            state, config, records, token = self._capture()
            self._expect(expected, token)
            target = self._proposal_target(path, config, records)
            accepted = self._reference(state)
            advice = next_action(state, config, accepted, path, 'routine', False)
            if advice['action'] != 'act':
                raise Conflict('暂停该文件的编辑：' + advice['reason'])
            if (state['task'] or {}).get('status') != 'active':
                raise ValueError('请先启动已确认的任务')
            if not any(cli.covered(path, e['path']) for e in config['entries']):
                raise ValueError('目标不在项目地图中')
            info = records.get(path)
            if not info or info['hash'] != source_hash:
                raise Conflict('文件与读取时不一致，请重新读取并保留外部修改')
            text = info['text']
            if text is None or not old or text.count(old) != 1:
                raise Conflict('需要可读取的文本和唯一匹配的原文，请重新读取')
            data = text.replace(old, new, 1).encode('utf-8')
            if text_bytes(data) is None or not data.strip():
                raise ValueError('仅支持非空且不超过 1 MB 的 UTF-8 文本')
            original = target.stat()
            if original.st_nlink != 1:
                raise ValueError('请先核对硬链接文件的其他用途')

            def recheck(staged):
                # Run after staging and fsync. Editors outside ClearProject do not take our lock.
                cli.safe_path(self.root, path)
                current = target.stat()
                if (current.st_ino != original.st_ino or current.st_mode != original.st_mode
                        or current.st_nlink != 1 or cli.digest(target) != source_hash):
                    raise Conflict('写入前文件又有变化，已保留磁盘内容，请重新读取')
                staged.chmod(stat.S_IMODE(original.st_mode) & 0o777)

            if old != new:
                atomic(target, data, before_replace=recheck)
            return {'path': path, 'changed': old != new}

    def propose(self, expected, path, content, reason, actor='ai', base=None,
                based_on_current=False, source_hash=None):
        if not isinstance(content, str) or len(content.encode()) > MAX_TEXT or '\x00' in content:
            raise ValueError('提案仅支持不超过 1 MB 的 UTF-8 文本')
        if not reason.strip():
            raise ValueError('请说明修改理由')
        with locked(self.root):
            s, c, records, token = self._capture()
            self._expect(expected, token)
            self._proposal_target(path, c, records)
            if not s['accepted']:
                raise ValueError('先确认初始状态')
            if path in records and records[path]['text'] is None:
                raise ValueError('二进制或大文件仅支持变化检测，不支持文本覆盖')
            if not any(cli.covered(path, e['path']) for e in c['entries']):
                raise ValueError('先在项目地图登记这个文件或所属目录的用途')
            info = records.get(path)
            current = info['text'] if info else ''
            current_hash = info['hash'] if info else None
            if based_on_current:
                if base is not None or source_hash != current_hash:
                    raise Conflict('候选依据与当前文件不一致，请重新读取差异')
                ref = store_snapshot(self.root, c, records, actor, '保存提案依据')
                original = current
            else:
                if source_hash is not None:
                    raise ValueError('source_hash 需要 based_on_current=true')
                ref = read_snapshot(self.root, base or s['accepted'])
                original = snapshot_text(self.root, ref['files'].get(path))
            if original is None:
                raise ValueError('基准文件没有可用文本历史')
            proposal = {'id': uuid.uuid4().hex, 'path': path, 'content': content, 'base': ref['id'],
                        'current_hash': current_hash, 'overlap': False,
                        'requires_merge': current != original and content != current,
                        'task_basis': self._task_basis(s), 'reason': reason, 'actor': actor,
                        'at': now(), 'status': 'pending'}
            s['proposals'].append(proposal)
            self._save(s, 'propose', actor, reason, proposal=proposal['id'])
        return self.view()

    @staticmethod
    def _task_basis(state):
        task = state['task']
        basis = {key: task[key] for key in ('id', 'title', 'goal', 'criteria')} if task else {}
        # Preserve legacy receipts on upgrade until the next change of agreement.
        if 'decision_revision' in state:
            basis['decision_revision'] = state['decision_revision']
        return fingerprint(basis) if basis else None

    def proposal(self, proposal_id):
        state, config, records, token = self._capture()
        p = next((x for x in state['proposals'] if x['id'] == proposal_id), None)
        if p is None:
            raise ValueError('提案不存在')
        path = p['path']
        cli.safe_path(self.root, path)
        ref = read_snapshot(self.root, p['base'])
        info = records.get(path)
        current = info['text'] if info else ''
        old_task = 'task_basis' in p and p['task_basis'] != self._task_basis(state)
        previous = self._reference(state)
        protected = config['protected'] + (previous['config']['protected'] if previous else [])
        return {**p, 'token': token, 'original': snapshot_text(self.root, ref['files'].get(path)),
                'current': current, 'goal_changed': old_task,
                'file_changed': (info['hash'] if info else None) != p['current_hash'],
                'protected': any(cli.covered(path, entry) for entry in protected),
                'diff': ''.join(difflib.unified_diff((current or '').splitlines(True), p['content'].splitlines(True),
                                                    fromfile='当前/' + path, tofile='提案/' + path))[:200000]}

    def resolve(self, expected, proposal_id, choice, note, content=None, allow_protected=False):
        if choice not in ('keep', 'apply', 'merge') or not note.strip():
            raise ValueError('请选择保留、应用或合并，并填写处理原因')
        with locked(self.root):
            s, c, records, token = self._capture()
            self._expect(expected, token)
            p = next((x for x in s['proposals'] if x['id'] == proposal_id and x['status'] == 'pending'), None)
            if p is None:
                raise ValueError('提案不存在或已处理')
            path = p['path']
            if choice != 'keep':
                if any(cli.covered(path, entry) for entry in s.get('holds', [])):
                    raise Conflict('该路径正在人工编辑，请稍后再试')
                if 'task_basis' in p and p['task_basis'] != self._task_basis(s):
                    raise Conflict('任务目标或要求已改变，请保留当前文件并让 AI 重新提案')
                self._proposal_target(path, c, records)
                if not any(cli.covered(path, e['path']) for e in c['entries']):
                    raise ValueError('目标已不在当前项目地图中，请先确认用途')
                if path in records and records[path]['text'] is None:
                    raise ValueError('当前文件已成为二进制或大文件，不能以文本提案覆盖')
                current_hash = records[path]['hash'] if path in records else None
                if choice == 'apply' and current_hash != p['current_hash']:
                    raise Conflict('提案之后文件又发生变化；请重新比较并提交合并内容')
                if choice == 'apply' and (p['overlap'] or p['requires_merge']):
                    raise ValueError('当前内容已偏离提案基准，请明确合并内容或保留当前版本，防止覆盖人的修改')
                prior_protected = self._reference(s)['config']['protected']
                if any(cli.covered(path, x) for x in c['protected'] + prior_protected) and not allow_protected:
                    raise ValueError('这是受保护内容，需明确授权 allow_protected=true')
                value = content if choice == 'merge' else p['content']
                if not isinstance(value, str) or len(value.encode()) > MAX_TEXT or '\x00' in value:
                    raise ValueError('请输入不超过 1 MB 的合并文本')
                before = store_snapshot(self.root, c, records, 'unknown', '保存应用提案前的实际内容')
                _, config2, records2, token2 = self._capture()
                self._expect(token, token2)
                target = self._proposal_target(path, config2, records2)
                atomic(target, value.encode())
                p['before'] = before['id']
            p.update(status='resolved', choice=choice, resolution=note, resolved_at=now())
            s['verification'] = None
            self._save(s, 'resolve', 'human', note, proposal=proposal_id, choice=choice)
        return self.view()

    def history(self):
        state = self._state()
        committed = {event.get('reference') for event in state['events']}
        records = [json_read(p) for p in (self.meta / 'history/revisions').glob('*.json')]
        # Interrupted writes can leave immutable snapshots without a state receipt.
        records = [ref for ref in records if not ref.get('kind') or ref['id'] in committed]
        return sorted(records, key=lambda ref: (ref['at'], ref.get('sequence', -1), ref['id']), reverse=True)

    def restore_proposal(self, expected, path, ref, reason):
        snapshot = read_snapshot(self.root, ref)
        if path not in snapshot['files']:
            raise ValueError('这个历史状态中没有该文件')
        text = snapshot_text(self.root, snapshot['files'][path])
        if text is None:
            raise ValueError('此文件只保存了指纹，没有文本恢复内容')
        return self.propose(expected, path, text, reason, actor='human')

    def verify(self, expected, allow_exec=False):
        if not allow_exec:
            raise ValueError('先审核命令，再显式允许执行 allow_exec=true')
        from .verification import execute
        with locked(self.root):
            s, c, records, token = self._capture()
            self._expect(expected, token)
            if not c['reviewed'] or not c['verify']:
                raise ValueError('先审核地图并配置验证命令')
            result = execute(c['verify'], self.root)
            _, c2, after, token2 = self._capture()
            if c2 != c:
                result['passed'] = False
                result['error'] = '验证过程修改了配置，请重新审核'
            result.update(at=now(), fingerprint=fingerprint({'config': c2, 'files': hashes(after)}))
            s['verification'] = result
            self._save(s, 'verify', 'human', '执行已审核的项目验证', passed=result['passed'])
        return self.view()

    def deliver(self, expected, note, status='done', todos=None, completed_criteria=None,
                manual_verification='', acknowledge=False):
        if status not in ('done', 'blocked') or not note.strip():
            raise ValueError('请选择完成或待处理，并说明本次交付')
        todos = todos or []
        if not isinstance(todos, list) or not all(isinstance(x, str) and x.strip() for x in todos):
            raise ValueError('待办必须是非空文本列表')
        with locked(self.root):
            s, c, records, token = self._capture()
            self._expect(expected, token)
            if not s['task'] or s['task']['status'] != 'active':
                raise ValueError('先开始一个任务')
            accepted = self._reference(s)
            report = self._report(c, records, accepted)
            if status == 'done':
                if any(x['status'] == 'open' for x in s.get('issues', [])):
                    raise ValueError('还有未解决的待确认事项')
                if not accepted or c != accepted['config'] or changed(change_set(hashes(accepted['files']), hashes(records))):
                    raise ValueError('还有未确认的文件或配置变化，请审阅后再交付')
                if any(p['status'] == 'pending' for p in s['proposals']):
                    raise ValueError('还有待处理提案')
                if not report['passed']:
                    raise ValueError('规则检查存在错误，不能标记完成')
                if report['findings'] and not acknowledge:
                    raise ValueError('先阅读并确认规则警告')
                expected_criteria = list(range(len(s['task']['criteria'])))
                if completed_criteria != expected_criteria or any(type(x) is not int for x in completed_criteria):
                    raise ValueError('请逐项核对当前任务的全部完成标准')
                if c['verify']:
                    verify = s['verification']
                    if not verify or not verify['passed'] or verify['fingerprint'] != fingerprint({'config': c, 'files': hashes(records)}):
                        raise ValueError('业务验证未通过或已过期，请重新执行')
                elif not manual_verification.strip():
                    raise ValueError('没有自动验证命令，请记录实际人工核验方法与结果')
            elif not todos:
                raise ValueError('待处理交付需要说明下一步')
            start = read_snapshot(self.root, s['task']['start'])
            receipt = {'id': uuid.uuid4().hex, 'at': now(), 'task': copy.deepcopy(s['task']),
                       'status': status, 'note': note, 'todos': todos, 'accepted': s['accepted'],
                       'changes': change_set(hashes(start['files']), hashes(records)), 'report': report,
                       'verification': copy.deepcopy(s['verification']), 'manual_verification': manual_verification,
                       'completed_criteria': completed_criteria or []}
            receipt['task']['status'] = status
            s['task']['status'] = status
            s['handoffs'].append(receipt)
            self._save(s, 'handoff', 'human', note, receipt=receipt['id'], status=status)
            json_write(self.meta / 'LATEST.json', receipt)
            from .hub import render
            atomic(self.meta / 'INDEX.html', render(self.root, c, report, note).encode())
        return self.view()

    def update_task(self, expected, title, goal, criteria, actor='human'):
        if not title.strip() or not goal.strip() or not criteria or not all(isinstance(x, str) and x.strip() for x in criteria):
            raise ValueError('请填写任务标题、目标和完成标准')
        with locked(self.root):
            s, c, records, token = self._capture()
            self._expect(expected, token)
            if not s['task'] or s['task']['status'] == 'done':
                raise ValueError('没有可修改的当前任务，请新建')
            before = copy.deepcopy(s['task'])
            for proposal in s['proposals']:
                if proposal['status'] == 'pending':
                    proposal.setdefault('task_basis', self._task_basis(s))
            s['task'].update(title=title, goal=goal, criteria=criteria)
            s['verification'] = None
            self._save(s, 'update_task', actor, '共同更新任务目标与完成标准', before=before, task=s['task'])
        return self.view()

    def issue(self, expected, text='', issue_id='', resolution=''):
        with locked(self.root):
            s, c, records, token = self._capture()
            self._expect(expected, token)
            s.setdefault('issues', [])
            if issue_id:
                item = next((x for x in s['issues'] if x['id'] == issue_id and x['status'] == 'open'), None)
                if not item or not resolution.strip():
                    raise ValueError('请选择待确认事项并说明最终决定')
                item.update(status='resolved', resolution=resolution, resolved_at=now())
                note = resolution
            else:
                if not text.strip():
                    raise ValueError('待确认问题不能为空')
                s['issues'].append({'id': uuid.uuid4().hex, 'text': text, 'status': 'open', 'at': now(),
                                    'task': s['task']['id'] if s['task'] else None})
                note = text
            self._save(s, 'issue', 'human', note)
        return self.view()
