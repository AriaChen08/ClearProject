"""A small runnable practice folder, not a fabricated user evaluation."""
import json
from pathlib import Path
from .workspace import Workspace
from .storage import json_write
from .cli import nav


def create_demo(destination, ready=False):
    root = Path(destination).resolve()
    if root.exists() and any(root.iterdir()):
        raise ValueError('体验项目需要空目录；不会覆盖现有文件')
    root.mkdir(parents=True, exist_ok=True)
    (root / 'data').mkdir()
    (root / 'results').mkdir()
    (root / 'data/usage.csv').write_text('space,visits\nLibrary,12\nStudyRoom,18\nReadingRoom,24\n', encoding='utf-8')
    (root / 'report.md').write_text('# 学习空间使用报告\n\n当前统计：三个空间的平均访问量为 18。\n\n## 人的补充\n请在这里直接编辑，下一轮 AI 应读取并保留你的说明。\n', encoding='utf-8')
    (root / 'analyze.py').write_text('''import csv, json
from pathlib import Path
rows = list(csv.DictReader(Path('data/usage.csv').open()))
values = [int(row['visits']) for row in rows]
result = {'count': len(values), 'mean': sum(values) / len(values)}
Path('results/summary.json').write_text(json.dumps(result, indent=2) + '\\n')
assert result['count'] == 3 and result['mean'] == 18
print('分析完成，平均值与样本数核对通过')
''', encoding='utf-8')
    (root / 'results/summary.json').write_text(json.dumps({'count': 3, 'mean': 18.0}, indent=2) + '\n')
    ws = Workspace(root)
    ws.initialize()
    c = ws.view()['config']
    c['entries'] = [
        {'path': 'data', 'role': 'source', 'purpose': '自建练习数据'},
        {'path': 'analyze.py', 'role': 'work', 'purpose': '当前统计分析入口'},
        {'path': 'report.md', 'role': 'work', 'purpose': '可直接编辑的报告正文'},
        {'path': 'results', 'role': 'output', 'purpose': '分析生成结果', 'derived_from': ['data', 'analyze.py']},
    ]
    c['protected'] = ['data']
    c['verify'] = [['{python}', '-X', 'utf8', 'analyze.py']]
    c['reviewed'] = False  # A human must confirm the map in the workbench.
    json_write(ws.meta / 'project.json', c)
    nav(root, c)
    state = ws.link_agent(ws.view()['token'])
    if ready:
        config = state['config']
        config.update(reviewed=True, name='学习空间报告 · 协作练习')
        state = ws.configure(config, state['token'])
        state = ws.review(state['token'], '已核对随包提供的虚构练习材料', acknowledge=True)
        for kind, text in (
            ('goal', '用一份报告比较三个学习空间的访问量。'),
            ('plan', '从 data/usage.csv 读取数据，用 analyze.py 计算平均值。'),
            ('boundary', '保留原始表格和报告中由同学补写的使用说明。'),
            ('acceptance', '报告里的样本数和平均值与原始表格一致。'),
        ):
            state = ws.decision(state['token'], text, kind=kind)
        state = ws.task(state['token'], '补充报告的统计说明', '根据 CSV 补充均值的计算，保留人的限定。',
                        ['写清楚三项数据和计算', '保留人的限定'])
        ws.begin(state['token'], actor='human')
    return root
