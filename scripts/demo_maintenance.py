"""Reproduce one maintenance task in an isolated copy of the existing analysis case."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='clearproject-demo-') as tmp:
        project = Path(tmp) / 'analysis'
        shutil.copytree(ROOT / 'examples/analysis', project)

        def call(*args):
            result = subprocess.run([sys.executable, str(ROOT / 'run.py'), *args,
                                     '--root', str(project)], text=True, capture_output=True, check=True)
            return result.stdout

        raw = (project / 'data/raw.csv').read_bytes()
        before = json.loads((project / 'results/summary.json').read_text())
        # Establish the comparison at the start of this isolated, reviewed task.
        call('snapshot', '--accept')
        candidate = project / 'analyze_v2.py'
        candidate.write_text("print('unreviewed parallel implementation')\n")
        rejected = json.loads(call('check', '--json'))
        assert {'UNMAPPED', 'PARALLEL_NAME'} <= {x['code'] for x in rejected['findings']}
        candidate.unlink()  # Only this deliberately created, unused demonstration file.
        implementation = project / 'analyze.py'
        implementation.write_text(implementation.read_text().replace(
            "'mean':sum(values)/len(values)", "'mean':sum(values)/len(values),'max':max(values)"))
        verification = call('verify', '--allow-exec')
        report = json.loads(call('check', '--json'))
        after = json.loads((project / 'results/summary.json').read_text())
        assert before == {'count': 3, 'mean': 4.0}
        assert after == {'count': 3, 'mean': 4.0, 'max': 6.0}
        assert report['changes'] == {'added': [], 'modified': ['analyze.py', 'results/summary.json'], 'deleted': []}
        assert not report['findings']
        assert raw == (project / 'data/raw.csv').read_bytes()
        call('handoff', '--note', '增加最大值统计；原位维护 analyze.py 并更新 results/summary.json。')
        receipt = json.loads((project / '.clearproject/LATEST.json').read_text())
        assert receipt['report'] == report
        result = {'method': 'isolated deterministic maintenance demonstration; no model or user study',
                  'task': '增加最大值统计，保留已有平均值和固定输出路径',
                  'before': before, 'after': after, 'rejected_parallel': rejected,
                  'verification_stdout': verification, 'report': report,
                  'source_unchanged_sha256': hashlib.sha256(raw).hexdigest(),
                  'handoff': receipt, 'entry': '.clearproject/INDEX.html'}
        (ROOT / 'coursework/evidence/maintenance.json').write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
