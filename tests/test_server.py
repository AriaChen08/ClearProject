import http.client
import io
import json
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from clearproject.cli import main
from clearproject.demo import create_demo
from clearproject.server import Workbench, ensure_workbench, running_workbench
from clearproject.storage import json_write
from clearproject.verification import execute


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = create_demo(Path(self.temp.name) / 'project')
        self.server = Workbench(self.root)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def request(self, method, path, data=None, auth=True, extra=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        headers = {'Content-Type': 'application/json'}
        if auth:
            headers['X-ClearProject-Token'] = self.server.capability
        headers.update(extra or {})
        conn.request(method, path, json.dumps(data) if data is not None else None, headers)
        response = conn.getresponse()
        status, content, response_headers = response.status, response.read(), dict(response.getheaders())
        conn.close()
        return status, content, response_headers

    def test_frontend_and_authentication_boundary(self):
        status, html, headers = self.request('GET', '/', auth=False)
        self.assertEqual(status, 200)
        self.assertIn('ClearProject<span>项目工作台</span>'.encode(), html)
        self.assertIn('回到原来的 AI 对话继续'.encode(), html)
        self.assertIn(self.server.capability.encode(), html)
        self.assertIn('frame-ancestors', headers['Content-Security-Policy'])
        self.assertEqual(self.request('GET', '/app.js', auth=False)[0], 200)
        self.assertEqual(self.request('GET', '/api/state', auth=False)[0], 403)
        self.assertEqual(self.request('POST', '/api/review', {}, auth=False)[0], 403)
        self.assertEqual(self.request('GET', '/api/state', extra={'Origin': 'https://evil.example'})[0], 403)
        self.assertEqual(self.request('GET', '/api/state', extra={'Host': 'evil.example'})[0], 403)
        self.assertEqual(self.request('GET', '/api/state')[0], 200)

    def test_mapped_ignored_folders_are_visible_without_listing_contents(self):
        ws = self.server.workspace
        view = ws.view()
        config = view['config']
        config['ignore'].append('/results')
        data = ws.configure(config, view['token'])
        self.assertIn({'path': 'results', 'ignored': True}, data['mapped_directories'])
        self.assertFalse(any(f['path'].startswith('results/') for f in data['files']))

    def test_project_rules_preview_is_authenticated_read_only_and_fixed(self):
        ws = self.server.workspace
        before = ws.view()['token']
        self.assertEqual(self.request('GET', '/api/protocol', auth=False)[0], 403)
        path = self.root / '.clearproject/RULES.md'
        code, body, _ = self.request('GET', '/api/protocol?path=collaboration.json')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['text'], path.read_text(encoding='utf-8'))
        self.assertEqual(ws.view()['token'], before)
        path.unlink()
        self.assertIsNone(json.loads(self.request('GET', '/api/protocol')[1])['text'])
        try:
            path.symlink_to(self.root / 'report.md')
        except OSError:
            return  # Windows may disable symlinks for unprivileged users.
        self.assertIsNone(json.loads(self.request('GET', '/api/protocol')[1])['text'])

    def test_conversation_language_is_project_scoped_and_does_not_change_history(self):
        ws = self.server.workspace
        before = ws.view()
        self.assertEqual(self.request('GET', '/api/language', auth=False)[0], 403)
        self.assertEqual(self.request('GET', '/i18n.js', auth=False)[0], 200)
        for flag, expected in [(None, None), ('en', 'en'), (None, 'en'), ('zh', 'zh')]:
            args = ['context', '--root', str(self.root)]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(args + (['--language', flag] if flag else [])), 0)
            response = json.loads(self.request('GET', '/api/language')[1])
            self.assertEqual(response['language'], expected)
            self.assertEqual(ws.view()['token'], before['token'])
            self.assertEqual(ws.view()['state'], before['state'])
        with self.assertRaises(ValueError):
            ws.set_language('not a language')
        self.assertEqual(ws.language(), 'zh')
        other = create_demo(Path(self.temp.name) / 'second')
        self.assertFalse((other / '.clearproject/language.json').exists())

    def test_legacy_deletion_does_not_block_context(self):
        ws = self.server.workspace
        path = self.root / 'report.md'
        json_write(ws.meta / 'baseline.json', {'files': {'report.md': 'old'}, 'protected': []})
        path.unlink()
        self.assertIn('report.md', ws.context()['unreviewed_changes']['deleted'])

    def test_manual_checkpoint_and_historical_comparison_over_http(self):
        view = self.server.workspace.view()
        status, raw, _ = self.request('POST', '/api/checkpoint', {'expected': view['token'], 'note': '网页手动保存'})
        self.assertEqual(status, 200)
        first = json.loads(raw)['state']['latest_checkpoint']
        path = self.root / 'report.md'
        original = path.read_text(encoding='utf-8')
        path.write_text(original + '\n网页保存后的修改\n', encoding='utf-8')
        status, raw, _ = self.request('POST', '/api/checkpoint', {
            'expected': self.server.workspace.view()['token'], 'note': '第二次保存'})
        self.assertEqual(status, 200)
        second = json.loads(raw)['state']['latest_checkpoint']
        status, raw, _ = self.request('GET', '/api/file?path=report.md&ref=' + first + '&to=' + second)
        self.assertEqual(status, 200)
        self.assertIn('网页保存后的修改', json.loads(raw)['diff'])
        self.assertEqual(len(json.loads(self.request('GET', '/api/history')[1])), 2)

    def test_http_actions_and_stale_state(self):
        status, raw, _ = self.request('GET', '/api/state')
        view = json.loads(raw)
        token = view['token']
        c = view['config']
        c['reviewed'] = True
        status, data, _ = self.request('POST', '/api/configure', {'config': c, 'expected': token})
        self.assertEqual(status, 200)
        self.assertEqual(self.request('POST', '/api/review', {'expected': token, 'note': 'stale'})[0], 409)
        token = json.loads(data)['token']
        status, raw, _ = self.request('POST', '/api/review', {'expected': token, 'note': '真实地图和初稿已核对', 'acknowledge': True})
        self.assertEqual(status, 200)
        self.assertIsNotNone(json.loads(raw)['state']['accepted'])

    def test_reuses_live_workbench_only_for_its_project(self):
        marker = {'port': self.server.server_port, 'instance': self.server.instance}
        json_write(self.root / '.clearproject/workbench.json', marker)
        result = ensure_workbench(self.root.resolve())
        self.assertEqual(result['changes_url'], self.server.origin + '/#changes')
        other = create_demo(Path(self.temp.name) / 'other')
        json_write(other / '.clearproject/workbench.json', marker)
        self.assertIsNone(running_workbench(other.resolve()))

        ws = self.server.workspace
        view = ws.view()
        config = view['config']
        config['reviewed'] = True
        view = ws.configure(config, view['token'])
        view = ws.review(view['token'], '核对练习起点', acknowledge=True)
        view = ws.task(view['token'], '修改报告', '补充一项说明', ['报告可读'])
        ws.begin(view['token'])
        (self.root / 'report.md').write_text('本轮更新', encoding='utf-8')
        payload = {'expected': ws.view()['token'], 'phase': 'ready', 'summary': '已补充'}
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(['act', '--root', str(self.root), '--action', 'progress',
                                   '--payload', json.dumps(payload)]), 0)
        receipt = json.loads(output.getvalue())
        self.assertEqual(receipt['workbench']['changes_url'], self.server.origin + '/#changes')
        self.assertEqual(receipt['reply_link'], '[查看项目协议与目录](' + self.server.origin + '/)')
        ws.set_language('en')
        payload['expected'] = receipt['token']
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(['act', '--root', str(self.root), '--action', 'progress',
                                   '--payload', json.dumps(payload)]), 0)
        translated = json.loads(output.getvalue())
        self.assertEqual(translated['reply_link'], '[View project agreement and files](' + self.server.origin + '/)')
        self.assertEqual(translated['current_progress']['reference'], receipt['current_progress']['reference'])
        self.assertIn('report.md', receipt['task_changes']['modified'])

    def test_read_routes_and_rejects_traversal_and_metadata(self):
        self.assertEqual(self.request('GET', '/api/file?path=report.md')[0], 200)
        self.assertIn('--root', json.loads(self.request('GET', '/api/connect')[1])['prompt'])
        for path in ('../LICENSE', '.clearproject/project.json', '/etc/passwd'):
            import urllib.parse
            self.assertEqual(self.request('GET', '/api/file?path=' + urllib.parse.quote(path))[0], 400)
        token = self.server.capability
        self.assertEqual(self.request('GET', '/api/download?path=report.md&token=' + token)[0], 200)
        self.assertEqual(self.request('GET', '/api/download?path=.clearproject/project.json&token=' + token)[0], 400)
        self.assertEqual(self.request('GET', '/api/download?path=report.md')[0], 403)

    def test_api_disallows_unknown_parameters_and_shell_commands(self):
        view = json.loads(self.request('GET', '/api/state')[1])
        self.assertEqual(self.request('POST', '/api/verify', {'expected': view['token'], 'command': 'echo evil'})[0], 400)
        self.assertEqual(self.request('POST', '/api/verify', {'expected': view['token'], 'allow_exec': 'false'})[0], 400)
        self.assertEqual(self.request('POST', '/api/unknown', {})[0], 400)
        self.assertEqual(self.request('POST', '/api/review', {'expected': view['token']})[0], 400)


class VerificationTests(unittest.TestCase):
    def test_excess_output_is_a_failed_result_even_if_process_exits_quickly(self):
        import sys
        with tempfile.TemporaryDirectory() as root:
            result = execute([[sys.executable, '-c', "import sys; sys.stdout.buffer.write(b'x' * (2*1024*1024+1))"]], root)
            self.assertFalse(result['passed'])
            self.assertEqual(result['results'][0]['error'], '验证输出超过 2 MB')

    def test_timeout_and_missing_executable_are_failed_results(self):
        import sys
        with tempfile.TemporaryDirectory() as root:
            result = execute([[sys.executable, '-c', 'import time; time.sleep(30)']], root, timeout=.1)
            self.assertFalse(result['passed'])
            self.assertEqual(result['results'][0]['error'], '验证超时')
            result = execute([['/clearproject-missing-executable']], root)
            self.assertFalse(result['passed'])
            self.assertIsNone(result['results'][0]['returncode'])


if __name__ == '__main__':
    unittest.main()
