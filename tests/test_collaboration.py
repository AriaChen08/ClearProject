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
