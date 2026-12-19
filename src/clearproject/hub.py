"""One local, navigable project entry. No server, no external requests."""
import html
import json
from datetime import datetime, timezone
from urllib.parse import quote
from .cli import check


def render(root, c, report=None, note=''):
    report = report or check(root, c)
    esc = html.escape
    def link(path):
        return '../' + quote(path, safe='/')
    entries = ''.join(f'<tr><td><a href="{link(e["path"])}">{esc(e["path"])}</a></td><td>{esc(e["role"])}</td><td>{esc(e["purpose"])}</td><td>{" / ".join(esc(x) for x in e.get("derived_from", []))}</td></tr>' for e in c['entries'])
    changes = ''.join('<section><h3>'+label+'</h3>'+(''.join(f'<p><a href="{link(p)}">{esc(p)}</a></p>' if key != 'deleted' else f'<p>{esc(p)}（已删除）</p>' for p in report['changes'][key]) or '<p>无</p>')+'</section>' for key,label in [('added','新增'),('modified','修改'),('deleted','删除')])
    findings = ''.join(f'<li class="{f["level"]}"><strong>{esc(f["code"])}</strong> {esc(f["path"])}<br>{esc(f["message"])}</li>' for f in report['findings']) or '<li>未发现已定义规则下的问题。</li>'
    status='需处理错误' if not report['passed'] else ('需复核警告' if report['findings'] else '规则检查通过')
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(c['name'])} · 项目入口</title><style>
body{{margin:0;background:#f4f6f8;color:#182a3a;font:17px/1.65 "Times New Roman",SimSun,serif}}main{{max-width:1120px;margin:48px auto;padding:0 30px}}h1{{font-size:42px;margin-bottom:6px}}h2{{margin-top:40px}}a{{color:#007d7a;text-decoration-thickness:1px}}table{{border-collapse:collapse;width:100%;background:white}}td,th{{padding:14px;text-align:left;border-bottom:1px solid #dce3e8}}.badge{{color:#007d7a}}.changes{{display:flex;gap:40px;flex-wrap:wrap}}li{{margin:14px 0}}.error{{color:#b22e40}}.warning{{color:#87600a}}code{{background:#e6ebee;padding:2px 6px}}footer{{margin-top:48px;color:#576675;font-size:14px}}nav a{{margin-right:24px}}p{{overflow-wrap:anywhere}}
</style><main><p>CLEARPROJECT / 本地项目导航</p><h1>{esc(c['name'])}</h1><p class="badge">{status}</p><nav><a href="#entries">找文件</a><a href="#updates">找更新</a><a href="#checks">看检查</a><a href="RULES.md">协作规则</a><a href="project.json">项目地图</a></nav>
<h2 id="entries">当前有效入口</h2><table><tr><th>位置</th><th>角色</th><th>用途</th><th>生成依据</th></tr>{entries}</table>
<h2 id="updates">本次更新</h2><p>{esc(note) if note else '变更原因尚未填写。交付时使用 handoff --note 说明任务与变更原因。'}</p><div class="changes">{changes}</div>
<h2 id="checks">监督结果</h2><ul>{findings}</ul><p>这里展示文件规则检查。业务正确性和配置中的验证命令需要另行验证。</p><footer>生成时间：{datetime.now(timezone.utc).isoformat(timespec='seconds')}。静态页面，文件修改后重新运行 hub 或 handoff 刷新。哈希基线不是备份。历史由 Git 或其他备份管理。</footer></main></html>'''


def save(root, c, note='', handoff=False):
    report = check(root, c)
    (root / '.clearproject/INDEX.html').write_text(render(root,c,report,note), encoding='utf-8')
    if handoff:
        (root / '.clearproject/LATEST.json').write_text(json.dumps({'note':note,'report':report},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return report
