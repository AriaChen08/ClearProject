from pathlib import Path
p=Path('site/index.html')
assert '<title>' in p.read_text() and '<h1>' in p.read_text()
print('页面入口检查通过')
