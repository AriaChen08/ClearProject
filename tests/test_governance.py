import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from clearproject.cli import main, load, check, nav


class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'work').mkdir()
        (self.root / 'work' / 'main.txt').write_text('original')
        self.run_cli('init')
        self.config = self.root / '.clearproject' / 'project.json'
        c = load(self.root)
        c['reviewed'] = True
        c['entries'][0]['purpose'] = '当前工作文件'
        self.save(c)
        self.run_cli('snapshot')

    def save(self, c):
        self.config.write_text(json.dumps(c))
        nav(self.root, c)

    def run_cli(self, command, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return main([command, '--root', str(self.root), *args])

    def codes(self):
        return {f['code'] for f in check(self.root, load(self.root))['findings']}

    def test_valid_project_and_changes(self):
        self.assertEqual(self.run_cli('check'), 0)
        (self.root / 'work/main.txt').write_text('changed')
        self.assertEqual(check(self.root, load(self.root))['changes']['modified'], ['work/main.txt'])

    def test_detect_duplicate_parallel_and_unmapped(self):
        (self.root / 'main_v2.txt').write_text('original')
        self.assertTrue({'IDENTICAL_FILES', 'PARALLEL_NAME', 'UNMAPPED'} <= self.codes())

    def test_protected_change_cannot_hide_by_removing_rule(self):
        c = load(self.root)
        c['protected'] = ['work']
        self.save(c)
        self.run_cli('snapshot', '--accept')
        c['protected'] = []
        self.save(c)
        (self.root / 'work/main.txt').unlink()
        self.assertIn('PROTECTED_CHANGE', self.codes())

    def test_check_read_only_and_stale_navigation(self):
        nav_path = self.root / '.clearproject/NAVIGATION.md'
        nav_path.write_text('stale')
        self.assertIn('STALE_NAVIGATION', self.codes())
        self.assertEqual(nav_path.read_text(encoding='utf-8'), 'stale')

    def test_path_escape_and_symlinks(self):
        c = load(self.root)
        c['entries'][0]['path'] = '../outside'
        self.save(c)
        self.assertEqual(self.run_cli('check'), 2)

    def test_snapshot_requires_explicit_accept(self):
        self.assertEqual(self.run_cli('snapshot'), 2)
        self.assertEqual(self.run_cli('snapshot', '--accept'), 0)

    def test_verify_needs_explicit_execution(self):
        self.assertEqual(self.run_cli('verify'), 2)

    def test_missing_provenance_and_source(self):
        c = load(self.root)
        c['entries'][0]['role'] = 'output'
        self.save(c)
        self.assertIn('NO_PROVENANCE', self.codes())
        c['entries'][0]['derived_from'] = ['absent.txt']
        self.save(c)
        self.assertIn('MISSING_SOURCE', self.codes())


if __name__ == '__main__':
    unittest.main()

class HubTests(unittest.TestCase):
    setUp = GovernanceTests.setUp
    save = GovernanceTests.save
    run_cli = GovernanceTests.run_cli
    codes = GovernanceTests.codes
    def test_handoff_and_html_escape(self):
        self.assertEqual(self.run_cli('handoff', '--note', '<script>alert(1)</script>'), 0)
        output = (self.root / '.clearproject/INDEX.html').read_text(encoding='utf-8')
        self.assertNotIn('<script>', output)
        self.assertIn('&lt;script&gt;', output)
        self.assertTrue((self.root / '.clearproject/LATEST.json').exists())

    def test_handoff_requires_reason(self):
        self.assertEqual(self.run_cli('handoff'), 2)

    def test_invalid_config_type(self):
        self.config.write_text('[]')
        self.assertEqual(self.run_cli('check'), 2)

    def test_external_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as outside:
            link = self.root / 'outside'
            try:
                link.symlink_to(outside, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f'Cannot create symbolic links in this environment: {exc}')
            if not link.is_symlink():
                self.skipTest('This filesystem or compatibility layer did not create a directory symlink')
            c = load(self.root)
            c['entries'].append({'path': 'outside', 'role': 'source', 'purpose': '外部路径'})
            self.save(c)
            self.assertEqual(self.run_cli('check'), 2)
