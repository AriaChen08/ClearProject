import csv,json
from pathlib import Path
rows=list(csv.DictReader(Path('data/raw.csv').open()))
values=[float(r['value']) for r in rows]
Path('results').mkdir(exist_ok=True)
Path('results/summary.json').write_text(json.dumps({'count':len(values),'mean':sum(values)/len(values)},indent=2)+'\n')
print('分析完成')
