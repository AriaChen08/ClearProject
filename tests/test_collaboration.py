import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from clearproject.demo import create_demo
from clearproject.service import act
from clearproject.storage import Conflict, MAX_TEXT, read_snapshot, snapshot_text
from clearproject.workspace import Workspace


class CollaborationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = create_demo(Path(self.temp.name) / 'practice')
        self.ws = Workspace(self.root)
        c = self.ws.view()['config']
        c['reviewed'] = True
        self.ws.configure(c, self.token())
        self.ws.review(self.token(), '人工核对初始来源与正文', acknowledge=True)

    def token(self):
        return self.ws.view()['token']

    def task(self):
        self.ws.task(self.token(), '共同修改报告', '保留人的补充并增加统计解释', ['保留人工说明', '分析核对通过'])
        self.ws.begin(self.token(), 'ai')

    def test_linked_cli_first_task_saves_agreement_atomically(self):
        data = dict(expected=self.token(), title='首轮', goal='生成报告', criteria=['打开报告'], actor='ai')
        with self.assertRaisesRegex(ValueError, '先给用户方案'):
            act(self.root, 'task', dict(data, agreement={'goal': '分析', 'plan': '比较'}), local=True)
        data['confirmation'] = 'approved'
        for invalid in (None, {'goal': '分析'}, {'goal': '分析', 'plan': ['比较'], 'boundary': [123]},
                        {'goal': ['甲', '乙'], 'plan': ['比较']}, {'goal': '分析', 'plan': '比较', 'fake': 'x'}):
            payload = dict(data, agreement=invalid) if invalid is not None else data
            with self.assertRaises(ValueError):
                act(self.root, 'task', payload, local=True)
            self.assertIsNone(self.ws.context()['task'])
            self.assertEqual(self.ws.context()['decisions'], [])
            self.assertEqual(self.token(), data['expected'])
        agreement = dict(goal='分析学习空间', plan=['比较三个地点', '比较三个地点'], boundary=['保留原表'],
                         acceptance=['样本数正确'])
        saved = act(self.root, 'task', dict(data, agreement=agreement), local=True)
        task = saved['state']['task']
        self.assertEqual(len(saved['active_decisions']), 4)
        self.assertTrue(all(d['task'] == task['id'] and d['actor'] == 'ai' for d in saved['active_decisions']))
        self.ws.begin(self.token())
        self.ws.update_task(self.token(), '小修', '调整字号', ['标题可读'])
        self.assertEqual(Workspace(self.root).context()['agreement'], saved['agreement'])

    def test_cli_continuation_requires_assistant_check_and_retains_pending_details(self):
        act(self.root, 'task', dict(expected=self.token(), title='报告', goal='整理结果', criteria=['可读'],
            agreement={'goal': '比较学习空间', 'plan': ['展示均值']}, confirmation='approved'), local=True)
        self.ws.begin(self.token())
        def complete(summary, **kwargs):
            return act(self.root, 'progress', dict(expected=self.token(), summary=summary, phase='ready', **kwargs),
                       local=True)
        complete('首轮')
        complete('首轮')  # receipt retry
        with self.assertRaisesRegex(ValueError, 'agreement_checked'):
            complete('修改')
        self.ws.decision(self.token(), '待实现：按上午 9 时起的记录筛选', actor='ai', kind='plan')
        complete('修改', agreement_checked=True)
        complete('修改', agreement_checked=True)
        restored = Workspace(self.root)
        self.assertIn('上午 9 时', restored.context()['agreement']['plan'][-1]['text'])
        self.assertEqual(len([r for r in restored.history() if r.get('kind') == 'round']), 2)

    def test_cli_reuses_existing_agreement(self):
        self.ws.decision(self.token(), '分析访问量', kind='goal')
        data = dict(expected=self.token(), title='任务', goal='表格', criteria=['可读'], confirmation='existing')
        with self.assertRaises(Conflict):
            act(self.root, 'task', dict(data, agreement={'goal': '替代', 'plan': '比较'}), local=True)
        saved = act(self.root, 'task', dict(data, agreement={'plan': ['按月比较']}), local=True)
        self.assertEqual(saved['agreement']['goal'][0]['text'], '分析访问量')
        self.assertEqual(saved['agreement']['plan'][0]['text'], '按月比较')

    def test_project_agreement_is_independent_from_round_and_other_roots(self):
        self.task()
        self.ws.decision(self.token(), '本轮只改按钮')
        self.assertFalse(any(self.ws.context()['agreement'].values()))
        for kind, text in [('goal', '离线刷题'), ('plan', '本地存储'), ('boundary', '保留笔记'),
                           ('acceptance', '刷新保留进度')]:
            act(self.root, 'decision', {'expected': self.token(), 'kind': kind, 'text': text})
        agreement = self.ws.context()['agreement']
        self.assertEqual(agreement['goal'][0]['text'], '离线刷题')
        self.ws.update_task(self.token(), '改色', '更新按钮配色', ['蓝色'])
        self.ws.progress(self.token(), 'ready', '已更新配色')
        self.assertEqual(Workspace(self.root).context()['agreement'], agreement)
        other = Workspace(create_demo(Path(self.temp.name) / 'other', ready=True))
        self.assertNotIn('离线刷题', str(other.context()['agreement']))
        self.assertEqual(self.ws.view()['agreement'], agreement)

    def test_agreement_replacement_preserves_kind_and_history(self):
        self.ws.decision(self.token(), '原始描述')
        old_id = self.ws.context()['decisions'][0]['id']
        v = self.ws.decision(self.token(), '目标 A', kind='goal', supersedes=old_id)
        goal = v['agreement']['goal'][0]
        with self.assertRaises(Conflict):
            self.ws.decision(self.token(), '目标 B', kind='goal')
        with self.assertRaises(ValueError):
            self.ws.decision(self.token(), '偷换类别', kind='plan', supersedes=goal['id'])
        with self.assertRaises(ValueError):
            self.ws.decision(self.token(), '其他', kind='invalid')
        v = self.ws.decision(self.token(), '目标 B', supersedes=goal['id'])
        self.assertEqual([x['text'] for x in v['agreement']['goal']], ['目标 B'])
        self.assertEqual(len(v['state']['decisions']), 3)

    def test_route_by_scope_and_authorization(self):
        self.task()
        def action(**kw):
            return self.ws.context(**kw)['next_action']['action']
        self.assertEqual(action(path='report.md'), 'act')
        for intent in ('plan', 'destructive', 'external'):
            self.assertEqual(action(intent=intent), 'communicate')
            self.assertEqual(action(intent=intent, confirmed=True), 'act')
        self.assertEqual(action(intent='unclear', confirmed=True), 'communicate')
        self.assertEqual(action(path='data/usage.csv', confirmed=True), 'communicate')
        self.ws.issue(self.token(), text='统计口径待定')
        self.assertEqual(action(), 'communicate')

    def test_pause_one_path_and_continue_another_across_sessions(self):
        self.task()
        self.ws.hold(self.token(), 'results')
        second = Workspace(self.root)
        self.assertEqual(second.context(path='results/summary.json')['next_action']['action'], 'wait')
        self.assertEqual(second.context(path='report.md')['next_action']['action'], 'act')
        h = second.file('results/summary.json')
        with self.assertRaisesRegex(Conflict, 'human_editing'):
            second.edit(h['token'], h['path'], h['hash'], '18', '42')
        second.hold(self.token(), 'results', release=True)
        self.assertEqual(self.ws.context(path=h['path'])['next_action']['action'], 'act')

    def test_guarded_edit_preserves_later_human_content_and_mode(self):
        self.task()
        target = self.root / 'report.md'
        target.chmod(0o755)
        mode = target.stat().st_mode
        first = self.ws.file(target.name)
        target.write_bytes(target.read_bytes() + '手写笔记'.encode())
        for token in (first['token'], self.token()):
            with self.assertRaises(Conflict):
                self.ws.edit(token, target.name, first['hash'], '18', '18.0')
        latest = self.ws.file(target.name)
        payload = dict(expected=latest['token'], path=target.name, source_hash=latest['hash'],
                       old='18', new='18.0')
        with self.assertRaises(ValueError):
            act(self.root, 'edit', payload)
        act(self.root, 'edit', payload, local=True)
        self.assertEqual(target.read_bytes(), latest['current'].replace('18', '18.0').encode())
        self.assertEqual(target.stat().st_mode, mode)

    def test_paused_file_cannot_be_overwritten_through_a_proposal(self):
        self.task()
        view = self.ws.propose(self.token(), 'report.md', '替换内容', '测试暂停')
        proposal = view['pending'][0]['id']
        self.ws.hold(self.token(), 'report.md')
        for mode in ('apply', 'merge'):
            with self.assertRaisesRegex(Conflict, '人工编辑'):
                self.ws.resolve(self.token(), proposal, mode, '测试暂停', content='合并')
        self.ws.resolve(self.token(), proposal, 'keep', '保留原文件')

    def test_upgrading_legacy_decisions_keeps_existing_progress(self):
        from clearproject.storage import json_write
        self.task()
        self.ws.progress(self.token(), 'ready', '旧版结果')
        state = self.ws._state()
        state['decisions'] = [{'id': 'legacy', 'text': '原约定'}]
        json_write(self.root / '.clearproject/collaboration.json', state)
        self.assertEqual(self.ws.context()['progress']['summary'], '旧版结果')
        self.ws.decision(self.token(), '新约定', supersedes='legacy')
        self.assertIsNone(self.ws.context()['progress'])
        self.assertEqual([d['text'] for d in self.ws.context()['decisions']], ['新约定'])

    def test_edit_catches_changes_during_staging(self):
        self.task()
        from clearproject.storage import atomic
        target = self.root / 'report.md'
        first = self.ws.file(target.name)
        def racing_write(path, data, **kw):
            path.write_bytes(b'human edit')
            atomic(path, data, **kw)
        with patch('clearproject.workspace.atomic', side_effect=racing_write):
            with self.assertRaises(Conflict):
                self.ws.edit(first['token'], target.name, first['hash'], '18', '18.0')
        self.assertEqual(target.read_bytes(), b'human edit')
        self.assertFalse(list(self.root.glob('.write-*')))

    def test_edit_rejects_ambiguous_protected_and_binary_targets(self):
        self.task()
        (self.root / 'results/test.bin').write_bytes(b'x\x00y')
        for path, snippet in [('report.md', '#'), ('report.md', ''), ('data/usage.csv', '12'),
                              ('results/test.bin', 'x')]:
            before = self.ws.file(path)
            with self.assertRaises(ValueError):
                self.ws.edit(before['token'], path, before['hash'], snippet, 'x')
            self.assertEqual(self.ws.file(path)['hash'], before['hash'])

    def test_decisions_supersede_only_named_item_and_invalidate_stale_work(self):
        self.task()
        self.ws.decision(self.token(), '保留人工说明')
        self.ws.decision(self.token(), '16–19')
        prior = self.ws.context()['decisions'][-1]['id']
        self.ws.progress(self.token(), 'ready', '已按原时段完成')
        self.assertIn(prior, self.ws.history()[0]['decisions'])
        before = self.ws.verify(self.token(), allow_exec=True)
        self.assertTrue(before['verification_current'])
        p = self.ws.propose(self.token(), 'report.md', '16–19', '旧时段')['pending'][0]
        v = act(self.root, 'decision', dict(expected=self.token(), text='17–20', supersedes=prior))
        self.assertFalse(v['verification_current'])
        self.assertIsNone(v['current_progress'])
        self.assertTrue(v['pending'][0]['goal_changed'])
        with self.assertRaises(Conflict):
            self.ws.resolve(self.token(), p['id'], 'apply', '旧方案')
        with self.assertRaises(Conflict):
            self.ws.decision(self.token(), '过期分支', supersedes=prior)
        self.ws.decision(self.token(), '18–21', supersedes=v['active_decisions'][-1]['id'])
        live = Workspace(self.root).context()['decisions']
        self.assertEqual([x['text'] for x in live], ['保留人工说明', '18–21'])
        self.assertEqual(len(self.ws.view()['state']['decisions']), 4)

    def test_round_history_preserves_each_result_and_deduplicates_retries(self):
        self.task()
        accepted = self.ws.view()['state']['accepted']
        baseline = (self.root / '.clearproject/baseline.json').read_bytes()
        path = self.root / 'report.md'
        first_text = path.read_text(encoding='utf-8') + '\n第一轮结果\n'
        self.ws.progress(self.token(), 'working', '第一轮开始')
        path.write_text(first_text, encoding='utf-8')
        view = self.ws.progress(self.token(), 'ready', '第一轮完成', checks='读回结果已核对')
        first = view['state']['progress']['reference']
        count = len(self.ws.history())
        self.ws.progress(self.token(), 'ready', '第一轮完成', checks='读回结果已核对')
        self.assertEqual(len(self.ws.history()), count)
        self.assertEqual(self.ws.view()['state']['accepted'], accepted)
        self.assertEqual((self.root / '.clearproject/baseline.json').read_bytes(), baseline)
        self.ws.progress(self.token(), 'working', '第二轮开始')
        second_text = first_text + '\n人的补充与第二轮结果\n'
        path.write_text(second_text, encoding='utf-8')
        (self.root / 'new.txt').write_text('新增内容', encoding='utf-8')
        view = self.ws.progress(self.token(), 'ready', '第二轮完成')
        second = view['state']['progress']['reference']
        comparison = self.ws.file('report.md', first, second)
        self.assertEqual(comparison['previous'], first_text)
        self.assertEqual(comparison['current'], second_text)
        path.write_text(second_text + '\n后来人的修改\n', encoding='utf-8')
        self.assertEqual(self.ws.file('report.md', first, second)['current'], second_text)
        manual = self.ws.checkpoint(self.token(), '保留人的修改')['state']['latest_checkpoint']
        self.assertEqual(self.ws.view()['state']['accepted'], accepted)
        objects = set((self.root / '.clearproject/history/objects').iterdir())
        self.ws.checkpoint(self.token(), '同内容再次留存')
        self.assertEqual(set((self.root / '.clearproject/history/objects').iterdir()), objects)
        self.ws.progress(self.token(), 'working', '删除测试')
        (self.root / 'new.txt').unlink()
        view = self.ws.progress(self.token(), 'ready', '第三轮完成')
        third = view['state']['progress']['reference']
        self.assertIn('new.txt', self.ws.history()[0]['changes']['deleted'])
        deleted = self.ws.file('new.txt', manual, third)
        self.assertTrue(deleted['deleted'])
        self.assertIn('-新增内容', deleted['diff'])
        self.assertIn('后来人的修改', path.read_text(encoding='utf-8'))

    def test_failed_round_capture_is_not_published_and_retry_succeeds(self):
        self.task()
        before = self.ws.history()
        real_capture = self.ws._capture
        calls = []

        def conflicting_capture():
            calls.append(True)
            state, config, records, token = real_capture()
            return state, config, records, 'concurrent-change' if len(calls) == 2 else token

        token = self.token()
        with patch.object(self.ws, '_capture', side_effect=conflicting_capture):
            with self.assertRaises(Conflict):
                self.ws.progress(token, 'ready', '冲突时不能发布完成记录')
        self.assertEqual(self.ws.history(), before)
        result = self.ws.progress(self.token(), 'ready', '重试成功')
        self.assertIsNotNone(result['state']['progress']['reference'])
        self.assertEqual(len(self.ws.history()), len(before) + 1)

    def test_first_round_still_compares_to_start_after_intermediate_review(self):
        self.task()
        start = self.ws.context()['task']['start']
        (self.root / 'summary.txt').write_text('第一轮', encoding='utf-8')
        self.ws.review(self.token(), '已经核对新增文件', acknowledge=True)
        self.ws.progress(self.token(), 'ready', '记录首轮')
        first = next(r for r in self.ws.history() if r.get('kind') == 'round')
        self.assertEqual(first['parent'], start)
        self.assertEqual(first['changes']['added'], ['summary.txt'])
        self.ws.checkpoint(self.token(), '人工留存')
        manual = self.ws.view()['state']['latest_checkpoint']
        (self.root / 'summary.txt').write_text('第二轮', encoding='utf-8')
        self.ws.progress(self.token(), 'ready', '记录次轮')
        second = next(r for r in self.ws.history() if r.get('kind') == 'round')
        self.assertEqual(second['parent'], manual)
        self.assertEqual(second['changes']['modified'], ['summary.txt'])

    def test_manual_checkpoint_handles_old_state_and_binary_files(self):
        state = self.ws._state()
        state.pop('latest_checkpoint', None)
        from clearproject.storage import json_write
        json_write(self.root / '.clearproject/collaboration.json', state)
        (self.root / 'picture.bin').write_bytes(b'\0binary')
        result = act(self.root, 'checkpoint', {'expected': self.token(), 'note': '手动保存'})
        ref = self.ws.history()[0]
        self.assertEqual(ref['id'], result['state']['latest_checkpoint'])
        self.assertEqual(ref['kind'], 'manual')
        self.assertFalse(ref['files']['picture.bin']['text_available'])
        self.assertNotIn('blob', ref['files']['picture.bin'])
        self.assertIsNone(self.ws.file('picture.bin', to=ref['id'])['diff'])
        with self.assertRaises(Conflict):
            self.ws.checkpoint('stale', '拒绝旧令牌')

    def test_human_ai_merge_and_delivery_preserves_human_content(self):
        self.task()
        original = (self.root / 'report.md').read_text(encoding='utf-8')
        human = original + '\n人工确认：仅用于教学，不代表实际空间结论。\n'
        (self.root / 'report.md').write_text(human, encoding='utf-8')
        context = self.ws.context()
        self.assertIn('report.md', context['unreviewed_changes']['modified'])
        self.assertIn('人工确认', context['diffs'][0]['diff'])
        self.ws.propose(self.token(), 'report.md', original + '\nAI 增加了分析说明。\n', '增加说明', base=context['task']['start'])
        p = self.ws.view()['pending'][0]
        self.assertTrue(p['requires_merge'])
        with self.assertRaises(ValueError):
            self.ws.resolve(self.token(), p['id'], 'apply', '试图覆盖')
        merged = human + '\nAI 增加了分析说明。\n'
        self.ws.resolve(self.token(), p['id'], 'merge', '保留人工说明并合并新增解释', content=merged)
        self.ws.review(self.token(), '共同确认合并结果')
        self.ws.verify(self.token(), True)
        result = self.ws.deliver(self.token(), '保留人工说明并补充解释', completed_criteria=[0, 1])
        self.assertEqual((self.root / 'report.md').read_text(encoding='utf-8'), merged)
        self.assertEqual(result['state']['task']['status'], 'done')
        receipt = json.loads((self.root / '.clearproject/LATEST.json').read_text(encoding='utf-8'))
        self.assertIn('report.md', receipt['changes']['modified'])
        self.assertTrue(receipt['verification']['passed'])
        self.assertIn('report.md', self.ws.context()['task_changes']['modified'])
        self.assertEqual(self.ws.context()['latest_handoff']['status'], 'done')

    def test_proposal_based_on_current_edit_can_be_applied_without_manual_merge(self):
        self.task()
        path = self.root / 'report.md'
        current = path.read_text(encoding='utf-8') + '\n人工限定：保留这句话。\n'
        path.write_text(current, encoding='utf-8')
        f = self.ws.file('report.md')
        candidate = current + '\nAI 补充。\n'
        with self.assertRaises(Conflict):
            self.ws.propose(f['token'], 'report.md', candidate, '补充', based_on_current=True,
                            source_hash='not-the-file')
        result = self.ws.propose(f['token'], 'report.md', candidate, '补充', based_on_current=True,
                                 source_hash=f['hash'])
        p = self.ws.proposal(result['pending'][0]['id'])
        self.assertFalse(p['requires_merge'])
        self.assertFalse(p['file_changed'])
        self.assertEqual(path.read_text(encoding='utf-8'), current)
        self.ws.resolve(p['token'], p['id'], 'apply', '采用')
        self.assertEqual(path.read_text(encoding='utf-8'), candidate)

    def test_goal_changes_block_existing_candidates(self):
        self.task()
        p = self.ws.propose(self.token(), 'report.md', 'old plan', '原目标提案')['pending'][0]
        self.ws.update_task(self.token(), '新目标', '新要求', ['新标准'])
        details = self.ws.proposal(p['id'])
        self.assertTrue(details['goal_changed'])
        for choice in ('apply', 'merge'):
            with self.assertRaisesRegex(Conflict, '目标'):
                self.ws.resolve(self.token(), p['id'], choice, '旧提案', content='merged')
        self.ws.resolve(self.token(), p['id'], 'keep', '保留')
        self.assertEqual(self.ws.context()['task']['goal'], '新要求')

    def test_link_preserves_existing_project_instructions_and_is_idempotent(self):
        guide = self.root / 'AGENTS.md'
        original = b'# Existing rules\r\nPreserve existing project instructions.\r\n'
        guide.write_bytes(original)
        self.ws.link_codex(self.token())
        content = guide.read_bytes()
        self.assertTrue(content.startswith(original))
        self.assertIn(b'.clearproject/AGENT.md', content)
        self.assertIn(b'.clearproject/collaboration.json',
                      (self.root / '.clearproject/AGENT.md').read_bytes())
        stable_token = self.token()
        self.ws.link_codex(stable_token)
        self.assertEqual(guide.read_bytes(), content)
        self.assertEqual(self.token(), stable_token)

    def test_installed_skill_can_locate_the_tool_from_a_different_project(self):
        from clearproject.commands import install_skill

        destination = Path(self.temp.name) / 'installed-skills'
        install_skill(destination)
        installed = destination / 'clearproject'
        binding = installed / 'local-install.json'
        original = binding.read_text(encoding='utf-8')
        argv = json.loads(original)['argv']
        result = subprocess.run(
            [*argv, 'status', '--root', str(self.root)], cwd=self.root,
            check=True, capture_output=True, encoding='utf-8')
        self.assertTrue(json.loads(result.stdout)['configured'])
        with self.assertRaisesRegex(ValueError, '不覆盖'):
            install_skill(destination)
        self.assertEqual(binding.read_text(encoding='utf-8'), original)

    def test_agent_entry_points_share_current_state_and_preserve_rules(self):
        self.task()
        original = self.root / 'CLAUDE.md'
        original.write_bytes(b'# Existing Claude rules\n')
        for assistant, entry in (('claude', 'CLAUDE.md'), ('gemini', 'GEMINI.md'), ('agents', 'AGENTS.md')):
            response = act(self.root, 'link-agent', {'assistant': assistant, 'expected': self.token()})
            self.assertTrue(response['assistants'][assistant]['ready'])
            self.assertIn('.clearproject/AGENT.md', (self.root / entry).read_text(encoding='utf-8'))
        self.assertTrue(original.read_bytes().startswith(b'# Existing Claude rules\n'))
        self.ws.update_task(self.token(), '接续任务', '所有助手读取同一个新目标', ['核对目标'])
        self.assertEqual(self.ws.context()['task']['goal'], '所有助手读取同一个新目标')
        self.assertTrue(all(x['ready'] for x in self.ws.view()['assistants'].values()))

    def test_stale_review_rejects_external_edit_and_old_metadata(self):
        token = self.token()
        prior = self.ws.view()['state']['accepted']
        (self.root / 'report.md').write_text('new human content')
        with self.assertRaises(Conflict):
            self.ws.review(token, 'old view')
        self.assertEqual(self.ws.view()['state']['accepted'], prior)
        token = self.token()
        self.ws.decision(token, '采用横向布局')
        with self.assertRaises(Conflict):
            self.ws.decision(token, '旧窗口决定')

    def test_begin_requires_acknowledging_external_edits(self):
        self.ws.task(self.token(), '接续', '继续报告', ['保留现状'])
        (self.root / 'report.md').write_text('person edited this directly')
        with self.assertRaisesRegex(ValueError, '外部修改'):
            self.ws.begin(self.token())
        self.ws.review(self.token(), '确认人的直接修改')
        self.ws.begin(self.token())
        self.assertEqual(self.ws.context()['task']['status'], 'active')
        self.assertIn('report.md', self.ws.context()['task_changes']['modified'])

    def test_old_candidate_cannot_erase_nonoverlapping_human_edits(self):
        (self.root / 'report.md').write_text('one\ntwo\nthree\n')
        self.ws.review(self.token(), '基准')
        base = self.ws.view()['state']['accepted']
        (self.root / 'report.md').write_text('HUMAN\ntwo\nthree\n')
        self.ws.propose(self.token(), 'report.md', 'one\ntwo\nAI\n', '改第三行', base=base)
        p = self.ws.view()['pending'][0]
        with self.assertRaises(ValueError):
            self.ws.resolve(self.token(), p['id'], 'apply', '未合并')
        self.assertTrue((self.root / 'report.md').read_text(encoding='utf-8').startswith('HUMAN'))

    def test_proposal_requires_explicit_apply_and_detects_later_edits(self):
        original = (self.root / 'report.md').read_bytes()
        self.ws.propose(self.token(), 'report.md', 'candidate', '新提案')
        p = self.ws.view()['pending'][0]
        self.assertEqual((self.root / 'report.md').read_bytes(), original)
        with self.assertRaisesRegex(ValueError, '提案'):
            self.ws.review(self.token(), '试图跳过')
        (self.root / 'report.md').write_text('newer human work')
        with self.assertRaises(Conflict):
            self.ws.resolve(self.token(), p['id'], 'apply', '应用')
        self.ws.resolve(self.token(), p['id'], 'keep', '保留当前')
        self.assertEqual((self.root / 'report.md').read_text(encoding='utf-8'), 'newer human work')

    def test_protected_file_requires_authorization_even_if_config_removed_it(self):
        c = self.ws.view()['config']
        c['protected'] = []
        self.ws.configure(c, self.token())
        self.ws.propose(self.token(), 'data/usage.csv', 'space,visits\nLibrary,30\n', '修正教学数据')
        p = self.ws.view()['pending'][0]
        with self.assertRaisesRegex(ValueError, '受保护'):
            self.ws.resolve(self.token(), p['id'], 'apply', '没有授权')
        self.ws.resolve(self.token(), p['id'], 'apply', '明确授权数据修正', allow_protected=True)
        with self.assertRaises(ValueError):
            self.ws.review(self.token(), '未授权确认', acknowledge=True)
        self.ws.review(self.token(), '核对授权范围', allow_protected=True, acknowledge=True)

    def test_failed_and_stale_verification_cannot_complete(self):
        c = self.ws.view()['config']
        c['verify'] = [[sys.executable, '-c', 'raise SystemExit(7)']]
        self.ws.configure(c, self.token())
        self.ws.review(self.token(), '审核失败场景')
        self.task()
        self.ws.verify(self.token(), True)
        with self.assertRaisesRegex(ValueError, '验证'):
            self.ws.deliver(self.token(), '不能完成', completed_criteria=[0, 1])
        c = self.ws.view()['config']
        c['verify'] = [[sys.executable, '-c', "print('verified')"]]
        self.ws.configure(c, self.token())
        self.ws.review(self.token(), '审核命令')
        self.ws.verify(self.token(), True)
        (self.root / 'report.md').write_text('changed after verification')
        self.ws.review(self.token(), '确认后续变化')
        with self.assertRaisesRegex(ValueError, '验证'):
            self.ws.deliver(self.token(), '旧验证不能完成', completed_criteria=[0, 1])

    def test_issue_and_criteria_gates_and_blocked_handoff(self):
        self.task()
        self.ws.verify(self.token(), True)
        with self.assertRaisesRegex(ValueError, '完成标准'):
            self.ws.deliver(self.token(), '未核对全部', completed_criteria=[0])
        self.ws.issue(self.token(), text='结论需要讨论')
        with self.assertRaisesRegex(ValueError, '待确认'):
            self.ws.deliver(self.token(), '不能完成', completed_criteria=[0, 1])
        issue = self.ws.view()['state']['issues'][0]
        self.ws.issue(self.token(), issue_id=issue['id'], resolution='等待额外数据')
        self.ws.deliver(self.token(), '等待后续', status='blocked', todos=['补充数据'])
        receipt = json.loads((self.root / '.clearproject/LATEST.json').read_text(encoding='utf-8'))
        self.assertEqual(receipt['status'], 'blocked')

    def test_progress_distinguishes_saved_work_from_formal_delivery(self):
        self.ws.task(self.token(), '补充报告', '记录实际进度', ['检查原文'])
        report = self.root / 'report.md'
        report.write_text('用户刚改过。', encoding='utf-8')
        start = self.ws.progress(self.token(), 'working', '根据当前文件开始')
        self.assertEqual(start['state']['task']['status'], 'active')
        self.assertIn('report.md', start['report']['changes']['modified'])
        report.write_text('用户刚改过。\n助手保存第二段。', encoding='utf-8')
        done = self.ws.progress(self.token(), 'ready', '补充已保存', checks='核对文本')
        self.assertEqual(done['current_progress']['phase'], 'ready')
        self.assertEqual(done['state']['task']['status'], 'active')
        self.assertIn('report.md', done['task_changes']['modified'])
        self.assertFalse((self.root / '.clearproject/LATEST.json').exists())
        report.write_text('人工后来又编辑。', encoding='utf-8')
        self.assertTrue(self.ws.context()['progress']['files_changed'])
        self.ws.update_task(self.token(), '修改范围', '保留个人限定', ['核对限定'])
        self.assertIsNone(self.ws.view()['current_progress'])

    def test_task_goal_edit_preserves_start_reference(self):
        self.task()
        start = self.ws.context()['task']['start']
        self.ws.update_task(self.token(), '调整后的目标', '补充约束', ['新标准'])
        self.assertEqual(self.ws.context()['task']['start'], start)
        self.assertEqual(self.ws.context()['task']['criteria'], ['新标准'])

    def test_binary_and_large_files_only_have_fingerprints(self):
        (self.root / 'results/plot.png').write_bytes(b'\x89PNG\x00binary')
        (self.root / 'results/large.txt').write_text('x' * (MAX_TEXT + 1))
        self.ws.review(self.token(), '确认二进制与大文件')
        ref = read_snapshot(self.root, self.ws.context()['accepted'])
        self.assertIsNone(snapshot_text(self.root, ref['files']['results/plot.png']))
        self.assertIsNone(snapshot_text(self.root, ref['files']['results/large.txt']))
        with self.assertRaisesRegex(ValueError, '二进制'):
            self.ws.propose(self.token(), 'results/plot.png', 'text', '错误覆盖')
        with self.assertRaises(ValueError):
            self.ws.restore_proposal(self.token(), 'results/plot.png', ref['id'], '无法恢复')

    def test_restore_is_a_proposal_and_preapply_content_is_saved(self):
        ref = self.ws.context()['accepted']
        old = (self.root / 'report.md').read_text(encoding='utf-8')
        self.ws.propose(self.token(), 'report.md', 'changed', '修改正文')
        p = self.ws.view()['pending'][0]
        self.ws.resolve(self.token(), p['id'], 'apply', '核对后应用')
        self.ws.review(self.token(), '确认新内容')
        self.ws.restore_proposal(self.token(), 'report.md', ref, '恢复旧正文')
        p = self.ws.view()['pending'][0]
        self.assertEqual((self.root / 'report.md').read_text(encoding='utf-8'), 'changed')
        self.ws.resolve(self.token(), p['id'], 'apply', '核对恢复内容')
        self.assertEqual((self.root / 'report.md').read_text(encoding='utf-8'), old)
        self.assertGreaterEqual(len(self.ws.history()), 3)

    def test_rejects_paths_wrong_payload_types_and_unsafe_links(self):
        for path in ('../outside', '/tmp/outside', '.clearproject/project.json', 'data/../report.md'):
            with self.assertRaises(ValueError):
                self.ws.propose(self.token(), path, 'text', '越界')
        for data in ({'expected': self.token(), 'allow_exec': 'false'}, {'expected': self.token(), 'root': '/tmp'}):
            with self.assertRaises(ValueError):
                act(self.root, 'verify', data)

    def test_proposal_cannot_write_ignored_targets(self):
        c = self.ws.view()['config']
        c['ignore'] = ['scratch']
        self.ws.configure(c, self.token())
        hidden = self.root / 'results/scratch/cache.txt'
        hidden.parent.mkdir()
        hidden.write_bytes(b'keep')
        for path in ('results/scratch/cache.txt', 'results/scratch/new.txt'):
            with self.assertRaisesRegex(ValueError, '已忽略'):
                self.ws.propose(self.token(), path, 'candidate', 'ignored path')
        self.assertEqual(hidden.read_bytes(), b'keep')

    def test_rejects_symbolic_link(self):
        try:
            (self.root / 'results/link').symlink_to(self.root / 'report.md')
        except OSError as exc:
            self.skipTest(f'Cannot create symbolic links in this environment: {exc}')
        with self.assertRaises(ValueError):
            self.ws.file('results/link')

    def test_two_cli_processes_cannot_commit_same_token(self):
        script = Path(__file__).resolve().parents[1] / 'run.py'
        args = [sys.executable, str(script), 'act', '--root', str(self.root),
                '--action', 'decision', '--payload', '-']
        raw = json.dumps({'expected': self.token(), 'text': '并发测试'}).encode('utf-8')
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as first:
            with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as second:
                for process in (first, second):
                    process.stdin.write(raw)
                    process.stdin.close()
                    process.stdin = None
                first.communicate(timeout=15)
                second.communicate(timeout=15)
                self.assertCountEqual([first.returncode, second.returncode], [0, 2])
        self.assertEqual(len(self.ws.context()['decisions']), 1)

    def test_reads_and_metadata_do_not_modify_business_files(self):
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file() and '.clearproject' not in p.parts}
        self.ws.view(); self.ws.context(); self.ws.history(); self.ws.file('report.md')
        self.ws.decision(self.token(), '保留原始数据')
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_concurrent_windows_do_not_lose_state_updates(self):
        from concurrent.futures import ThreadPoolExecutor
        token = self.token()
        def update(note):
            try:
                Workspace(self.root).decision(token, note)
                return 'saved'
            except Conflict:
                return 'stale'
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(update, ['窗口一', '窗口二']))
        self.assertCountEqual(results, ['saved', 'stale'])
        self.assertEqual(len(self.ws.view()['state']['decisions']), 1)

    def test_proposal_cannot_overwrite_a_file_that_became_binary(self):
        self.ws.propose(self.token(), 'report.md', 'candidate', '修改正文')
        p = self.ws.view()['pending'][0]
        (self.root / 'report.md').write_bytes(b'\x00binary')
        with self.assertRaisesRegex(ValueError, '二进制'):
            self.ws.resolve(self.token(), p['id'], 'merge', '错误合并', content='text')
        self.assertEqual((self.root / 'report.md').read_bytes(), b'\x00binary')


if __name__ == '__main__':
    unittest.main()
